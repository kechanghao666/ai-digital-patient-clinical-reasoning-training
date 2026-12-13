"""Run the student keyboard-only workflow in a fresh local simulator.

Usage: .venv/Scripts/python.exe web/e2e/student_keyboard.py [fresh-output-directory]
Creates a synthetic teacher/class/student/assignment through the real HTTP API, then opens the
real local student login page and drives the whole training loop with the keyboard only.
No existing server, database, account or real model endpoint is used.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

from o10a_stack import LiveServer, ROOT


def _call(base: str, method: str, path: str, body: dict | None = None, token: str | None = None) -> dict:
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(base + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"{method} {path} -> {exc.code}: {detail}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?")
    parser.add_argument("--case", choices=[f"CASE-{n:03d}" for n in range(1, 6)], default="CASE-004")
    parser.add_argument("--zoom", choices=["100", "125", "150", "200", "native200"], default="native200",
                        help="100=baseline, 200=viewport/DPR emulation, native200=real browser page zoom")
    parser.add_argument("--viewport", choices=["desktop", "tablet", "mobile390", "mobile320"], default="desktop",
                        help="desktop or simulated mobile viewport; not a physical-device test")
    args = parser.parse_args()
    if args.zoom == "native200" and args.viewport != "desktop":
        parser.error("--viewport cannot be combined with native200 zoom")
    node = shutil.which("node")
    browser = next((p for p in [
        os.environ.get("CHROME", ""),
        "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
        "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
        "C:/Program Files/Google/Chrome/Application/chrome.exe",
        str(Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe"),
    ] if p and Path(p).is_file()), None)
    if not node or not browser:
        raise RuntimeError("Install Node and Edge/Chrome, or set CHROME to an installed browser")
    if not (ROOT / "web/dist/index.html").is_file():
        raise RuntimeError("Build the frontend first: cd web; npm ci; npm run build")
    out = (Path(args.output).resolve() if args.output else
           ROOT / "local-only" / ("student-keyboard-" + secrets.token_hex(6)))
    out.mkdir(parents=True, exist_ok=False)
    evidence = {
        "mode": "simulator", "auth": "local", "public_case": args.case,
        "real_model_calls": 0, "isolated_data": True, "temporary_data_removed": False,
        "code_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "dirty_worktree": bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT)),
        "environment": {
            "os": platform.platform(), "python": sys.version.split()[0],
            "node": subprocess.check_output([node, "--version"], text=True).strip(),
            "browser": browser, "output": str(out), "zoom": args.zoom, "viewport": args.viewport,
        },
        "source_sha256": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in
                          ("web/e2e/student_keyboard.py", "web/e2e/student-keyboard.mjs",
                           "web/e2e/o10a_stack.py", "web/src/styles.css", "web/dist/index.html",
                           "web/dist/assets/main.js", "web/dist/assets/main.css")},
    }
    temporary = tempfile.TemporaryDirectory(prefix="patient-keyboard-")
    data = temporary.name
    try:
        for key in list(os.environ):
            if key.startswith(("NEXENT_", "EMBEDDING_", "RERANK_", "OCR_", "MCP_")):
                del os.environ[key]
        teacher_password = secrets.token_urlsafe(24)
        student = "kbdstudent"
        os.environ.update(APP_ENV="development", APP_AUTH_MODE="local", NEXENT_MODE="simulator",
                          APP_DATA_DIR=data, INTEGRATION_DB_PATH=str(Path(data) / "integration.db"),
                          KNOWLEDGE_DIR=str(ROOT / "knowledge"), WEB_DIST_DIR=str(ROOT / "web/dist"))
        from app import main as app_main
        from app.department_config import save_department_config
        save_department_config(Path(data) / "department-catalog.json", {"03", "04"},
                               {"03.01", "03.02", "03.03", "03.04", "03.05", "03.07", "04.01"},
                               "synthetic-keyboard-demo")
        app_main.ACCOUNTS.create("teacher_kbd", teacher_password, "teacher", "合成键盘教师")
        assert Path(app_main.REPOSITORY.database_path).is_relative_to(Path(data))
        assert app_main.RUNTIME.settings.mode == "simulator"
        server = LiveServer(app_main.app)
        try:
            server.start()
            base = f"http://127.0.0.1:{server.port}"
            login = _call(base, "POST", "/api/auth/login",
                          {"username": "teacher_kbd", "password": teacher_password})
            token = login["token"]
            klass = _call(base, "POST", "/api/teacher/classes", {"name": "键盘全流程演示班"}, token)
            imported = _call(base, "POST", f"/api/teacher/classes/{klass['id']}/students",
                             {"students": [{"username": student, "display_name": "合成键盘学生"}]}, token)
            result = imported["results"][0]
            if result.get("status") != "created" or not result.get("temporary_password"):
                raise RuntimeError(f"学生创建失败：{result}")
            _call(base, "POST", f"/api/teacher/classes/{klass['id']}/assignments",
                  {"case_public_id": args.case, "title": "键盘全流程", "due_date": "2026-12-31"}, token)
            env = dict(os.environ, BASE=base, STUDENT=student, STUDENT_PW=result["temporary_password"],
                       OUT=str(out), CHROME=browser, ZOOM_MODE=args.zoom, VIEWPORT_MODE=args.viewport)
            completed = subprocess.run([node, str(ROOT / "web/e2e/student-keyboard.mjs")],
                                       cwd=ROOT, env=env, timeout=600, capture_output=True, text=True,
                                       encoding="utf-8")
            (out / "browser.log").write_text(completed.stdout + completed.stderr, encoding="utf-8")
            print(completed.stdout, end="")
            evidence["browser_exit_code"] = completed.returncode
            if (out / "run.json").is_file():
                run = json.loads((out / "run.json").read_text(encoding="utf-8"))
                evidence["checks_passed"] = sum(step["ok"] for step in run["checks"])
                evidence["checks_total"] = len(run["checks"])
                evidence["session"] = run.get("session", {})
                assert completed.returncode or all(step["ok"] for step in run["checks"])
            returncode = completed.returncode
        finally:
            server.stop()
            server.thread.join(timeout=15)
            assert not server.thread.is_alive(), "Temporary API failed to shut down"
    finally:
        try:
            temporary.cleanup()
        finally:
            evidence["temporary_data_removed"] = not Path(data).exists()
            (out / "isolation.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2),
                                                encoding="utf-8")
    assert evidence["temporary_data_removed"]
    print(f"Evidence: {out}")
    return returncode


if __name__ == "__main__":
    raise SystemExit(main())