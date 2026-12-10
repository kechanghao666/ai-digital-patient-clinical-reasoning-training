#!/usr/bin/env python3
"""M5/M6 recovery drill: offline backup → isolated restore → the restored system keeps teaching.

Local drill mode restores into a new directory. In CI a second hosted job restores the build artifact.

Modes:
  drill  — build source env, backup, restore, verify (one-shot; default for local runs)
  build  — build source env and backup only; writes compare.json for a separate verify run
  verify — restore from --backup, launch the restored app, verify against --compare manifest

All data is synthetic; the simulator issues no real model calls and the business database is never
touched.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

parser = argparse.ArgumentParser(description="M5/M6 恢复演练（同机新目录）")
parser.add_argument("mode", choices=["drill", "build", "verify"])
parser.add_argument("out", help="输出目录（drill/build：必须不存在）")
parser.add_argument("--backup", help="verify：备份目录")
parser.add_argument("--compare", help="verify：比较清单 JSON（由 build 生成）")
parser.add_argument("--restored", help="verify：恢复目标目录（必须不存在；默认 OUT/restored-data）")
args = parser.parse_args()
OUT = Path(args.out).resolve()
if OUT.exists():
    raise SystemExit(f"输出目录已存在：{OUT}")
OUT.mkdir(parents=True)
TIMINGS: dict[str, float] = {}

os.environ.update({
    "APP_ENV": "development", "APP_AUTH_MODE": "local",
    "APP_DATA_DIR": str(OUT / "source-data"), "INTEGRATION_DB_PATH": str(OUT / "source-data" / "integration.db"),
    "NEXENT_MODE": "simulator", "NEXENT_BASE_URL": "", "NEXENT_API_KEY": "",
    "NEXENT_AGENT_NAME": "", "NEXENT_PATIENT_AGENT": "", "NEXENT_FEEDBACK_AGENT": "",
    "NEXENT_PATIENT_AGENT_SINGLE": "", "MCP_SERVICE_TOKEN": "",
    "EMBEDDING_BASE_URL": "", "EMBEDDING_API_KEY": "", "EMBEDDING_MODEL": "",
    "RERANK_BASE_URL": "", "RERANK_API_KEY": "", "RERANK_MODEL": "",
    "OCR_BASE_URL": "", "OCR_API_KEY": "", "OCR_MODEL": "",
})
import json as _json  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app import main  # noqa: E402
from app.backup_restore import BackupRestoreError, create_backup, restore_backup  # noqa: E402


def _build_source_and_backup(source_dir: Path, backup_dir: Path) -> dict[str, Any]:
    """Phase 1+2 for drill/build: build source env, stop writers, backup; return COMPARE manifest."""
    from app.department_config import save_department_config
    save_department_config(source_dir / "department-catalog.json", {"03", "04"},
                           {"03.01", "03.02", "03.03", "03.04", "03.05", "03.07", "04.01"},
                           "synthetic-restore-drill")
    client = TestClient(main.app)
    password = secrets.token_urlsafe(24)
    main.ACCOUNTS.create("drill_teacher", password, "teacher", "恢复演练教师（合成）")
    login = client.post("/api/auth/login", json={"username": "drill_teacher", "password": password})
    assert login.status_code == 200, login.text
    teacher_headers = {"Authorization": "Bearer " + login.json()["token"]}
    klass = client.post("/api/teacher/classes", headers=teacher_headers, json={"name": "恢复演练班"}).json()
    issued = client.post(f"/api/teacher/classes/{klass['id']}/students", headers=teacher_headers,
                         json={"students": [{"username": "drill_student", "display_name": "恢复演练学生"}]}).json()
    assert issued["results"][0]["status"] == "created", issued["results"]
    student_password = issued["results"][0]["temporary_password"]
    base = main.CASE_STORE.resolve_for_student("CASE-001", include_unpublished=True)
    assert main.CASE_STORE.teacher_dir.resolve() == (source_dir / "teacher_cases").resolve()
    draft = main.CASE_STORE.save_draft(base.model_copy(update={
        "case_id": "DRILL-STEMI", "public_id": "DRILL-001", "source_case_id": base.case_id,
        "source_version": base.version}), "synthetic-teacher")
    assignment = client.post(f"/api/teacher/classes/{klass['id']}/assignments", headers=teacher_headers,
                             json={"case_public_id": draft.public_id, "note": "恢复演练任务"}).json()

    student_login = client.post("/api/auth/login", json={"username": "drill_student", "password": student_password})
    assert student_login.status_code == 200, student_login.text
    changed = client.post("/api/auth/password", headers={"Authorization": "Bearer " + student_login.json()["token"]},
                          json={"current_password": student_password, "new_password": "Drill-Student-2026"})
    assert changed.status_code == 200, changed.text
    student_headers = {"Authorization": "Bearer " + changed.json()["token"]}

    started = client.post(f"/api/assignments/{assignment['id']}/start", headers=student_headers).json()
    session_id = started["session_id"]
    for request_id, question in (("drill-1", "怎么了？"), ("drill-2", "有高血压吗")):
        response = client.post(f"/api/sessions/{session_id}/ask", headers=student_headers,
                               json={"request_id": request_id, "question": question})
        assert response.status_code == 200, response.text
    client.post(f"/api/sessions/{session_id}/action", headers=student_headers,
                json={"request_id": "drill-order", "action": "order_exam", "payload": {"exam_id": "ex_ecg"}})
    client.post(f"/api/sessions/{session_id}/action", headers=student_headers,
                json={"request_id": "drill-wait", "action": "wait", "payload": {"minutes": 5}})
    client.post(f"/api/sessions/{session_id}/action", headers=student_headers,
                json={"request_id": "drill-diagnosis", "action": "submit_diagnosis",
                      "payload": {"diagnosis": "急性ST段抬高型心肌梗死"}})
    sealed = client.post(f"/api/sessions/{session_id}/seal", headers=student_headers,
                         json={"request_id": "drill-seal"})
    assert sealed.status_code == 200, sealed.text
    score_before = client.get(f"/api/sessions/{session_id}/score", headers=student_headers).json()
    feedback_before = client.post(f"/api/sessions/{session_id}/feedback", headers=student_headers,
                                  json={"request_id": "drill-feedback"}).json()
    assert feedback_before["items"], "源环境封存反馈未生成"
    dashboard = client.get("/api/teacher/dashboard", params={"class_id": klass["id"]}, headers=teacher_headers).json()
    sealed_training = next(row for row in dashboard["trainings"] if row["session_id"] == session_id and row["sealed"])
    assert (sealed_training["case_id"], sealed_training["case_version"]) == (draft.case_id, draft.version)
    revision = main.CASE_STORE.save_draft(draft, "synthetic-teacher")
    assert revision.version > sealed_training["case_version"]
    client.close()

    started_at = time.monotonic()
    create_backup(source_dir, source_dir / "integration.db", backup_dir, confirm_services_stopped=True)
    TIMINGS["backup_s"] = round(time.monotonic() - started_at, 2)
    return {
        "build_job": os.getenv("GITHUB_JOB"), "case_public_id": draft.public_id, "case_id": sealed_training["case_id"],
        "case_version": sealed_training["case_version"], "current_version": revision.version,
        "assignment_id": assignment["id"], "class_id": klass["id"], "class_name": "恢复演练班",
        "session_id": session_id,
        "score_total": score_before["total_score"], "score_max": score_before["max_score"],
        "score_items": [[i["item_id"], i["score"], i["max_score"]] for i in score_before["items"]],
        "feedback_items": feedback_before["items"],
        "student_username": "drill_student", "student_final_password": "Drill-Student-2026",
        "teacher_username": "drill_teacher", "teacher_password": password,
    }


def _verify_restored(backup_dir: Path, restored_dir: Path, compare: dict[str, Any],
                     out_dir: Path) -> tuple[bool, list[dict[str, Any]]]:
    """Phase 3+4: restore, launch the restored app, verify via HTTP, plus failure drills."""
    started_at = time.monotonic()
    restore_backup(backup_dir, restored_dir, confirm_services_stopped=True)
    TIMINGS["restore_s"] = round(time.monotonic() - started_at, 2)
    session_id = compare["session_id"]

    serve = out_dir / "serve_restored.py"
    serve.write_text(f'''
"""Subprocess server for the restored data directory (drill-internal)."""
import os, sys
os.environ.update({{
    "APP_ENV": "development", "APP_AUTH_MODE": "local", "APP_DATA_DIR": r"{restored_dir}",
    "INTEGRATION_DB_PATH": r"{restored_dir / 'integration.db'}", "NEXENT_MODE": "simulator",
    "NEXENT_BASE_URL": "", "NEXENT_API_KEY": "", "NEXENT_AGENT_NAME": "",
    "NEXENT_PATIENT_AGENT": "", "NEXENT_FEEDBACK_AGENT": "", "NEXENT_PATIENT_AGENT_SINGLE": "",
    "MCP_SERVICE_TOKEN": "", "EMBEDDING_BASE_URL": "", "EMBEDDING_API_KEY": "", "EMBEDDING_MODEL": "",
    "RERANK_BASE_URL": "", "RERANK_API_KEY": "", "RERANK_MODEL": "",
    "OCR_BASE_URL": "", "OCR_API_KEY": "", "OCR_MODEL": "",
}})
sys.path.insert(0, r"{ROOT / 'backend'}")
import threading, uvicorn
from app import main
server = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=0, log_level="error"))
thread = threading.Thread(target=server.run, daemon=True)
thread.start()
deadline = __import__("time").time() + 20
while not server.started:
    if __import__("time").time() > deadline:
        raise SystemExit("restored server did not start")
    __import__("time").sleep(0.02)
print("READY", server.servers[0].sockets[0].getsockname()[1], flush=True)
try:
    for _ in sys.stdin:
        pass
except KeyboardInterrupt:
    pass
server.should_exit = True
thread.join(timeout=10)
''', encoding="utf-8")

    server = subprocess.Popen([sys.executable, str(serve)], cwd=str(ROOT), stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                              encoding="utf-8", errors="replace", env={**os.environ, "PYTHONUNBUFFERED": "1"})
    line = server.stdout.readline()
    assert line.startswith("READY"), line
    base = f"http://127.0.0.1:{line.split()[1]}"

    checks: list[dict[str, Any]] = []
    def check(name: str, condition: bool, detail: str = "") -> None:
        checks.append({"name": name, "ok": bool(condition), "detail": detail})
        print(("✓" if condition else "✗"), name, detail, flush=True)

    import httpx  # noqa: E402
    with httpx.Client(base_url=base, timeout=30) as http:
        login = http.post("/api/auth/login", json={"username": compare["teacher_username"],
                                                   "password": compare["teacher_password"]})
        check("恢复后教师可登录", login.status_code == 200)
        teacher = {"Authorization": "Bearer " + login.json()["token"]}
        classes = http.get("/api/teacher/classes", headers=teacher).json()
        check("教师看到原班级", any(c["id"] == compare["class_id"] and c["name"] == compare["class_name"]
                              for c in classes), str(classes)[:120])
        detail = http.get(f"/api/teacher/classes/{compare['class_id']}", headers=teacher).json()
        check("班级名册随备份恢复", any(m["username"] == compare["student_username"] for m in detail["members"]))
        tasks = [t for t in detail["assignments"] if t["id"] == compare["assignment_id"]]
        check("原任务指向更新后的草稿版本",
              bool(tasks) and tasks[0]["case_public_id"] == compare["case_public_id"]
              and tasks[0]["case"]["case_version"] == compare["current_version"],
              f"case={tasks[0]['case_public_id']}@{tasks[0]['case']['case_version']}" if tasks else "")

        dashboard = http.get("/api/teacher/dashboard", params={"class_id": compare["class_id"]}, headers=teacher).json()
        history = [row for row in dashboard["trainings"] if row["session_id"] == session_id and row["sealed"]]
        check("封存训练保留源环境病例及版本", [(row["case_id"], row["case_version"]) for row in history]
              == [(compare["case_id"], compare["case_version"])])
        student_login = http.post("/api/auth/login", json={"username": compare["student_username"],
                                                           "password": compare["student_final_password"]})
        check("恢复后学生可登录", student_login.status_code == 200)
        student = {"Authorization": "Bearer " + student_login.json()["token"]}
        mine = http.get("/api/assignments", headers=student).json()
        check("学生看到原任务", any(t["id"] == compare["assignment_id"] for t in mine), str(mine)[:120])

        score_after = http.get(f"/api/sessions/{session_id}/score", headers=student)
        check("恢复后封存评分可访问", score_after.status_code == 200)
        score_after = score_after.json()
        check("封存评分逐项一致",
              score_after["total_score"] == compare["score_total"]
              and score_after["max_score"] == compare["score_max"]
              and [(i["item_id"], i["score"], i["max_score"]) for i in score_after["items"]]
              == [tuple(item) for item in compare["score_items"]],
              f"{score_after['total_score']}/{score_after['max_score']}")
        feedback_after = http.get(f"/api/sessions/{session_id}/feedback", headers=student)
        check("恢复后封存反馈逐项内容一致", feedback_after.status_code == 200
              and feedback_after.json()["items"] == compare["feedback_items"],
              f"items={len(compare['feedback_items'])}")

        rejected = http.post(f"/api/sessions/{session_id}/ask", headers=student,
                             json={"request_id": "drill-after-restore", "question": "还能改吗"})
        check("已封存训练继续拒写", rejected.status_code == 409, f"HTTP {rejected.status_code}")

        again = http.post(f"/api/assignments/{compare['assignment_id']}/start", headers=student).json()
        new_session = again.get("session_id")
        check("恢复后可开新训练且为新会话", bool(new_session) and new_session != session_id)
        answered = http.post(f"/api/sessions/{new_session}/ask", headers=student,
                             json={"request_id": "drill-new-1", "question": "怎么了？"})
        check("新训练问诊正常作答", answered.status_code == 200 and answered.json().get("answer"))

    # ---- failure drills
    tampered = out_dir / "backup-tampered"
    shutil.copytree(backup_dir, tampered)
    manifest_path = tampered / "manifest.json"
    tampered_manifest = _json.loads(manifest_path.read_text(encoding="utf-8"))
    for entry in tampered_manifest["files"]:
        if entry["path"] == "app.db":
            entry["sha256"] = "0" * 64
    manifest_path.write_text(_json.dumps(tampered_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tampered_target = out_dir / "tampered-target"
    refused = False
    try:
        restore_backup(tampered, tampered_target, confirm_services_stopped=True)
    except BackupRestoreError:
        refused = True
    check("清单哈希不符的备份被拒绝恢复", refused)
    check("被拒绝的目标目录保持不存在", not tampered_target.exists())

    sentinel_target = out_dir / "sentinel-target"
    sentinel_target.mkdir()
    sentinel = sentinel_target / "sentinel.txt"
    sentinel.write_text("恢复演练哨兵文件", encoding="utf-8")
    refused_existing = False
    try:
        restore_backup(backup_dir, sentinel_target, confirm_services_stopped=True)
    except BackupRestoreError:
        refused_existing = True
    check("已有目标的恢复被拒绝", refused_existing)
    check("已有目标原文件字节不变",
          sentinel.exists() and sentinel.read_text(encoding="utf-8") == "恢复演练哨兵文件"
          and list(sentinel_target.iterdir()) == [sentinel])

    # ---- cleanup
    server.stdin.close()
    try:
        server.wait(timeout=15)
        exit_code = server.returncode
        exited_normally = True
    except subprocess.TimeoutExpired:
        server.kill()
        exit_code = server.wait()
        exited_normally = False
    check("恢复后的服务进程正常退出", exited_normally and exit_code == 0, f"exit_code={exit_code}")

    return all(item["ok"] for item in checks), checks


# ------------------------------------------------------------------ main dispatch
if args.mode in ("drill", "build"):
    source = OUT / "source-data"
    backup = OUT / "backup"
    compare = _build_source_and_backup(source, backup)
    if args.mode == "build":
        (OUT / "compare.json").write_text(_json.dumps(compare, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8")
        print(_json.dumps({"ok": True, "mode": "build", "backup": str(backup),
                           "compare": str(OUT / "compare.json"), "timings_seconds": TIMINGS},
                          ensure_ascii=False))
        raise SystemExit(0)
    restored = OUT / "restored-data"
    passed, checks = _verify_restored(backup, restored, compare, OUT)
else:
    compare = _json.loads(Path(args.compare).read_text(encoding="utf-8-sig"))
    backup = Path(args.backup).resolve()
    restored = Path(args.restored).resolve() if args.restored else OUT / "restored-data"
    passed, checks = _verify_restored(backup, restored, compare, OUT)

report = {
    "schema_version": 1,
    "scope": ("同机新目录恢复" if args.mode == "drill" else "从 build 生成的备份和比较清单恢复"),
    "source_environment": compare.get("build_job"), "verification_job": os.getenv("GITHUB_JOB"),
    "backup": str(backup), "restored_data": str(restored),
    "session_id": compare["session_id"], "case_public_id": compare["case_public_id"],
    "case_id": compare["case_id"], "case_version": compare["case_version"],
    "timings_seconds": TIMINGS,
    "http_checks": checks, "passed": passed,
    "real_model_calls": 0,
    "cleanup": "演练目录由调用方决定保留或删除；本脚本不删除任何数据",
}
(OUT / "report.json").write_text(_json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(_json.dumps({"passed": passed, "timings_seconds": TIMINGS}, ensure_ascii=False))
raise SystemExit(0 if passed else 1)
