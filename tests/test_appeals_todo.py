"""学生异议 → 教师待办 → 独立裁定 → 学生读结论 的全链路回归。

覆盖范围：
- CAP 气短两问场景（runs[39] 的工程复现）：评分理由逐项列出已取得与仍缺的原子；
- 学生只能对本人已封存训练的失分项提异议，请求幂等、待处理期间不重复提交；
- 教师待办区分学生异议/系统无法判定/反馈待发布，显示班级、学生、病例版本并给出直达入口；
- 教师保存独立评分裁定后异议自动标记已处理，学生侧可见裁定结论，原分不变；
- 另一教师看不到他人班级学生的异议；学生不能访问教师待办。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from app import main
from app.accounts import AccountStore
from app.integration.runtime import IntegrationRuntime
from app.roster import roster_for
from test_integration import settings_for
from test_cases_config import Api

TEACHER_PW = "Teacher-Pass-2026"
STUDENT_PW = "Student-Pass-2026"


@pytest.fixture
def env(tmp_path, monkeypatch):
    """教师/两班学生 + 隔离的集成库（申诉、评分裁定、反馈共用一个临时 integration.db）。"""
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("APP_AUTH_MODE", "local")
    api = Api(tmp_path / "biz", monkeypatch)
    monkeypatch.setattr(main, "RUNTIME", IntegrationRuntime(settings_for(tmp_path, mode="simulator")))
    accounts = AccountStore(tmp_path / "accounts.db")
    monkeypatch.setattr(main, "ACCOUNTS", accounts)
    accounts.create("teacher-a", TEACHER_PW, "teacher", "王老师")
    accounts.create("teacher-b", TEACHER_PW, "teacher", "李老师")
    roster = roster_for(accounts)
    with accounts.connect() as db:
        teacher_a = db.execute("SELECT id FROM accounts WHERE username='teacher-a'").fetchone()["id"]
        teacher_b = db.execute("SELECT id FROM accounts WHERE username='teacher-b'").fetchone()["id"]
    klass = roster.create_class(teacher_a, "临床2024级1班")
    added = roster.add_students(klass["id"], teacher_a, [{"username": "stu-zhang", "display_name": "张三"}])
    temp_pw = next(r["temporary_password"] for r in added if r["username"] == "stu-zhang")
    klass_b = roster.create_class(teacher_b, "另一位教师的班")
    added_b = roster.add_students(klass_b["id"], teacher_b, [{"username": "stu-li", "display_name": "李四"}])
    temp_pw_b = next(r["temporary_password"] for r in added_b if r["username"] == "stu-li")

    def login(username: str, password: str):
        response = api.client.post("/api/auth/login", json={"username": username, "password": password})
        assert response.status_code == 200, response.text
        return {"Authorization": "Bearer " + response.json()["token"]}, response.json()["user"]

    teacher, _ = login("teacher-a", TEACHER_PW)
    teacher_b_hdr, _ = login("teacher-b", TEACHER_PW)
    student, student_user = login("stu-zhang", temp_pw)
    changed = api.client.post("/api/auth/password", headers=student,
                              json={"current_password": temp_pw, "new_password": STUDENT_PW})
    assert changed.status_code == 200, changed.text
    student, student_user = login("stu-zhang", STUDENT_PW)
    student_b, student_b_user = login("stu-li", temp_pw_b)
    changed = api.client.post("/api/auth/password", headers=student_b,
                              json={"current_password": temp_pw_b, "new_password": STUDENT_PW})
    assert changed.status_code == 200, changed.text
    student_b, student_b_user = login("stu-li", STUDENT_PW)
    return {
        "api": api, "teacher": teacher, "teacher_b": teacher_b_hdr,
        "student": student, "student_user": student_user,
        "student_b": student_b, "student_b_user": student_b_user,
        "roster": roster, "class_name": "临床2024级1班",
    }


def _two_question_dyspnea_session(env, *, order_spo2=False) -> tuple[str, dict, dict]:
    """runs[39] 场景的工程复现：只问气短和呼吸困难，不问休息缓解，封存后气短项 0/1。"""
    api = env["api"]
    sid = api.client.post("/api/sessions?case_id=CAP-001", headers=env["student"]).json()["session_id"]
    for question in ("有没有气短？", "呼吸困难吗？"):
        response = api.client.post(f"/api/sessions/{sid}/ask", headers=env["student"],
                                   json={"request_id": f"q{question}", "question": question})
        assert response.status_code == 200, response.text
    if order_spo2:
        assert api.client.post(f"/api/sessions/{sid}/action", headers=env["student"], json={
            "request_id": "exam", "action": "order_exam", "payload": {"exam_id": "ex_spo2"}}).status_code == 200
    sealed = api.client.post(f"/api/sessions/{sid}/seal", headers=env["student"],
                             json={"request_id": "seal-1"})
    assert sealed.status_code == 200, sealed.text
    score = api.client.get(f"/api/sessions/{sid}/score", headers=env["student"]).json()
    dyspnea = next(i for i in score["items"] if i["item_id"] == "f_dyspnea")
    assert dyspnea["score"] == 0 and dyspnea["max_score"] == 1
    return sid, score, dyspnea


def test_dyspnea_reason_names_obtained_and_missing_atoms(env):
    """CAP 气短只取得活动耐量时，理由分别列出已取得与仍缺的信息（runs[39] 的教学缺口呈现）。"""
    _, _, dyspnea = _two_question_dyspnea_session(env)
    assert "已取得：活动后气短" in dyspnea["reason"]
    assert "仍缺：休息时气短是否缓解" in dyspnea["reason"]
    # 评分响应附带量表原文，供复盘目标与申诉选择使用。
    assert dyspnea["description"] == "询问气短和呼吸困难"


def test_appeal_validation_and_idempotency(env):
    api, student = env["api"], env["student"]
    sid, score, _ = _two_question_dyspnea_session(env, order_spo2=True)
    full = next(i for i in score["items"] if i["item_id"] == "ex_spo2")
    assert full["score"] == full["max_score"] > 0
    stewardship = next(i for i in score["items"] if i["item_id"] == "exam_stewardship")
    assert stewardship["evidence_event_ids"] == full["evidence_event_ids"]
    base = f"/api/sessions/{sid}/appeal"

    # 未封存的训练不能申诉（先开一个新训练）。
    fresh = api.client.post("/api/sessions?case_id=CAP-001", headers=student).json()["session_id"]
    assert api.client.post(f"/api/sessions/{fresh}/appeal", headers=student,
                           json={"request_id": "x", "item_ids": ["f_dyspnea"], "message": "x"}).status_code == 409
    # 满分项、不存在的项、不属于本训练的证据均被拒绝。
    assert api.client.post(base, headers=student,
                           json={"request_id": "r1", "item_ids": [full["item_id"]],
                                 "message": "满分项"}).status_code == 422
    assert api.client.post(base, headers=student,
                           json={"request_id": "r1", "item_ids": ["f_nope"], "message": "x"}).status_code == 422
    assert api.client.post(base, headers=student,
                           json={"request_id": "r1", "item_ids": ["f_dyspnea"], "message": "x",
                                 "evidence_event_ids": ["ev-fake"]}).status_code == 422

    # 有效申诉；同一请求重放幂等，不产生第二条。
    payload = {"request_id": "r1", "item_ids": ["f_dyspnea"],
               "message": "我分两轮询问了气短和呼吸困难，请老师核对封存前的问答记录。",
               "evidence_event_ids": []}
    first = api.client.post(base, headers=student, json=payload)
    assert first.status_code == 200, first.text
    assert first.json()["appeal"]["status"] == "pending"
    replay = api.client.post(base, headers=student, json=payload)
    assert replay.json()["appeal"]["appeal_id"] == first.json()["appeal"]["appeal_id"]
    # 待处理期间不能提交新的异议。
    assert api.client.post(base, headers=student,
                           json={"request_id": "r2", "item_ids": ["f_dyspnea"],
                                 "message": "第二条"}).status_code == 409
    # 其他学生看不到这条训练。
    assert api.client.get(f"/api/sessions/{sid}/appeals",
                          headers=env["student_b"]).status_code in (401, 403, 404)


def test_teacher_todo_lists_appeal_with_class_and_case(env):
    api = env["api"]
    sid, _, _ = _two_question_dyspnea_session(env)
    response = api.client.post(f"/api/sessions/{sid}/appeal", headers=env["student"],
                               json={"request_id": "r1", "item_ids": ["f_dyspnea"],
                                     "message": "两问覆盖气短主题，请复核。"})
    assert response.status_code == 200, response.text

    todo = api.client.get("/api/teacher/todo", headers=env["teacher"]).json()
    assert todo["counts"]["appeal"] == 1
    entry = next(e for e in todo["entries"] if e["kind"] == "appeal")
    assert entry["display_name"] == "张三" and entry["class_name"] == env["class_name"]
    url = f"/api/teacher/scores/{sid}?owner_id={entry['owner_id']}"
    record = api.client.get(url, headers=env["teacher"]).json()
    assert record["display_name"] == entry["display_name"]
    assert record["class_name"] == entry["class_name"]
    assert entry["public_id"] == "CASE-004" and entry["case_version"] == 2
    assert entry["session_id"] == sid and entry["owner_id"] == env["student_user"]["id"]
    assert "f_dyspnea" in entry["detail"]

    # 另一位教师看不到本班学生的异议；学生身份不能访问教师待办。
    other = api.client.get("/api/teacher/todo", headers=env["teacher_b"]).json()
    assert other["counts"]["appeal"] == 0
    assert api.client.get("/api/teacher/todo", headers=env["student"]).status_code in (401, 403)
    assert api.client.get("/api/teacher/todo", headers={}).status_code in (401, 403)


def test_appeal_resolved_by_adjudication_and_student_reads_conclusion(env):
    api = env["api"]
    sid, score, _ = _two_question_dyspnea_session(env)
    assert api.client.post(f"/api/sessions/{sid}/appeal", headers=env["student"],
                           json={"request_id": "r1", "item_ids": ["f_dyspnea"],
                                 "message": "两问覆盖气短主题，请复核。"}).status_code == 200
    owner_id = env["student_user"]["id"]

    # 教师复核记录里带有该待处理异议。
    record = api.client.get(f"/api/teacher/scores/{sid}?owner_id={owner_id}",
                            headers=env["teacher"]).json()
    assert record["appeals"][0]["status"] == "pending"

    # 教师逐项裁定（维持原分但补充说明），保存后异议被本版裁定处理。
    items = [{"item_id": i["item_id"], "score": i["score"],
              "reason": i["reason"] if i["score"] < i["max_score"] else "达到量表要求",
              "evidence_event_ids": i["evidence_event_ids"]}
             for i in record["original_score"]["items"]]
    payload = {
        "owner_id": owner_id, "request_id": "rev1", "expected_revision": 0, "appeal_id": record["appeals"][0]["appeal_id"],
        "reason": "学生异议复核：两问覆盖气短主题但未引出休息缓解信息，维持原分。",
        "confirmed": True, "items": items}
    path = f"/api/teacher/scores/{sid}"
    post = lambda body: api.client.post(path, headers=env["teacher"], json=body)
    assert post(dict(payload, appeal_id=999)).status_code == 409
    saved = post(payload)
    assert saved.status_code == 200, saved.text
    assert saved.json()["resolved_appeals"] == 1

    # 学生读裁定结论与异议状态；原规则评分保持不变。
    review = api.client.get(f"/api/sessions/{sid}/score-review", headers=env["student"]).json()
    assert review["revision"] == 1
    appeal = api.client.get(f"/api/sessions/{sid}/appeals", headers=env["student"]).json()["appeals"][0]
    assert appeal["status"] == "resolved" and appeal["resolved_revision"] == 1
    assert [d["item_id"] for d in appeal["decisions"]] == ["f_dyspnea"]
    refreshed = api.client.get(f"/api/sessions/{sid}/score", headers=env["student"]).json()
    assert refreshed["total_score"] == score["total_score"]

    # 待办随之更新：异议清零。
    todo = api.client.get("/api/teacher/todo", headers=env["teacher"]).json()
    assert todo["counts"]["appeal"] == 0
    late = api.client.post(f"/api/sessions/{sid}/appeal", headers=env["student"], json={
        "request_id": "late", "item_ids": ["f_dyspnea"], "message": "请再核对第二次问诊"})
    assert late.json()["appeal"]["appeal_id"] == 2
    assert post(payload).json()["revision"] == 1
    assert post(dict(payload, request_id="ordinary", expected_revision=1, appeal_id=None)).json()["resolved_appeals"] == 0
    assert api.client.get("/api/teacher/todo", headers=env["teacher"]).json()["counts"]["appeal"] == 1


def test_order_classification_normal_abnormal_and_pending(env):
    api, student = env["api"], env["student"]
    sid = api.client.post("/api/sessions?case_id=CAP-001", headers=student).json()["session_id"]
    api.client.post(f"/api/sessions/{sid}/action", headers=student,
                    json={"request_id": "o1", "action": "order_exam", "payload": {"exam_id": "ex_spo2"}})
    state = api.client.get(f"/api/sessions/{sid}", headers=student).json()["state"]
    # 即时回报：92%（偏低）≠ 病例正常值 → 异常。
    spo2 = next(o for o in state["orders"] if o["exam_name"] == "血氧饱和度")
    assert spo2["classification"] == "abnormal"
    # 开一份延迟回报的检查 → pending 无判定。
    api.client.post(f"/api/sessions/{sid}/action", headers=student,
                    json={"request_id": "o2", "action": "order_exam", "payload": {"exam_id": "ex_cxr"}})
    state = api.client.get(f"/api/sessions/{sid}", headers=student).json()["state"]
    cxr = next(o for o in state["orders"] if o["exam_name"] == "胸部X线")
    assert cxr["state"] == "pending" and cxr["classification"] is None
    # 病例未配置的目录检查（心脏超声，40 分钟回报）：等待后回报中性结果 → 病例未提供。
    from app import exam_catalog
    echo_id = next(e.catalog_id for e in exam_catalog.CATALOG if e.name == "心脏超声")
    api.client.post(f"/api/sessions/{sid}/action", headers=student,
                    json={"request_id": "o3", "action": "order_exam", "payload": {"exam_id": echo_id}})
    api.client.post(f"/api/sessions/{sid}/action", headers=student,
                    json={"request_id": "w1", "action": "wait", "payload": {"minutes": 40}})
    state = api.client.get(f"/api/sessions/{sid}", headers=student).json()["state"]
    echo = next(o for o in state["orders"] if o["exam_name"] == "心脏超声")
    assert echo["state"] == "ready" and echo["classification"] == "not_provided"
    assert "未提供" in echo["result"]
    # 等待期间胸片也到时间：回报并按病例负性值判定（浸润影 → 异常）。
    cxr = next(o for o in state["orders"] if o["exam_name"] == "胸部X线")
    assert cxr["state"] == "ready" and cxr["classification"] == "undeterminable"


def test_session_list_reports_feedback_status(env):
    api, student = env["api"], env["student"]
    sid, _, _ = _two_question_dyspnea_session(env)
    listing = api.client.get("/api/sessions", headers=student).json()
    row = next(s for s in listing if s["session_id"] == sid)
    assert row["feedback_status"] == "none"
    # 生成反馈后（本地规则路径）状态变为 local_rules。
    generated = api.client.post(f"/api/sessions/{sid}/feedback", headers=student,
                                json={"request_id": "fb1"})
    assert generated.status_code == 200, generated.text
    listing = api.client.get("/api/sessions", headers=student).json()
    row = next(s for s in listing if s["session_id"] == sid)
    assert row["feedback_status"] == "local_rules"
    # 学生只能看到自己的训练记录。
    other = api.client.get("/api/sessions", headers=env["student_b"]).json()
    assert all(s["session_id"] != sid for s in other)

def test_todo_reflects_feedback_publication(env):
    sid, _, _ = _two_question_dyspnea_session(env)
    store = main.RUNTIME.feedback_store
    owner = env["student_user"]["id"]
    store.save_once(sid, owner, "nexent", [], "draft", {})
    counts = lambda: env["api"].client.get("/api/teacher/todo", headers=env["teacher"]).json()["counts"]
    status = lambda: env["api"].client.get("/api/sessions", headers=env["student"]).json()[0]["feedback_status"]
    assert counts()["feedback_pending"] == 1 and status() == "pending_teacher_review"
    store.append_review(sid, owner, "teacher", "published", 0, "已复核", [], "draft")
    assert counts()["feedback_pending"] == 0 and status() == "teacher_reviewed"


def test_negative_finding_is_not_a_normal_exam():
    from types import SimpleNamespace
    from app.models import ExamState
    case = main.CASE_STORE.get("STROKE-001", 2)
    for result, expected in [("未见出血", "undeterminable"), ("正常范围", "normal"), ("明显降低", "abnormal")]:
        order = SimpleNamespace(state=ExamState.READY, exam_id="ex_ct_head", result=result)
        assert main._order_classification(case, order) == expected
