"""Exercise every bundled case in an isolated application database; require persisted receipts."""
import argparse
from contextlib import ExitStack
import json
import os
import sys
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def failure_summary(turns, sid, step):
    """Diagnose a failed test session before its disposable database is removed."""
    with turns._connect() as db:
        turn = db.execute(
            "SELECT turn_id, status, cancel_reason FROM turns WHERE session_id=? AND kind=? AND request_id=? "
            "ORDER BY created_at DESC LIMIT 1",
            (sid, "feedback" if step == "feedback" else "patient", "review" if step == "feedback" else step),
        ).fetchone()
    if turn is None:
        return {"issued": False}
    turn_id, status, reason = turn
    calls = [c for c in turns.calls(turn_id) if c["tool"] != "run"]
    summary = {"issued": True, "status": status, "reason": reason, "tool_calls": len(calls),
               "successful_tools": sum(c["ok"] for c in calls)}
    for boundary in turns.boundaries(turn_id):
        if boundary["semantic"] != "nexent_run_failed":
            continue
        try:
            detail = json.loads(boundary["detail"])
        except (ValueError, TypeError):
            continue
        if isinstance(detail, dict):
            summary.update({k: detail[k] for k in ("kind", "http_status", "elapsed_ms", "first_event_ms")
                            if k in detail})
    return summary


def run(folder, live, output, advanced=False, start_mcp=False, smoke=False, challenge=False, spark=False, breadth=False, workers=1, retry_ids=None):
    os.environ.update(APP_DATA_DIR=str(folder), APP_AUTH_MODE="demo", APP_ENV="development",
                      NEXENT_MODE="nexent" if live else "spark" if spark else "simulator")
    if spark and not os.getenv("SPARK_CHAT_API_KEY", "").strip():
        raise SystemExit("Missing SPARK_CHAT_API_KEY")
    source = "spark" if spark else "nexent"
    receipt = "provider_request_id" if spark else "nexent_request_id"
    if live:
        if start_mcp:
            os.environ["INTEGRATION_DB_PATH"] = str(folder / "integration.db")
        required = ["NEXENT_FEEDBACK_AGENT", "NEXENT_BASE_URL", "NEXENT_API_KEY", "MCP_SERVICE_TOKEN", "INTEGRATION_DB_PATH"]
        missing = [key for key in required if not os.getenv(key)]
        if not any(os.getenv(key) for key in ("NEXENT_PATIENT_AGENT", "NEXENT_AGENT_NAME", "NEXENT_PATIENT_AGENT_SINGLE")):
            missing.append("NEXENT_PATIENT_AGENT")
        if missing:
            raise SystemExit("Missing live configuration: " + ", ".join(missing))
        db = Path(os.environ["INTEGRATION_DB_PATH"])
        if not db.is_absolute() or (not start_mcp and not db.is_file()):
            raise SystemExit("Use an existing dedicated test MCP integration DB (absolute path).")
    else:
        os.environ["INTEGRATION_DB_PATH"] = str(folder / "integration.db")
    from fastapi.testclient import TestClient
    from app import main
    from app.department_catalog_data import DEPARTMENT_NAMES, SUBSPECIALTY_NAMES
    from app.department_config import save_department_config
    from app.exam_catalog import entry_for_name
    save_department_config(folder / "department-catalog.json", set(DEPARTMENT_NAMES), set(SUBSPECIALTY_NAMES), "demo")
    owner = "demo-specialty-check"
    rows = []
    with ExitStack() as stack:
        if start_mcp:
            from app.loopback_server import LiveServer
            from app.integration.config import IntegrationSettings
            from app.mcp_server import build_asgi_app
            transport = os.getenv("MCP_TRANSPORT", "streamable-http")
            if transport not in {"streamable-http", "sse"}:
                raise SystemExit("Invalid MCP_TRANSPORT")
            server = LiveServer(build_asgi_app(IntegrationSettings.from_env(), transport), int(os.getenv("MCP_PORT", "8765")))
            stack.callback(server.stop)
            server.start()
        client = stack.enter_context(TestClient(main.app, headers={"X-Owner-Id": owner}))

        def exercise(case_info):
            public = case_info["public_id"]
            if smoke and public != "SIM-0405":
                return
            case = main.CASE_STORE.get_by_public_id(public)
            harder = advanced and case.case_id.startswith("SP-")
            if challenge:
                if not any(main.CASE_STORE.challenge_case(c) for c in main.CASE_STORE.versions(case.case_id)):
                    return
                case = main.CASE_STORE.get(case.case_id, 6)
            elif harder:
                case = main.CASE_STORE.get(case.case_id, 4)
            row = dict(public_id=public, version=case.version, provider=source if live or spark else "simulator", passed=False, turns=0, live_receipts=0, feedback_receipts=0)
            sid = None
            try:
                row["step"] = "create"
                sid = client.post("/api/sessions", params={"case_id": public, "advanced": harder, "challenge": challenge}).raise_for_status().json()["session_id"]
                path = "/api/sessions/" + sid
                questions = [("哪里不舒服", None)]
                if breadth:
                    row["scope"] = "opening_and_feedback"
                if not breadth and case.case_id.startswith("SP-"):
                    questions += [("然后呢", "f_followup"), ("还有什么症状", "f_detail"), ("以前得过什么病", "f_past"),
                                  ("吃什么药", "f_meds"), ("有过敏史吗", "f_allergy"),
                                  ("有什么影响", "f_impact"), ("你有什么担心", "f_concern")]
                    specific = next(f.disclosure_triggers[0] for f in case.facts if f.fact_id == "f_followup")
                    questions.append((specific + "呢？", "f_followup"))
                    topic = next(f.disclosure_triggers[0] for f in case.facts if f.fact_id == "f_context")
                    questions += [(topic + "呢？", "f_context"), ("最希望解决什么", "f_goal"),
                                  ("希望我怎么说", "f_preference"), ("带病历了吗", "f_records")]
                if challenge and not breadth:
                    questions += [(f.disclosure_triggers[0], f.fact_id) for f in case.facts
                                  if f.fact_id.startswith("story_")]
                for num, (question, target) in enumerate(questions):
                    row["step"] = "ask-" + str(num)
                    response = client.post(path+"/ask", json=dict(question=question, request_id="ask-"+str(num)))
                    answer = response.raise_for_status().json()["answer"]
                    event = main.REPOSITORY.get(sid, owner).events[-1].result
                    if case.case_id.startswith("SP-"):
                        if not event.get("demeanor") or response.json()["event"]["result"].get("demeanor") != event["demeanor"]:
                            raise ValueError("patient cue mismatch")
                        row["cue_turns"] = row.get("cue_turns", 0) + 1
                    adapter = event["adapter"]
                    trace = adapter["trace"]
                    if adapter["source"] == source and trace.get("real_platform") and trace.get(receipt):
                        if spark:
                            row.setdefault("elapsed_ms", []).append(trace["elapsed_ms"])
                        row["live_receipts"] += 1
                    if (live or spark) and row["live_receipts"] != num+1:
                        raise ValueError("no live receipt")
                    if live:
                        row.setdefault("elapsed_ms", []).append(trace.get("answer_validated_ms"))
                    if event["fallback"] or not event["answer_atom_ids"] or event["answer"] != answer:
                        row["fallback"] = event["fallback"]
                        row["submitted_fact_count"] = trace.get("submitted_fact_count")
                        row["atom_count"] = len(event["answer_atom_ids"])
                        row["answer_saved"] = event["answer"] == answer
                        raise ValueError("answer mismatch")
                    if target and event["fact_ids"] != [target]:
                        row.update(expected=target, actual=event["fact_ids"])
                        raise ValueError("wrong fact")
                    row["turns"] += 1
                row["step"] = "order"
                exam = case.exams[0]
                order = dict(exam_id=entry_for_name(exam.standard_name).catalog_id, instant=True)
                result = client.post(path+"/action", json=dict(action="order_exam", request_id="order",
                                                               payload=order)).raise_for_status().json()
                if result["state"]["orders"][0]["result"] != exam.result:
                    raise ValueError("report mismatch")
                if case.case_id.startswith("SP-"):
                    row["step"] = "clinical-decisions"
                    actions = [
                        ("submit_differential", {"candidates": [dict(candidate_id="alternative",
                             opposing_evidence=[exam.result], evidence_event_ids=[result["event"]["event_id"]])]}),
                        ("submit_diagnosis", {"diagnosis": case.hidden_diagnosis}),
                        ("execute_treatment", {"treatment_id": "assess", "confirm_execution": True}),
                    ]
                    for action, payload in actions:
                        client.post(path+"/action", json=dict(action=action, request_id=action,
                                                              payload=payload)).raise_for_status()
                row["step"] = "seal"
                client.post(path+"/seal", json={"request_id":"seal"}).raise_for_status()
                saved = main.REPOSITORY.get(sid, owner)
                if not saved.sealed or not saved.score_snapshot or saved.score_snapshot.total_score <= 0:
                    raise ValueError("score mismatch")
                if case.case_id.startswith("SP-"):
                    if not any(rule.rule_id == "rescue" for rule in case.rules):
                        row["followup"] = next((e.result["followup_stage"] for e in reversed(saved.events)
                                                if "followup_stage" in e.result), None)
                        if row["followup"] != "reviewed":
                            raise ValueError("missing post-report assessment")
                    missed = [i.item_id for i in saved.score_snapshot.items if not i.hit]
                    if missed and not breadth:
                        row["missed"] = missed
                        raise ValueError("rubric evidence mismatch")
                row["step"] = "feedback"
                generated = client.post(path+"/feedback", json={"request_id": "review"}).raise_for_status().json()
                replay = client.get(path+"/feedback").raise_for_status().json()
                store = main.RUNTIME.feedback_store
                record = store.effective(sid, owner)
                trace = store.trace(sid, owner) or {}
                if not record or not record["items"] or generated != replay:
                    raise ValueError("feedback replay mismatch")
                if record["source"] == source and trace.get("real_platform") and trace.get(receipt):
                    row["feedback_receipts"] = 1
                    if spark and trace.get("attempts") == 2:
                        row["feedback_retry"] = trace["first_failure"]
                if (live or spark) and (not row["feedback_receipts"] or generated["items"]):
                    raise ValueError("missing feedback receipt")
                row.update(passed=True, step="complete")
            except Exception as exc:
                row["failure"] = type(exc).__name__
                if hasattr(exc, "response"):
                    row["http_status"] = exc.response.status_code
                    if live and sid and (row["step"].startswith("ask-") or row["step"] == "feedback"):
                        row["platform_failure"] = failure_summary(main.RUNTIME.turns, sid, row["step"])
            return row

        cases = main.CASE_STORE.list_public()
        if retry_ids is not None:
            cases = [c for c in cases if c["public_id"] in retry_ids]
            if len(cases) != len(retry_ids):
                raise SystemExit("Previous run includes unavailable cases")
        if workers == 1:
            results = map(exercise, cases)
        else:
            from concurrent.futures import ThreadPoolExecutor
            pool = stack.enter_context(ThreadPoolExecutor(max_workers=workers))
            results = pool.map(exercise, cases)
        for row in results:
            if row is not None:
                rows.append(row)
                if live or spark:
                    output.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8")
    output.write_text(json.dumps(rows, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    passed = sum(row["passed"] for row in rows)
    print(f"{passed}/{len(rows)}; turns={sum(r['turns'] for r in rows)}; live={sum(r['live_receipts'] for r in rows)}; feedback_live={sum(r['feedback_receipts'] for r in rows)}")
    expected = len(retry_ids) if retry_ids else (1 if smoke else 137)
    return 0 if passed == len(rows) == expected else 1


def local_live():
    """Use the normal service environment; run each grade in a fresh process."""
    from tempfile import mkdtemp
    local = ROOT / "local-only"
    roles = local / "shared-1216-run" / "shared-roles.env"
    flags = ["--live", "--start-mcp"]
    if roles.is_file():
        flags.extend(["--roles-file", str(roles)])
    os.environ["NEXENT_BASE_URL"] = "http://127.0.0.1:5013"
    missing = [key for key in ("NEXENT_API_KEY", "MCP_SERVICE_TOKEN") if not os.getenv(key, "").strip()]
    if missing:
        raise SystemExit("Missing service configuration: " + ", ".join(missing))
    local.mkdir(exist_ok=True)
    folder = Path(mkdtemp(prefix="specialty-live-", dir=local))
    print(f"Reports: {folder}", flush=True)
    for label, extra in (("smoke", ["--smoke"]), ("basic", []), ("advanced", ["--advanced"]), ("challenge", ["--challenge"])):
        report = folder / (label + ".json")
        print(f"Starting {label}", flush=True)
        result = subprocess.run([sys.executable, "-X", "utf8", str(Path(__file__).resolve()),
                                 str(report), *flags, *extra], cwd=ROOT)
        if result.returncode:
            raise SystemExit(f"{label} failed; remaining runs cancelled.")
        rows = json.loads(report.read_text(encoding="utf8"))
        count, turns = (1, 12) if label == "smoke" else (137, 2007) if label == "challenge" else (137, 1589)
        if (len(rows) != count or len({r["public_id"] for r in rows}) != count
                or sum(r["turns"] for r in rows) != turns
                or not all(r["passed"] and r["turns"] == r["live_receipts"] and
                           r["feedback_receipts"] == 1 for r in rows)):
            raise SystemExit(f"{label} receipt check failed; remaining runs cancelled.")
    print("Verified smoke, basic, advanced and challenge live receipts.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument("--local-live", action="store_true", help="Run local Nexent smoke and all three grades")
    parser.add_argument("--retry-breadth", type=Path, help="Re-run failed Nexent challenge openings from a complete report")
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=1, help="Independent sessions; default sequential")
    parser.add_argument("--breadth", action="store_true", help="One opening and one feedback per case; not a full rubric test")
    parser.add_argument("--smoke", action="store_true", help="Only run SIM-0405")
    provider = parser.add_mutually_exclusive_group()
    provider.add_argument("--live", action="store_true")
    provider.add_argument("--spark", action="store_true", help="Direct Spark; never counted as Nexent")
    grade = parser.add_mutually_exclusive_group()
    grade.add_argument("--advanced", action="store_true")
    grade.add_argument("--challenge", action="store_true")
    parser.add_argument("--start-mcp", action="store_true", help="Start an isolated loopback MCP alongside the live run")
    parser.add_argument("--roles-file", type=Path, help="Load only role names and protocol settings")
    args = parser.parse_args()
    if args.local_live:
        if len(sys.argv) != 2:
            parser.error("--local-live must be used alone")
        raise SystemExit(local_live())
    if not args.output:
        parser.error("output is required")
    if args.roles_file:
        if not args.live:
            parser.error("--roles-file requires --live")
        allowed = {"NEXENT_PATIENT_AGENT", "NEXENT_PATIENT_AGENT_SINGLE", "NEXENT_FEEDBACK_AGENT",
                   "NEXENT_PATIENT_PROTOCOL", "NEXENT_FEEDBACK_PROTOCOL"}
        for line in args.roles_file.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() in allowed and value.strip():
                os.environ.setdefault(key.strip(), value.strip())
    if args.start_mcp and not args.live:
        parser.error("--start-mcp requires --live")
    if args.output.exists():
        parser.error("output already exists")
    retry_ids = None
    if args.retry_breadth:
        if not (args.live and args.challenge and args.breadth) or args.smoke:
            parser.error("--retry-breadth requires --live --challenge --breadth and no --smoke")
        rows = json.loads(args.retry_breadth.read_text(encoding="utf8"))
        if (len(rows) != 137 or len({r["public_id"] for r in rows}) != 137
                or not all(r.get("scope") == "opening_and_feedback" and r.get("version") == 6
                           and r.get("provider") == "nexent" and type(r.get("passed")) is bool for r in rows)):
            parser.error("Expected a complete Nexent challenge breadth report")
        retry_ids = {r["public_id"] for r in rows if not r["passed"]}
        if not retry_ids:
            parser.error("No failed cases to re-run")
    with TemporaryDirectory() as temp:
        raise SystemExit(run(Path(temp), args.live, args.output, args.advanced, args.start_mcp, args.smoke, args.challenge, args.spark, args.breadth, args.workers, retry_ids))
