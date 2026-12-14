"""Isolated O9 rehearsal with real local accounts and simulated feedback."""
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


def rehearse(data):
    for key in list(os.environ):
        if key.startswith(("NEXENT_", "EMBEDDING_", "RERANK_", "OCR_", "MCP_")):
            del os.environ[key]
    os.environ.update(APP_ENV="development", APP_AUTH_MODE="local", APP_DATA_DIR=data,
                      INTEGRATION_DB_PATH=str(Path(data) / "integration.db"),
                      KNOWLEDGE_DIR=str(ROOT / "knowledge"), NEXENT_MODE="simulator")
    from app import main
    from app.department_config import save_department_config

    if main.RUNTIME.settings.mode != "simulator" or not Path(main.REPOSITORY.database_path).is_relative_to(data):
        raise RuntimeError("Isolation check failed")
    save_department_config(Path(data) / "department-catalog.json", {"03", "04"},
                           {"03.01", "03.02", "03.03", "03.04", "03.05", "03.07", "04.01"},
                           "synthetic-o9")
    password = secrets.token_urlsafe(24)
    main.ACCOUNTS.create("o9_teacher", password, "teacher", "合成教师")
    with ExitStack() as cleanup:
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
                                digest, allow_simulator=True)
                if run["status"] != "complete":
                    raise RuntimeError((run["run_id"], run["failure"]["stage"], run["failure"]["message"]))
                sid = run["session_id"]
                check_teacher_access(teacher, owner, sid, "local_rules")
                if problems := evidence_problems(run):
                    raise RuntimeError((run["run_id"], problems))
                sessions.add(sid)
                runs.append(run)
            cases.append(dict(public_id=case["public_id"], case_id=case["case_id"],
                              case_version=case["case_version"], runs=runs))
        report = summarize_o9_cases(cases, require_feedback_source="local_rules")
        return dict(synthetic=True, formal_o9_pass=False, source="local_rules", plan_sha256=digest,
                    unique_sessions=len(sessions), totals=report["totals"],
                    engineering_pass=report["pass"] and len(sessions) == 15 and len(cases) == 5)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="o9-accounts-") as folder:
        result = rehearse(folder)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["engineering_pass"] else 1)
