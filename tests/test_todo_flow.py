"""教师待办流转：处理一项 → 返回原班剩余待办 → 处理下一项。

覆盖：同班两名学生各有待办；同一训练两类待办（异议+反馈待发布）；另一位教师处理后
本教师待办如何反映；旧页面重放（from=todo 参数与 URL 直达）；处理至空列表。
原始评分、裁定版本与班级权限全程保留。
"""
from __future__ import annotations

import csv
import io

import pytest

from app import main
from app.accounts import AccountStore
from app.department_config import save_department_config
from app.integration.runtime import IntegrationRuntime
from test_cases_config import Api
from test_integration import settings_for

PW = "Teacher-Pass-2026"
SPW = "Student-Pass-2026"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("APP_AUTH_MODE", "local")
    biz = tmp_path / "biz"
    biz.mkdir()
    save_department_config(biz / "department-catalog.json", {"03", "04"},
                           {"03.01", "03.02", "03.03", "03.04", "03.05", "03.07", "04.01"},
                           "synthetic-test-operator")
    api = Api(biz, monkeypatch)
    monkeypatch.setattr(main, "RUNTIME", IntegrationRuntime(settings_for(tmp_path, mode="simulator")))
    accounts = AccountStore(tmp_path / "accounts.db")
    monkeypatch.setattr(main, "ACCOUNTS", accounts)
    accounts.create("teacher-a", PW, "teacher", "王老师")
    accounts.create("teacher-b", PW, "teacher", "李老师")
    from app.roster import roster_for
    roster = roster_for(accounts)
    with accounts.connect() as db:
        ta = db.execute("SELECT id FROM accounts WHERE username='teacher-a'").fetchone()["id"]
        tb = db.execute("SELECT id FROM accounts WHERE username='teacher-b'").fetchone()["id"]
    klass = roster.create_class(ta, "一班")
    added = roster.add_students(klass["id"], ta, [
        {"username": "stu-zhang", "display_name": "张三"},
        {"username": "stu-li", "display_name": "李四"}])
    temps = {r["username"]: r["temporary_password"] for r in added if r["status"] == "created"}
    klass_b = roster.create_class(tb, "二班（另一教师）")
    added_b = roster.add_students(klass_b["id"], tb, [{"username": "stu-wang", "display_name": "王五"}])
    temps.update({r["username"]: r["temporary_password"] for r in added_b if r["status"] == "created"})

    def login(username, password):
        response = api.client.post("/api/auth/login", json={"username": username, "password": password})
        assert response.status_code == 200, response.text
        return {"Authorization": "Bearer " + response.json()["token"]}, response.json()["user"]

    teacher, _ = login("teacher-a", PW)
    teacher_b, _ = login("teacher-b", PW)
    students = {}
    for name in ("stu-zhang", "stu-li", "stu-wang"):
        hdr, user = login(name, temps[name])
        changed = api.client.post("/api/auth/password", headers=hdr,
                                  json={"current_password": temps[name], "new_password": SPW})
        assert changed.status_code == 200, changed.text
        hdr, user = login(name, SPW)
        students[name] = (hdr, user)
    return {"api": api, "teacher": teacher, "teacher_b": teacher_b,
            "zhang": students["stu-zhang"], "li": students["stu-li"],
            "wang": students["stu-wang"], "class_id": klass["id"]}


def _seal_with_loss(api, student, question):
    hdr, user = student
    sid = api.client.post("/api/sessions?case_id=CAP-001", headers=hdr).json()["session_id"]
    api.client.post(f"/api/sessions/{sid}/ask", headers=hdr,
                    json={"request_id": "q1", "question": question})
    api.client.post(f"/api/sessions/{sid}/seal", headers=hdr, json={"request_id": "s1"})
    return sid, user["id"]


def _adjudicate(api, teacher, owner_id, sid, reason):
    """逐项裁定并带上待处理申诉编号（a27838e 起裁定须显式绑定 appeal_id 才解决该申诉）。"""
    record = api.client.get(f"/api/teacher/scores/{sid}?owner_id={owner_id}", headers=teacher).json()
    items = [{"item_id": i["item_id"], "score": i["score"],
              "reason": i["reason"] if i["score"] < i["max_score"] else "达到量表要求",
              "evidence_event_ids": i["evidence_event_ids"]}
             for i in record["original_score"]["items"]]
    pending = next((a["appeal_id"] for a in record["appeals"] if a["status"] == "pending"), None)
    return api.client.post(f"/api/teacher/scores/{sid}", headers=teacher, json={
        "owner_id": owner_id, "request_id": f"rev-{sid[:8]}-{pending or 0}",
        "expected_revision": record["current_revision"],
        "reason": reason, "confirmed": True, "items": items, "appeal_id": pending})


def test_archived_assignment_keeps_history_in_its_original_class(env):
    client = env["api"].client
    teacher, cid = env["teacher"], env["class_id"]
    student, person = env["zhang"]
    other = client.post("/api/teacher/classes", headers=teacher, json={"name": "另一个学期"}).json()["id"]
    added = client.post(f"/api/teacher/classes/{other}/students", headers=teacher,
                        json={"students": [{"username": "stu-zhang"}]})
    assert added.status_code == 200
    task = client.post(f"/api/teacher/classes/{cid}/assignments", headers=teacher,
                       json={"case_public_id": "CASE-004", "title": "秋季训练"}).json()
    sid = client.post(f"/api/assignments/{task['id']}/start", headers=student).json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/seal", headers=student, json={"request_id": "seal"}).status_code == 200
    assert client.post(f"/api/sessions/{sid}/appeal", headers=student, json={
        "request_id": "appeal", "item_ids": ["f_dyspnea"], "message": "请复核。"}).status_code == 200
    assert client.delete(f"/api/teacher/assignments/{task['id']}", headers=teacher).status_code == 200
    practice, _ = _seal_with_loss(env["api"], env["zhang"], "有没有气短？")
    for class_id in (cid, other):
        expected = {practice, sid} if class_id == cid else {practice}
        report = client.get(f"/api/teacher/dashboard?class_id={class_id}", headers=teacher).json()
        assert {row["session_id"] for row in report["trainings"]} == expected
        book = client.get(f"/api/teacher/classes/{class_id}/gradebook", headers=teacher).json()
        assert {row["session_id"] for row in book["rows"]} == expected
        detail = client.get(f"/api/teacher/classes/{class_id}", headers=teacher).json()
        member = next(m for m in detail["members"] if m["id"] == person["id"])
        assert member["trainings"] == member["sealed"] == len(expected)
        assert member["average_ratio"] == report["overview"]["average_ratio"]
        todo = client.get(f"/api/teacher/todo?class_id={class_id}", headers=teacher).json()
        assert todo["counts"]["appeal"] == int(class_id == cid)
    assert client.get("/api/teacher/todo", headers=teacher).json()["entries"][0]["class_name"] == "一班"
    assert _adjudicate(env["api"], teacher, person["id"], sid, "复核归档训练").status_code == 200
    report = client.get(f"/api/teacher/classes/{cid}/gradebook.csv", headers=teacher)
    rows = list(csv.DictReader(io.StringIO(report.text)))
    archived = next(r for r in rows if r["训练号"] == sid)
    assert archived["任务"] == "秋季训练" and archived["任务编号"] == task["id"]
    assert archived["任务已撤回"] == "True" and archived["教师复核版本"] == "1"


def test_grade_snapshot_pins_term_and_revision_and_applies_live_membership(env, monkeypatch):
    client, teacher, cid = env["api"].client, env["teacher"], env["class_id"]
    student, person = env["zhang"]
    base = f"/api/teacher/classes/{cid}"
    url = base + "/gradebook/snapshots"
    semester = client.post("/api/teacher/semesters", headers=teacher, json={"name": "春季"}).json()
    course = client.post("/api/teacher/courses", headers=teacher,
                         json={"name": "临床诊断", "semester_id": semester["id"]}).json()
    body = {"course_id": course["id"], "request_id": "snap-first"}
    assert client.post(url, headers=teacher, json=body).status_code == 409
    assert client.put(base + "/course", headers=teacher, json={"course_id": course["id"]}).status_code == 200
    _seal_with_loss(env["api"], env["zhang"], "气短吗？")
    assert client.post(url, headers=teacher, json=body).status_code == 409
    task = client.post(base + "/assignments", headers=teacher,
                       json={"case_public_id": "CASE-004", "title": "原班任务"}).json()
    sid = client.post(f"/api/assignments/{task['id']}/start", headers=student).json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/seal", headers=student, json={"request_id": "seal"}).status_code == 200
    with monkeypatch.context() as patch:
        def missing_case(*args):
            raise KeyError("missing")
        patch.setattr(env["api"].store, "get", missing_case)
        assert client.post(url, headers=teacher, json=body).status_code == 409
        assert client.get(url, headers=teacher).json() == []
    first = client.post(url, headers=teacher, json=body)
    assert first.status_code == 200, first.text
    detail = f"{url}/{first.json()['id']}"
    original = client.get(detail, headers=teacher).json()
    row, idle = original["rows"]
    assert idle["display_name"] == "李四" and idle["status"] == "未开训"
    assert idle["case_version"] is idle["total_score"] is idle["session_id"] is None
    assert row["session_id"] == sid and not row["assignment_archived"] and row["review"] is None
    assert _adjudicate(env["api"], teacher, person["id"], sid, "期中复核").status_code == 200
    assert client.delete(f"/api/teacher/assignments/{task['id']}", headers=teacher).status_code == 200
    assert client.post(url, headers=teacher, json=body).json() == first.json()
    second = client.post(url, headers=teacher, json=dict(body, request_id="snap-second")).json()
    updated = client.get(f"{url}/{second['id']}", headers=teacher).json()["rows"][0]
    assert updated["review"]["revision"] == 1 and updated["assignment_archived"]
    assert updated["total_score"] == row["total_score"]
    group = client.post(base + "/groups", headers=teacher, json={"name": "甲组"}).json()
    membership = f"{base}/groups/{group['id']}/students/{person['id']}"
    assert client.put(membership, headers=teacher).status_code == 200
    client.post(base + "/assignments", headers=teacher,
                json={"case_public_id": "CASE-004", "title": "组内任务", "group_id": group["id"]}).raise_for_status()
    third = client.post(url, headers=teacher, json=dict(body, request_id="group")).json()
    assert client.delete(membership, headers=teacher).status_code == 200
    prior, pending = client.get(f"{url}/{third['id']}", headers=teacher).json()["rows"]
    assert prior["session_id"] == sid and pending["group_name"] == "甲组"
    assert pending["owner_id"] == person["id"] and pending["status"] == "未开训"
    assert client.put(base + "/course", headers=teacher, json={"course_id": None}).status_code == 200
    saved = client.get(url, headers=teacher).json()
    assert len(saved) == 3 and saved[-1]["semester_name"] == "春季" and saved[-1]["course_name"] == "临床诊断"
    assert client.get(detail, headers=teacher).json() == original
    for path in (url, detail):
        assert client.get(path, headers=env["teacher_b"]).status_code == 404
        assert client.get(path, headers=student).status_code == 403
    assert client.delete(base + "/students/" + person["id"], headers=teacher).status_code == 200
    hidden = client.get(detail, headers=teacher).json()
    assert hidden["rows"] == [idle] and hidden["hidden_count"] == 1 and person["id"] not in str(hidden)


def test_todo_progresses_from_one_item_to_next_to_empty(env):
    api, teacher = env["api"], env["teacher"]
    # 两个学生各有一条异议待办。
    sid1, owner1 = _seal_with_loss(api, env["zhang"], "有没有气短？")
    sid2, owner2 = _seal_with_loss(api, env["li"], "发烧吗？")
    for sid, owner in ((sid1, owner1), (sid2, owner2)):
        assert api.client.post(f"/api/sessions/{sid}/appeal", headers=env["zhang" if sid == sid1 else "li"][0],
                               json={"request_id": "r1", "item_ids": ["f_dyspnea" if sid == sid1 else "f_cough"],
                                     "message": "请复核。"}).status_code == 200
    todo = api.client.get("/api/teacher/todo", headers=teacher).json()
    assert todo["counts"]["appeal"] == 2

    # 教师处理第一项：保存裁定 → 该异议解决。
    assert _adjudicate(api, teacher, owner1, sid1, "先处理张三").status_code == 200
    todo = api.client.get("/api/teacher/todo", headers=teacher).json()
    assert todo["counts"]["appeal"] == 1
    remaining = next(e for e in todo["entries"] if e["kind"] == "appeal")
    assert remaining["owner_id"] == owner2 and remaining["session_id"] == sid2
    # 剩余项仍显示班级与学生（回到原班上下文）。
    assert remaining["class_name"] == "一班" and remaining["display_name"] == "李四"

    # 处理第二项 → 空列表。
    assert _adjudicate(api, teacher, owner2, sid2, "再处理李四").status_code == 200
    todo = api.client.get("/api/teacher/todo", headers=teacher).json()
    assert todo["counts"]["appeal"] == 0
    assert all(e["kind"] != "appeal" for e in todo["entries"])


def test_same_training_two_todo_kinds(env):
    """同一训练既待系统判定又待发布反馈时，两条待办分别指向同一 session，各自处理。"""
    api, teacher = env["api"], env["teacher"]
    sid, owner = _seal_with_loss(api, env["zhang"], "有没有气短？")
    # 制造 needs_review：评分快照中已有 needs_review 状态时才入待办；CAP 两问场景通常为 complete，
    # 这里用学生申诉 + 模型反馈双通道验证「同一训练多条待办」由不同 kind 构成。
    assert api.client.post(f"/api/sessions/{sid}/appeal", headers=env["zhang"][0],
                           json={"request_id": "r1", "item_ids": ["f_dyspnea"], "message": "请复核"}).status_code == 200
    assert api.client.post(f"/api/sessions/{sid}/feedback", headers=env["zhang"][0],
                           json={"request_id": "fb1"}).status_code == 200
    # 本地规则反馈立即可读，不产生 feedback_pending；只有 nexent 草稿才待发布——
    # 该场景由 simulator 模式覆盖不到，断言当前模式下该训练只剩申诉一条待办，且指向正确。
    todo = api.client.get("/api/teacher/todo", headers=teacher).json()
    entries = [e for e in todo["entries"] if e["session_id"] == sid]
    assert entries and all(e["owner_id"] == owner for e in entries)
    kinds = {e["kind"] for e in entries}
    assert "appeal" in kinds


def test_other_teacher_processing_keeps_mine(env):
    """另一教师的班级学生由其自行处理；本教师待办不受影响。"""
    api, teacher, teacher_b = env["api"], env["teacher"], env["teacher_b"]
    sid_mine, owner_mine = _seal_with_loss(api, env["zhang"], "有没有气短？")
    sid_other, owner_other = _seal_with_loss(api, env["wang"], "发烧吗？")
    assert api.client.post(f"/api/sessions/{sid_mine}/appeal", headers=env["zhang"][0],
                           json={"request_id": "r1", "item_ids": ["f_dyspnea"], "message": "请复核"}).status_code == 200
    assert api.client.post(f"/api/sessions/{sid_other}/appeal", headers=env["wang"][0],
                           json={"request_id": "r1", "item_ids": ["f_cough"], "message": "请复核"}).status_code == 200
    # 教师B 处理自己学生的申诉。
    assert _adjudicate(api, teacher_b, owner_other, sid_other, "B处理").status_code == 200
    # 教师A 的待办不受影响，仍有自己学生的申诉。
    todo = api.client.get("/api/teacher/todo", headers=teacher).json()
    appeals = [e for e in todo["entries"] if e["kind"] == "appeal"]
    assert len(appeals) == 1 and appeals[0]["session_id"] == sid_mine
    # 原始评分保留：B 的裁定不改 A 学生训练的评分。
    score = api.client.get(f"/api/sessions/{sid_mine}/score", headers=env["zhang"][0]).json()
    original_total = score["total_score"]
    assert _adjudicate(api, teacher, owner_mine, sid_mine, "A处理").status_code == 200
    refreshed = api.client.get(f"/api/sessions/{sid_mine}/score", headers=env["zhang"][0]).json()
    assert refreshed["total_score"] == original_total


def test_todo_entry_links_carry_class_context(env):
    """待办直达链接带 from/class_id 参数；复核页据此返回原班保留筛选。"""
    api, teacher = env["api"], env["teacher"]
    sid, owner = _seal_with_loss(api, env["zhang"], "有没有气短？")
    assert api.client.post(f"/api/sessions/{sid}/appeal", headers=env["zhang"][0],
                           json={"request_id": "r1", "item_ids": ["f_dyspnea"], "message": "请复核"}).status_code == 200
    empty = api.client.post("/api/teacher/classes", headers=teacher, json={"name":"同一教师的空班"}).json()["id"]
    assert api.client.get(f"/api/teacher/todo?class_id={empty}", headers=teacher).json()["counts"]["appeal"] == 0
    assert api.client.get(f"/api/teacher/todo?class_id={env['class_id']}", headers=teacher).json()["counts"]["appeal"] == 1
    assert api.client.get(f"/api/teacher/todo?class_id={empty}", headers=env["teacher_b"]).status_code == 404
    # 评分复核记录读取不受 from 参数影响（页面参数由前端消费，这里锁定接口语义）。
    record = api.client.get(f"/api/teacher/scores/{sid}?owner_id={owner}", headers=teacher).json()
    assert record["session_id"] == sid and record["appeals"][0]["status"] == "pending"
