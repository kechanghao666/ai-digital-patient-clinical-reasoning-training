"""Isolated O9 rehearsal. Simulated by default; opt in to a local Nexent tenant."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web/e2e"))
from o10a_stack import LiveServer
from o9_three_runs import Api, PLAN_PATH, _read_plan, _run_case, check_teacher_access
from o9_o10_reporting import summarize_o9_cases
from scripts.o9_evidence import evidence_problems


def rehearse(data, login_file=None, output=None):
    for key in list(os.environ):
        if key.startswith(("NEXENT_", "EMBEDDING_", "RERANK_", "OCR_", "MCP_")):
            del os.environ[key]
    os.environ.update(APP_ENV="development", APP_AUTH_MODE="local", APP_DATA_DIR=data,
                      INTEGRATION_DB_PATH=str(Path(data) / "integration.db"),
                      KNOWLEDGE_DIR=str(ROOT / "knowledge"), NEXENT_MODE="simulator")
    source = "local_rules"
    if login_file:
        from local_nexent import configure, start_tools
        configure(login_file)
        source = "nexent"
    from app import main
    from app.department_config import save_department_config

    if (main.RUNTIME.settings.patient_mode() != ("nexent" if login_file else "simulator")
            or not Path(main.REPOSITORY.database_path).is_relative_to(data)):
        raise RuntimeError("Isolation check failed")
    save_department_config(Path(data) / "department-catalog.json", {"03", "04"},
                           {"03.01", "03.02", "03.03", "03.04", "03.05", "03.07", "04.01"},
                           "synthetic-o9")
    password = secrets.token_urlsafe(24)
    main.ACCOUNTS.create("o9_teacher", password, "teacher", "合成教师")
    with ExitStack() as cleanup:
        if login_file:
            tools = start_tools(main.RUNTIME.settings)
            cleanup.callback(tools.stop)
        server = LiveServer(main.app).start()
        cleanup.callback(server.thread.join, 10)
        cleanup.callback(server.stop)

        def connect(token=None):
            headers = {"Authorization": "Bearer " + token} if token else {}
            api = Api(f"http://127.0.0.1:{server.port}", headers, 60)
            cleanup.callback(api.close)
            return api

        public = connect()
        teacher = connect(public.call("POST", "/api/auth/login", body={
            "username": "o9_teacher", "password": password})["token"])
        group = teacher.call("POST", "/api/teacher/classes", body={"name": "O9合成班"})
        issued = teacher.call("POST", f"/api/teacher/classes/{group['id']}/students",
                              body={"students": [{"username": "o9_student", "display_name": "合成学生"}]})
        initial = issued["results"][0]["temporary_password"]
        first = connect(public.call("POST", "/api/auth/login", body={
            "username": "o9_student", "password": initial})["token"])
        student = connect(first.call("POST", "/api/auth/password", body={
            "current_password": initial, "new_password": secrets.token_urlsafe(24)})["token"])
        owner = student.call("GET", "/api/auth/me")["id"]
        plan, digest = _read_plan(PLAN_PATH)
        cases, sessions = [], set()
        for case in plan["cases"]:
            runs = []
            for attempt in range(1, plan["runs_per_case"] + 1):
                run = _run_case(student, teacher, owner, case, attempt, None, "teacher-bearer",
                                digest, allow_simulator=not login_file)
                runs.append(run)
                issues = []
                if run["status"] == "complete":
                    sid = run["session_id"]
                    if login_file:
                        state = main.REPOSITORY.get(sid, owner)
                        run["patient_timings"] = [
                            {key: trace.get(key) for key in ("client_ready_ms", "first_event_ms", "answer_validated_ms")}
                            for e in state.events if e.action.value == "ask"
                            for trace in [e.result.get("adapter", {}).get("trace", {})]
                        ]
                    issues = evidence_problems(run)
                    if not issues:
                        check_teacher_access(teacher, owner, sid, source)
                    if not issues:
                        sessions.add(sid)
                if output:
                    print(run["run_id"], run["status"], issues, flush=True)
                    with (output / "runs.jsonl").open("a", encoding="utf8") as file:
                        file.write(json.dumps(run, ensure_ascii=False) + "\n")
                if not output and (issues or run["status"] != "complete"):
                    raise RuntimeError((run["run_id"], issues or run["failure"]["stage"]))
            cases.append(dict(public_id=case["public_id"], case_id=case["case_id"],
                              case_version=case["case_version"], runs=runs))
        report = summarize_o9_cases(cases, require_feedback_source=source)
        return dict(synthetic=True, formal_o9_pass=False, source=source, plan_sha256=digest,
                    unique_sessions=len(sessions), totals=report["totals"],
                    engineering_pass=report["pass"] and len(sessions) == 15 and len(cases) == 5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant-login", type=Path, help="Use live local Nexent; requires the local MCP port to be free")
    parser.add_argument("--out", type=Path, help="Fresh local evidence directory for synthetic runs")
    args = parser.parse_args()
    if args.tenant_login and not args.out:
        parser.error("Live runs require --out to retain first attempts")
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="o9-accounts-") as folder:
        result = rehearse(folder, args.tenant_login, args.out)
    if args.out:
        (args.out / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["engineering_pass"] else 1)
