"""Whole-class rehearsal with configurable synthetic class size, plus restore drill entry.

One command builds an isolated synthetic class, runs the classroom flow for every student
(concurrent login → ask → duplicate submit → seal), then restores the sealed scores into a
fresh directory and re-reads them. The report records actual denominators: attempts, first
successes, duplicate saves, seals, seal latency P50/P95, failure reasons and restore seconds.

All data is synthetic (simulator mode, no real model calls); the business repository is never
touched. Real class size stays a parameter until the school confirms one; the report always
states the synthetic scale actually run.

Usage (reviewer side):
    .venv/Scripts/python.exe scripts/classroom_rehearsal.py <fresh-output-dir> [--students N]

Output: report.json + backup/ + restored-data/ under the output directory.
"""
from __future__ import annotations

import argparse
import json
import os
import hashlib
import math
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

parser = argparse.ArgumentParser(description="整班合成演练与恢复（隔离目录）")
parser.add_argument("out", help="输出目录（必须不存在）")
parser.add_argument("--students", type=int, default=8, help="合成班额（默认 8；真实班额待校方确认）")
parser.add_argument("--workers", type=int, default=4, help="并发学生数（默认 4）")
parser.add_argument("--inject-timeout", action="store_true", help="模拟第一名学生首次问诊超时，再以原请求重试")
parser.add_argument("--campus", choices=["general", "respiratory"], default="general",
                    help="独立合成机构配置，呼吸教学点只启用内科和呼吸专业")
args = parser.parse_args()
if args.students < 1 or args.workers < 1:
    parser.error("students 和 workers 必须为正整数")
OUT = Path(args.out).resolve()
if OUT.exists():
    raise SystemExit(f"输出目录已存在：{OUT}")
OUT.mkdir(parents=True)

SOURCE = OUT / "source-data"
SOURCE.mkdir()
os.environ.update({
    "APP_ENV": "development", "APP_AUTH_MODE": "local",
    "APP_DATA_DIR": str(SOURCE), "INTEGRATION_DB_PATH": str(SOURCE / "integration.db"),
    "NEXENT_MODE": "simulator", "NEXENT_BASE_URL": "", "NEXENT_API_KEY": "",
    "NEXENT_AGENT_NAME": "", "NEXENT_PATIENT_AGENT": "", "NEXENT_FEEDBACK_AGENT": "",
    "NEXENT_PATIENT_AGENT_SINGLE": "", "MCP_SERVICE_TOKEN": "",
})
for key in list(os.environ):
    if key.startswith(("EMBEDDING_", "RERANK_", "OCR_")):
        del os.environ[key]

from fastapi.testclient import TestClient  # noqa: E402

from app import main as app_main  # noqa: E402
from app.adapters import SimulatorPatientAdapter  # noqa: E402
from app.integration.nexent_client import NexentError  # noqa: E402
from app.backup_restore import create_backup, restore_backup  # noqa: E402
from app.department_config import save_department_config  # noqa: E402
from app.integration.runtime import IntegrationRuntime  # noqa: E402
from app.integration.config import IntegrationSettings  # noqa: E402

TEACHER_PW = "Teacher-Pass-2026"
STUDENT_PW = "Student-Pass-2026"


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = math.ceil(q * len(ordered)) - 1
    return ordered[index]


def fingerprint(state):
    return hashlib.sha256(state.model_dump_json().encode()).hexdigest()


def login(client: TestClient, username: str, password: str) -> dict[str, str]:
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["token"]}


class TimeoutOnce(SimulatorPatientAdapter):
    pending = True

    def select_facts(self, turn):
        if self.pending and turn.request_id == "q-1":
            self.pending = False
            raise NexentError("timeout", "synthetic classroom timeout")
        return super().select_facts(turn)


def run_student(index: int) -> dict[str, Any]:
    """One student: login, one question, idempotent duplicate seal retry, seal; all timed."""
    record: dict[str, Any] = {"student": f"stu-{index:03d}"}
    client = TestClient(app_main.app)
    started = time.perf_counter()
    try:
        # Concurrent login with the issued one-time password, then the forced change.
        issued = ISSUED[index - 1]  # students are numbered from 1; the issued list is 0-based
        temp_headers = login(client, record["student"], issued)
        changed = client.post("/api/auth/password", headers=temp_headers,
                              json={"current_password": issued, "new_password": STUDENT_PW})
        assert changed.status_code == 200, changed.text
        headers = login(client, record["student"], STUDENT_PW)
        record["login_ok"] = True
        record["owner_id"] = ISSUED_OWNERS[index - 1]
        start_path = f"/api/assignments/{assignment_id}/start"
        session = client.post(start_path, headers=headers).json()
        sid = session["session_id"]
        record["session_id"] = sid
        base = f"/api/sessions/{sid}"
        draft = f"合成病历 {index}：待核对气短情况"
        client.post(f"{base}/action", headers=headers, json={
            "request_id": f"draft-{index}", "action": "update_notes", "payload": {"notes": draft}
        }).raise_for_status()
        question = {"request_id": f"q-{index}", "question": "有没有气短？"}
        ask_start = time.perf_counter()
        asked = client.post(f"{base}/ask", headers=headers, json=question)
        record["ask_first_seconds"] = time.perf_counter() - ask_start
        record["ask_first_status"] = asked.status_code
        if args.inject_timeout and index == 1:
            assert asked.status_code == 504, "未得到预期的超时回执"
            state = client.get(base, headers=headers).json()["state"]
            assert state["case_notes"] == draft and not any(e["action"] == "ask" for e in state["events"])
            asked = client.post(f"{base}/ask", headers=headers, json=question)
        record["ask_ok"] = asked.status_code == 200
        record["ask_status"] = asked.status_code
        assert record["ask_ok"], f"问诊 HTTP {asked.status_code}"
        assert asked.json()["answer"] == "活动后气短。", "回答与冻结病例预期不一致"
        client.close()
        client = TestClient(app_main.app)
        headers = login(client, record["student"], STUDENT_PW)
        resumed = client.post(start_path, headers=headers).json()
        assert resumed == {"session_id": sid, "resumed": True}, "重新登录未恢复原训练"
        # Model a lost response by resending the same request after reconnecting.
        replay = client.post(f"{base}/ask", headers=headers, json=question).json()
        assert replay["timing"]["replayed"] and replay["event"]["event_id"] == asked.json()["event"]["event_id"]
        detail = client.get(base, headers=headers).json()["state"]
        assert detail["case_notes"] == draft, "重连后病历丢失或串号"
        asks = [e for e in detail["events"] if e["action"] == "ask"]
        assert len(asks) == 1 and asks[0]["event_id"] == replay["event"]["event_id"], "问诊丢失或重复"
        assert asks[0]["result"]["answer"] == asked.json()["answer"], "保存与回执不一致"
        record["ask_verified"] = True
        record["resumed"] = True
        seal_start = time.perf_counter()
        # Duplicate seal with the SAME request id: the retry must be idempotent, never a second seal.
        first = client.post(f"/api/sessions/{sid}/seal", headers=headers, json={"request_id": f"seal-{index}"})
        record["seal_seconds"] = round(time.perf_counter() - seal_start, 4)
        record["seal_ok"] = first.status_code == 200
        assert record["seal_ok"], f"封存 HTTP {first.status_code}"
        before = app_main.REPOSITORY.get(sid, record["owner_id"])
        record["sealed_digest"] = fingerprint(before)
        retry = client.post(f"/api/sessions/{sid}/seal", headers=headers, json={"request_id": f"seal-{index}"})
        record["seal_ok"] = first.status_code == 200
        record["seal_status"] = first.status_code
        record["duplicate_seal_status"] = retry.status_code
        after = app_main.REPOSITORY.get(sid, record["owner_id"])
        seals = sum(e.action.value == "seal" for e in after.events)
        record["duplicate_saved"] = max(0, seals - 1)
        record["idempotent"] = (retry.status_code == 200 and seals == 1 and after.sealed
                                and first.json()["event"]["event_id"] == retry.json()["event"]["event_id"]
                                and fingerprint(after) == record["sealed_digest"])
        assert record["idempotent"], "重复交卷回执或持久记录不一致"
        score = client.get(f"/api/sessions/{sid}/score", headers=headers)
        record["score_ok"] = score.status_code == 200
        if score.status_code == 200:
            record["total"] = score.json()["total_score"]
            record["max"] = score.json()["max_score"]
        assert record["score_ok"], f"成绩 HTTP {score.status_code}"
        record["elapsed_s"] = round(time.perf_counter() - started, 3)
    except Exception as exc:  # keep the failure for the report's denominator
        record["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        client.close()
    return record


# ------------------------------------------------------------------ build the synthetic class
settings = IntegrationSettings(
    mode="simulator", nexent_base_url="", nexent_api_key="",
    patient_agent_name="", feedback_agent_name="",
    connect_timeout_s=1.0, first_event_timeout_s=1.0, total_timeout_s=5.0, turn_ttl_s=60.0,
    mcp_service_token="", integration_db_path=SOURCE / "integration.db",
    knowledge_dir=ROOT / "knowledge",
)
app_main.RUNTIME = IntegrationRuntime(settings)
if args.inject_timeout:
    adapter = TimeoutOnce()
    app_main.RUNTIME.patient_adapter = lambda: adapter
respiratory = args.campus == "respiratory"
save_department_config(SOURCE / "department-catalog.json", {"03"} if respiratory else {"03", "04"},
                       {"03.01"} if respiratory else {"03.01", "03.02", "03.03", "03.04", "03.05", "03.07", "04.01"},
                       "synthetic-classroom-" + args.campus)
bootstrap = TestClient(app_main.app)
app_main.ACCOUNTS.create("class_teacher", TEACHER_PW, "teacher", "整班演练教师（合成）")
teacher_headers = login(bootstrap, "class_teacher", TEACHER_PW)
klass = bootstrap.post("/api/teacher/classes", headers=teacher_headers,
                       json={"name": f"整班演练班（合成 {args.students} 人）"}).json()
if respiratory:
    available_cases = bootstrap.get("/api/cases", headers=teacher_headers)
    available_cases.raise_for_status()
    if {c["public_id"] for c in available_cases.json()} != {"CASE-004"}:
        raise RuntimeError("呼吸教学点启用范围与病例库不符")
assignment_id = bootstrap.post(f"/api/teacher/classes/{klass['id']}/assignments", headers=teacher_headers,
                               json={"case_public_id": "CASE-004"}).json()["id"]
student_names = [f"stu-{i:03d}" for i in range(1, args.students + 1)]
ISSUED: list[str] = []
ISSUED_OWNERS: list[str] = []
# The normal roster endpoint accepts at most 300 students in one import.
for offset in range(0, len(student_names), 300):
    names = student_names[offset:offset + 300]
    response = bootstrap.post(f"/api/teacher/classes/{klass['id']}/students", headers=teacher_headers,
                              json={"students": [{"username": name} for name in names]})
    response.raise_for_status()
    rows = {row["username"]: row for row in response.json()["results"]}
    for name in names:
        if rows[name]["status"] != "created":
            raise RuntimeError(f"合成账号未创建：{name}")
        ISSUED.append(rows[name]["temporary_password"])
with app_main.ACCOUNTS.connect() as db:
    for name in student_names:
        ISSUED_OWNERS.append(db.execute(
            "SELECT id FROM accounts WHERE username=?", (name,)).fetchone()["id"])

# ------------------------------------------------------------------ concurrent classroom run
t0 = time.perf_counter()
records: list[dict[str, Any]] = []
with ThreadPoolExecutor(max_workers=args.workers) as pool:
    futures = {pool.submit(run_student, i + 1): i + 1 for i in range(args.students)}
    for future in as_completed(futures):
        records.append(future.result())
records.sort(key=lambda r: r["student"])
wall_s = round(time.perf_counter() - t0, 3)

bootstrap.close()
seal_latencies = [r["seal_seconds"] for r in records if r.get("seal_ok")]
ask_latencies = [r["ask_first_seconds"] for r in records if "ask_first_seconds" in r]
report: dict[str, Any] = {
    "basis_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
    "dirty_worktree": bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT)),
    "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    "resumed_count": sum(bool(r.get("resumed")) for r in records),
    "synthetic": True, "mode": "simulator", "real_model_calls": 0,
    "campus": args.campus,
    "class_size": args.students, "workers": args.workers,
    "denominator": args.students,
    "login_first_success": sum(1 for r in records if r.get("login_ok")),
    "timeout_requested": args.inject_timeout,
    "ask_first_success": sum(r.get("ask_first_status") == 200 for r in records),
    "ask_first_correct_saved_within_5s": sum(1 for r in records if r.get("ask_verified")
                                            and r["ask_first_status"] == 200 and r["ask_first_seconds"] <= 5),
    "ask_first_p50_s": percentile(ask_latencies, 0.5),
    "ask_first_p95_s": percentile(ask_latencies, 0.95),
    "ask_timeout_recovered": sum(1 for r in records if r.get("ask_first_status") == 504 and r.get("ask_verified")),
    "draft_and_single_ask_verified": sum(bool(r.get("ask_verified")) for r in records),
    "seal_first_success": sum(1 for r in records if r.get("seal_ok")),
    "duplicate_seal_rejected_or_idempotent": sum(
        1 for r in records if r.get("idempotent")),
    "duplicate_saved": sum(r.get("duplicate_saved", 0) for r in records),
    "sealed_count": sum(1 for r in records if r.get("seal_ok")),
    "seal_elapsed_p50_s": percentile(seal_latencies, 0.5),
    "seal_elapsed_p95_s": percentile(seal_latencies, 0.95),
    "wall_seconds": wall_s,
    "failures": {r["student"]: r["error"] for r in records if r.get("error")},
    "records": records,
    "notice": f"合成班额 {args.students} 人、并发 {args.workers}：真实班额未确认，规模仅为本机合成口径。",
}

# ------------------------------------------------------------------ backup + isolated restore drill
backup_dir = OUT / "backup"
restored_dir = OUT / "restored-data"
restore_seconds: float | None = None
restore_check: dict[str, Any] = {}
try:
    manifest = create_backup(SOURCE, SOURCE / "integration.db", backup_dir,
                             confirm_services_stopped=True)
    report["backup_manifest_ok"] = bool(manifest.get("files"))
    t1 = time.perf_counter()
    restore_backup(backup_dir, restored_dir, confirm_services_stopped=True)
    restore_seconds = round(time.perf_counter() - t1, 3)
    # Read the sealed scores back from the RESTORED copy at the repository layer: the student
    # sessions belong to student accounts, so an HTTP owner check would need their tokens again;
    # the score values are what the drill compares.
    os.environ.update({"APP_DATA_DIR": str(restored_dir),
                       "INTEGRATION_DB_PATH": str(restored_dir / "integration.db")})
    repository = __import__("app.storage", fromlist=["SessionRepository"]).SessionRepository(
        restored_dir / "app.db")
    mismatches = []
    for record in records:
        if not record.get("sealed_digest"):
            mismatches.append({"student": record["student"], "source_seal_missing": True})
            continue
        try:
            state = repository.get(record["session_id"], record["owner_id"])
        except KeyError:
            mismatches.append({"student": record["student"], "missing": True})
            continue
        if state.score_snapshot is None:
            mismatches.append({"student": record["student"], "score_missing": True})
            continue
        if (fingerprint(state) != record["sealed_digest"] or not state.sealed
                or state.score_snapshot.total_score != record.get("total")
                or state.score_snapshot.max_score != record.get("max")):
            mismatches.append({"student": record["student"], "score_changed": True})
    restore_check = {"expected": args.students, "matched": args.students - len(mismatches), "mismatch_count": len(mismatches), "mismatches": mismatches[:10]}
except Exception as exc:
    report["restore_error"] = f"{type(exc).__name__}: {exc}"

report["restore_seconds"] = restore_seconds
report["restore_check"] = restore_check
(OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

failures = report["failures"]
print(f"班额 {args.students}｜登录 {report['login_first_success']}/{args.students}｜"
      f"封存 {report['sealed_count']}/{args.students}｜重复提交 {report['duplicate_seal_rejected_or_idempotent']} 幂等｜"
      f"P50 {report['seal_elapsed_p50_s']}s / P95 {report['seal_elapsed_p95_s']}s｜"
      f"恢复 {restore_seconds}s｜恢复后成绩不一致 {restore_check.get('mismatch_count', 'N/A')} 条")
if failures:
    print(f"失败 {len(failures)} 条：", json.dumps(failures, ensure_ascii=False)[:400])
if report.get("restore_error"):
    print(f"恢复失败：{report['restore_error']}")
print(f"报告：{OUT / 'report.json'}")
raise SystemExit(0 if not failures and report.get("backup_manifest_ok") and restore_check.get("matched") == args.students
                 and report["duplicate_seal_rejected_or_idempotent"] == args.students else 1)
