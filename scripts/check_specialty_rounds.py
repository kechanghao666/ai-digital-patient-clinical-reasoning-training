"""Exercise every bundled case in an isolated application database; require persisted receipts."""
import argparse
from contextlib import ExitStack
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def run(folder, live, output, advanced=False, start_mcp=False):
    os.environ.update(APP_DATA_DIR=str(folder), APP_AUTH_MODE="demo", APP_ENV="development",
                      NEXENT_MODE="nexent" if live else "simulator")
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
            sys.path.insert(0, str(ROOT / "web" / "e2e"))
            from o10a_nexent_stack import LiveServer
            from app.integration.config import IntegrationSettings
            from app.mcp_server import build_asgi_app
            server = LiveServer(build_asgi_app(IntegrationSettings.from_env()), int(os.getenv("MCP_PORT", "8765")))
            stack.callback(server.stop)
            server.start()
        client = stack.enter_context(TestClient(main.app, headers={"X-Owner-Id": owner}))
        for case_info in main.CASE_STORE.list_public():
            public = case_info["public_id"]
            case = main.CASE_STORE.get_by_public_id(public)
            harder = advanced and case.case_id.startswith("SP-")
            if harder:
                case = main.CASE_STORE.get(case.case_id, 4)
            row = dict(public_id=public, version=case.version, passed=False, turns=0, live_receipts=0, feedback_receipts=0)
            rows.append(row)
            try:
                row["step"] = "create"
                sid = client.post("/api/sessions", params={"case_id": public, "advanced": harder}).raise_for_status().json()["session_id"]
                path = "/api/sessions/" + sid
                questions = [("哪里不舒服", None)]
                if case.case_id.startswith("SP-"):
                    questions += [("然后呢", "f_followup"), ("还有什么症状", "f_detail"), ("以前得过什么病", "f_past"),
                                  ("吃什么药", "f_meds"), ("有过敏史吗", "f_allergy"),
                                  ("有什么影响", "f_impact"), ("你有什么担心", "f_concern")]
                    topic = next(f.disclosure_triggers[0] for f in case.facts if f.fact_id == "f_context")
                    questions += [(topic + "呢？", "f_context"), ("最希望解决什么", "f_goal"),
                                  ("希望我怎么说", "f_preference"), ("带病历了吗", "f_records")]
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
                    if adapter["source"] == "nexent" and trace.get("real_platform") and trace.get("nexent_request_id"):
                        row["live_receipts"] += 1
                    if live and row["live_receipts"] != num+1:
                        raise ValueError("no live receipt")
                    if event["fallback"] or not event["answer_atom_ids"] or event["answer"] != answer:
                        raise ValueError("answer mismatch")
                    if target and event["fact_ids"] != [target]:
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
                    if missed:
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
                if record["source"] == "nexent" and trace.get("real_platform") and trace.get("nexent_request_id"):
                    row["feedback_receipts"] = 1
                if live and not row["feedback_receipts"]:
                    raise ValueError("missing feedback receipt")
                row.update(passed=True, step="complete")
            except Exception as exc:
                row["failure"] = type(exc).__name__
                if hasattr(exc, "response"):
                    row["http_status"] = exc.response.status_code
            if live:
                output.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8")
    output.write_text(json.dumps(rows, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    passed = sum(row["passed"] for row in rows)
    print(f"{passed}/{len(rows)}; turns={sum(r['turns'] for r in rows)}; live={sum(r['live_receipts'] for r in rows)}; feedback_live={sum(r['feedback_receipts'] for r in rows)}")
    return 0 if passed == len(rows) == 137 else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--advanced", action="store_true")
    parser.add_argument("--start-mcp", action="store_true", help="Start an isolated loopback MCP alongside the live run")
    parser.add_argument("--roles-file", type=Path, help="Load only role names and protocol settings")
    args = parser.parse_args()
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
    with TemporaryDirectory() as temp:
        raise SystemExit(run(Path(temp), args.live, args.output, args.advanced, args.start_mcp))
