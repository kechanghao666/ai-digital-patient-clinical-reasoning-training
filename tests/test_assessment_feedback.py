"""考核条件还原与逐层反馈一致性的端到端回归。

第一部分（考核条件）：同一公开病例、同一教师任务下，甲按 A 版首次开训后教师发布 B 版并
切换默认模型配置；甲续训仍是原会话与 A 条件，乙首次开训取得 B 条件。另覆盖量表指纹对
评分规则字段的敏感性、正式考核中的条件披露边界、开训写入中断后的恢复与并发重复请求、
跨班教师/其他学生的读取隔离，以及旧训练缺字段时不回填、不重评。

第二部分（反馈一致性）：APPY-001 v2 的 f_onset 沿第 2 轮问句、患者实际答复、保存事件、
原子命中、规则评分、反馈草稿、教师复核到学生读回逐层核对；四个问诊情形分别断言学生
实际看到的文字。另用受控的 Nexent 草稿验证教师能在发布前发现“再问起病时间”与已保存
答复矛盾、定位事件并修订，同时保留原始草稿。
"""
from __future__ import annotations

import copy
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from app import main
from app.accounts import AccountStore
from app.assessment_conditions import AssessmentConditionsStore, rubric_fingerprint
from app.case_store import CaseStore
from app.department_config import save_department_config
from app.integration.knowledge import KnowledgeStore
from app.integration.runtime import IntegrationRuntime
from app.integration.tools import FEEDBACK_STAGES
from app.models import CaseDefinition, SessionState
from reviewer_helpers import activate_synthetic_qualification
from teacher_scope_helpers import bind_demo_class
from test_cases_config import ROOT, Api
from test_integration import Env, ok_response, select, settings_for, token_of

PW = "Teacher-Pass-2026"
SPW = "Student-Pass-2026"
PUBLIC_ID = "CASE-T200"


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
    # 合成审核资质（隔离夹具，非真实医学审核）：教师发布合成 B 版时使用。
    activate_synthetic_qualification(accounts, "teacher-a", "04", "04.01")
    from app.roster import roster_for
    roster = roster_for(accounts)
    with accounts.connect() as db:
        ta = db.execute("SELECT id FROM accounts WHERE username='teacher-a'").fetchone()["id"]
    klass = roster.create_class(ta, "一班")
    added = roster.add_students(klass["id"], ta, [
        {"username": "stu-jia", "display_name": "甲"},
        {"username": "stu-yi", "display_name": "乙"}])
    temps = {r["username"]: r["temporary_password"] for r in added if r["status"] == "created"}

    def login(username, password):
        response = api.client.post("/api/auth/login", json={"username": username, "password": password})
        assert response.status_code == 200, response.text
        return {"Authorization": "Bearer " + response.json()["token"]}, response.json()["user"]

    teacher, _ = login("teacher-a", PW)
    teacher_b, _ = login("teacher-b", PW)
    jia, jia_user = login("stu-jia", temps["stu-jia"])
    changed = api.client.post("/api/auth/password", headers=jia,
                              json={"current_password": temps["stu-jia"], "new_password": SPW})
    assert changed.status_code == 200, changed.text
    jia, jia_user = login("stu-jia", SPW)
    yi, yi_user = login("stu-yi", temps["stu-yi"])
    changed = api.client.post("/api/auth/password", headers=yi,
                              json={"current_password": temps["stu-yi"], "new_password": SPW})
    assert changed.status_code == 200, changed.text
    yi, yi_user = login("stu-yi", SPW)
    return {"api": api, "teacher": teacher, "teacher_b": teacher_b,
            "jia": (jia, jia_user), "yi": (yi, yi_user), "class_id": klass["id"],
            "teacher_id": ta}


def _appy_raw() -> dict:
    return json.loads((ROOT / "cases" / "appendicitis_case_v2.json").read_text(encoding="utf-8"))


def _teacher_case_payload(case_id: str = "TEACH-APPY-AB", public_id: str = PUBLIC_ID,
                          title: str = "腹痛考核合成病例") -> dict:
    raw = _appy_raw()
    raw.update({
        "case_id": case_id, "public_id": public_id, "version": 1, "title": title,
        "department_code": "04", "subspecialty_code": "04.01",
        "review_status": "draft", "reviewer": None, "review_date": None,
        "reviewer_account_id": None, "reviewer_qualification_id": None,
        "source_case_id": None, "source_version": None,
    })
    return raw


def _save_and_publish(api, teacher, payload: dict) -> dict:
    case_id = payload["case_id"]
    saved = api.client.put(f"/api/teacher/cases/{case_id}", headers=teacher, json=payload)
    assert saved.status_code == 200, saved.text
    version = saved.json()["version"]
    for action in ("validate", "submit-review"):
        response = api.client.post(f"/api/teacher/cases/{case_id}/versions/{version}/{action}",
                                   headers=teacher)
        assert response.status_code == 200, response.text
    published = api.client.post(f"/api/teacher/cases/{case_id}/versions/{version}/publish",
                                headers=teacher,
                                json={"review_date": "2026-12-08", "confirm_medical_review": True})
    assert published.status_code == 200, published.text
    return saved.json()


def _assign_exam(api, teacher, class_id: str, public_id: str, title: str) -> dict:
    response = api.client.post(f"/api/teacher/classes/{class_id}/assignments", headers=teacher,
                               json={"case_public_id": public_id, "title": title,
                                     "assessment_mode": "exam"})
    assert response.status_code == 200, response.text
    assert response.json()["assessment_mode"] == "exam"
    return response.json()


# ------------------------------------------------------------------ 量表指纹

def _rubric_mutation(update) -> CaseDefinition:
    raw = _appy_raw()
    for item in raw["rubric"]:
        update(item)
    return CaseDefinition.model_validate(raw)


def test_rubric_fingerprint_changes_when_ordering_rule_changes_and_is_stable():
    """APPY-001 v2 合成副本只改 ex_us.ordering_constraint，指纹必须变化；重复读取稳定。"""
    store = CaseStore(ROOT / "cases")
    base = store.get("APPY-001", 2)
    first = rubric_fingerprint(base)
    # 同一规则重复读取（同对象、重新加载）得到同一指纹。
    assert rubric_fingerprint(base) == first
    assert rubric_fingerprint(CaseStore(ROOT / "cases").get("APPY-001", 2)) == first

    changed = _rubric_mutation(
        lambda item: item.update(ordering_constraint="first_exam_before_wait")
        if item["item_id"] == "ex_us" else None)
    assert rubric_fingerprint(changed) != first


@pytest.mark.parametrize("change", [
    # 会改变评分的规则字段逐项检查；任一变化都必须得到不同指纹。
    lambda item: item.update(weight=item["weight"] + 0.5) if item["item_id"] == "ex_cbc" else None,
    lambda item: item.update(critical=not item.get("critical", False))
    if item["item_id"] == "ex_cbc" else None,
    lambda item: item.update(required_prior_exam_ids=["ex_us"])
    if item["item_id"] == "fluids_antibiotics" else None,
    lambda item: item.update(required_atom_ids=["f_onset#a1"])
    if item["item_id"] == "f_onset" else None,
    lambda item: item["diagnosis"].update(names=["急性阑尾炎", "阑尾炎", "化脓性阑尾炎"])
    if item["item_id"] == "acute_appendicitis" else None,
    lambda item: item["diagnosis"].update(extra_positive=["{name}，建议急诊手术"])
    if item["item_id"] == "acute_appendicitis" else None,
    lambda item: item["differential"].update(min_opposing=2)
    if item["item_id"] == "gastroenteritis" else None,
    lambda item: item["differential"].update(supporting_keys=["f_gi", "f_fever"])
    if item["item_id"] == "gastroenteritis" else None,
    lambda item: item.update(description=item["description"] + "（合成说明）")
    if item["item_id"] == "f_fever" else None,
])
def test_rubric_fingerprint_covers_every_scoring_rule_field(change):
    base = CaseStore(ROOT / "cases").get("APPY-001", 2)
    assert rubric_fingerprint(_rubric_mutation(change)) != rubric_fingerprint(base)


def test_conditions_store_upgrades_draft_era_table_without_mixing_columns(tmp_path):
    """升级草稿期的四列表：旧行保留，按列名写入新行，assignment 查找可用。"""
    path = tmp_path / "legacy-integration.db"
    connection = sqlite3.connect(path)
    connection.execute("""CREATE TABLE assessment_conditions (
        session_id TEXT PRIMARY KEY, owner_id TEXT NOT NULL,
        conditions_json TEXT NOT NULL, created_at REAL NOT NULL)""")
    connection.execute("INSERT INTO assessment_conditions VALUES (?,?,?,?)",
                       ("old-session", "u1",
                        json.dumps({"recorded_at": 1.0, "hint_policy": "denied"}), 1.0))
    connection.commit()
    connection.close()
    store = AssessmentConditionsStore(path)
    assert store.get("old-session")["hint_policy"] == "denied"
    store.save("new-session", "u1",
               {"recorded_at": 2.0, "assignment_id": "task-1", "hint_policy": "denied"})
    assert store.get("new-session")["assignment_id"] == "task-1"
    assert store.find_session("task-1", "u1")[0] == "new-session"
    assert store.get("old-session")["hint_policy"] == "denied"


def test_rubric_fingerprint_ignores_free_text_improvement():
    """improvement 是反馈措辞，不参与规则评分，改它不应改变量表指纹。"""
    base = CaseStore(ROOT / "cases").get("APPY-001", 2)
    changed = _rubric_mutation(
        lambda item: item.update(improvement="仅改写反馈措辞")
        if item["item_id"] == "f_fever" else None)
    assert rubric_fingerprint(changed) == rubric_fingerprint(base)


# ------------------------------------------------------------------ A/B 与冻结

def test_same_case_ab_freezes_per_student_and_per_version(env, monkeypatch):
    """同一公开病例号、同一任务：甲续训保持 A 版与原模型，乙首训取得 B 版与新模型。"""
    api, teacher = env["api"], env["teacher"]
    jia_hdr, jia_user = env["jia"]
    yi_hdr, yi_user = env["yi"]

    payload_a = _teacher_case_payload()
    _save_and_publish(api, teacher, payload_a)
    task = _assign_exam(api, teacher, env["class_id"], PUBLIC_ID, "同一任务 A/B 考核")

    first = api.client.post(f"/api/assignments/{task['id']}/start", headers=jia_hdr)
    assert first.status_code == 200, first.text
    started = first.json()
    assert started["resumed"] is False
    sid_jia = started["session_id"]
    assert main.RUNTIME.assessment_conditions.get(sid_jia)["assessment_mode"] == "exam"
    detail_a = api.client.get(f"/api/sessions/{sid_jia}", headers=jia_hdr).json()
    conditions_a = detail_a["assessment"]
    assert conditions_a["recorded"] is True
    assert conditions_a["assignment"]["id"] == task["id"]
    assert conditions_a["case"]["public_id"] == PUBLIC_ID
    assert conditions_a["case"]["version"] == 1
    assert conditions_a["hint_policy"] == "denied"
    fingerprint_a = conditions_a["rubric_fingerprint"]
    model_a = conditions_a["model"]
    assert model_a["patient_agent_name"] == "digital_patient"
    asked = api.client.post(f"/api/sessions/{sid_jia}/ask", headers=jia_hdr,
                            json={"request_id": "q1", "question": "有没有恶心呕吐？"})
    assert asked.status_code == 200, asked.text

    # 教师发布同一病例的 B 版：只改 ex_us 的开立顺序约束。
    payload_b = copy.deepcopy(payload_a)
    for item in payload_b["rubric"]:
        if item["item_id"] == "ex_us":
            item["ordering_constraint"] = "first_exam_before_wait"
    payload_b["title"] = "腹痛考核合成病例 B 版"
    _save_and_publish(api, teacher, payload_b)

    # 同时真实改变默认模型配置（角色名与病历协议），不是只改一个变量文案。
    new_settings = replace(main.RUNTIME.settings,
                           patient_agent_name="patient-agent-b",
                           feedback_agent_name="feedback-agent-b",
                           patient_protocol="single")
    monkeypatch.setattr(main.RUNTIME, "settings", new_settings)
    assert main.RUNTIME.settings.patient_agent_name == "patient-agent-b"
    assert main.RUNTIME.settings.feedback_agent_name == "feedback-agent-b"

    resumed = api.client.post(f"/api/assignments/{task['id']}/start", headers=jia_hdr)
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["resumed"] is True
    assert resumed.json()["session_id"] == sid_jia
    detail_a_after = api.client.get(f"/api/sessions/{sid_jia}", headers=jia_hdr).json()
    assert detail_a_after["assessment"]["rubric_fingerprint"] == fingerprint_a
    assert detail_a_after["assessment"]["case"]["version"] == 1
    assert detail_a_after["assessment"]["model"] == model_a
    assert detail_a_after["assessment"]["model"]["patient_agent_name"] != "patient-agent-b"

    started_yi = api.client.post(f"/api/assignments/{task['id']}/start", headers=yi_hdr)
    assert started_yi.status_code == 200, started_yi.text
    assert started_yi.json()["resumed"] is False
    sid_yi = started_yi.json()["session_id"]
    assert sid_yi != sid_jia
    detail_b = api.client.get(f"/api/sessions/{sid_yi}", headers=yi_hdr).json()
    conditions_b = detail_b["assessment"]
    assert conditions_b["case"]["public_id"] == PUBLIC_ID
    assert conditions_b["case"]["version"] == 2
    assert conditions_b["assignment"]["id"] == task["id"]
    assert conditions_b["rubric_fingerprint"] != fingerprint_a
    assert conditions_b["model"] != model_a
    assert conditions_b["model"]["patient_agent_name"] == "patient-agent-b"
    assert conditions_b["model"]["patient_protocol"] == "single"

    # 甲封存后：原分、A 条件、封存事件都可查；裁定不改变原分。
    sealed = api.client.post(f"/api/sessions/{sid_jia}/seal", headers=jia_hdr,
                             json={"request_id": "s1"})
    assert sealed.status_code == 200, sealed.text
    record = api.client.get(f"/api/teacher/scores/{sid_jia}?owner_id={jia_user['id']}",
                            headers=teacher).json()
    assert record["assessment_conditions"]["case"]["version"] == 1
    assert record["assessment_conditions"]["rubric_fingerprint"] == fingerprint_a
    assert record["assessment_conditions"]["hint_policy"] == "denied"
    assert record["assessment_conditions"]["model"] == model_a
    assert record["events"], "封存事件仍在"
    original_total = record["original_score"]["total_score"]
    items = [{"item_id": item["item_id"], "score": item["score"],
              "reason": item["reason"] if item["score"] < item["max_score"] else "达到量表要求",
              "evidence_event_ids": item["evidence_event_ids"]}
             for item in record["original_score"]["items"]]
    saved = api.client.post(f"/api/teacher/scores/{sid_jia}", headers=teacher, json={
        "owner_id": jia_user["id"], "request_id": "rev1", "expected_revision": 0,
        "reason": "考核裁定", "confirmed": True, "items": items})
    assert saved.status_code == 200, saved.text
    assert api.client.get(f"/api/sessions/{sid_jia}/score", headers=jia_hdr).json()["total_score"] == original_total
    assert api.client.get(f"/api/sessions/{sid_jia}/score-review", headers=jia_hdr).json()["revision"] == 1

    # 乙的 B 版训练也独立封存并裁定；两版的原分、指纹、封存事件分别可查。
    assert api.client.post(f"/api/sessions/{sid_yi}/ask", headers=yi_hdr,
                           json={"request_id": "q1", "question": "有没有恶心呕吐？"}).status_code == 200
    assert api.client.post(f"/api/sessions/{sid_yi}/seal", headers=yi_hdr,
                           json={"request_id": "s1"}).status_code == 200
    record_b = api.client.get(f"/api/teacher/scores/{sid_yi}?owner_id={yi_user['id']}",
                              headers=teacher).json()
    assert record_b["assessment_conditions"]["case"]["version"] == 2
    assert record_b["assessment_conditions"]["rubric_fingerprint"] == conditions_b["rubric_fingerprint"]
    assert record_b["events"]
    original_b = record_b["original_score"]["total_score"]
    items_b = [{"item_id": item["item_id"], "score": item["score"],
                "reason": "B 版考核裁定", "evidence_event_ids": item["evidence_event_ids"]}
               for item in record_b["original_score"]["items"]]
    saved_b = api.client.post(f"/api/teacher/scores/{sid_yi}", headers=teacher, json={
        "owner_id": yi_user["id"], "request_id": "rev-b", "expected_revision": 0,
        "reason": "B 版独立裁定", "confirmed": True, "items": items_b})
    assert saved_b.status_code == 200, saved_b.text
    assert api.client.get(f"/api/sessions/{sid_yi}/score-review", headers=yi_hdr).json()["revision"] == 1
    assert api.client.get(f"/api/sessions/{sid_yi}/score", headers=yi_hdr).json()["total_score"] == original_b
    record_a_again = api.client.get(f"/api/teacher/scores/{sid_jia}?owner_id={jia_user['id']}",
                                    headers=teacher).json()
    assert record_a_again["assessment_conditions"]["case"]["version"] == 1
    assert record_a_again["assessment_conditions"]["rubric_fingerprint"] == fingerprint_a
    assert record_a_again["current_revision"] == 1

    # 跨班教师（另一个班的任课教师）与其他学生均读不到该训练。
    assert api.client.post("/api/teacher/classes", headers=env["teacher_b"],
                           json={"name": "二班"}).status_code == 200
    assert api.client.get(f"/api/teacher/scores/{sid_jia}?owner_id={jia_user['id']}",
                          headers=env["teacher_b"]).status_code == 404
    assert api.client.get(f"/api/teacher/feedback/{sid_jia}?owner_id={jia_user['id']}",
                          headers=env["teacher_b"]).status_code == 404
    assert api.client.get(f"/api/sessions/{sid_jia}", headers=yi_hdr).status_code == 404
    assert api.client.get(f"/api/sessions/{sid_jia}/score", headers=yi_hdr).status_code == 404
    assert api.client.get(f"/api/sessions/{sid_jia}/feedback", headers=yi_hdr).status_code == 404
    # 乙自己的 B 版训练不受影响。
    assert api.client.get(f"/api/sessions/{sid_yi}", headers=yi_hdr).status_code == 200


def test_cross_class_teacher_and_student_cannot_read_exam_training(env):
    """跨班教师与另一班学生读不到该考核训练、评分与反馈；也不能从自己的任务列表开训。"""
    api, teacher = env["api"], env["teacher"]
    jia_hdr, jia_user = env["jia"]
    task = _assign_exam(api, teacher, env["class_id"], "CASE-002", "隔离验证考核")
    sid = api.client.post(f"/api/assignments/{task['id']}/start", headers=jia_hdr).json()["session_id"]
    assert api.client.post(f"/api/sessions/{sid}/ask", headers=jia_hdr,
                           json={"request_id": "q1", "question": "有没有恶心呕吐？"}).status_code == 200
    assert api.client.post(f"/api/sessions/{sid}/seal", headers=jia_hdr,
                           json={"request_id": "s1"}).status_code == 200

    other_class = api.client.post("/api/teacher/classes", headers=env["teacher_b"],
                                  json={"name": "二班"}).json()
    added = api.client.post(f"/api/teacher/classes/{other_class['id']}/students",
                            headers=env["teacher_b"],
                            json={"students": [{"username": "stu-bing", "display_name": "丙"}]}).json()
    temporary = added["results"][0]["temporary_password"]
    login = api.client.post("/api/auth/login", json={"username": "stu-bing", "password": temporary})
    assert login.status_code == 200, login.text
    bing = {"Authorization": "Bearer " + login.json()["token"]}
    changed = api.client.post("/api/auth/password", headers=bing,
                              json={"current_password": temporary, "new_password": SPW})
    assert changed.status_code == 200, changed.text
    login = api.client.post("/api/auth/login", json={"username": "stu-bing", "password": SPW})
    bing = {"Authorization": "Bearer " + login.json()["token"]}

    assert api.client.get(f"/api/teacher/scores/{sid}?owner_id={jia_user['id']}",
                          headers=env["teacher_b"]).status_code == 404
    assert api.client.get(f"/api/teacher/feedback/{sid}?owner_id={jia_user['id']}",
                          headers=env["teacher_b"]).status_code == 404
    assert api.client.get(f"/api/sessions/{sid}", headers=bing).status_code == 404
    assert api.client.get(f"/api/sessions/{sid}/score", headers=bing).status_code == 404
    assert api.client.get(f"/api/sessions/{sid}/feedback", headers=bing).status_code == 404
    assert api.client.post(f"/api/assignments/{task['id']}/start", headers=bing).status_code == 404
    assert all(item["id"] != task["id"] for item in api.client.get("/api/assignments", headers=bing).json())


# ------------------------------------------------------------------ 考核中披露边界

def test_exam_hides_rubric_digest_until_sealed_and_teacher_keeps_full_view(env):
    """正式考核进行中不返回逐项量表/权重/提示；练习与封存复盘按各自权限展示。"""
    api, teacher = env["api"], env["teacher"]
    jia_hdr, jia_user = env["jia"]

    exam_task = _assign_exam(api, teacher, env["class_id"], "CASE-002", "阑尾炎正式考核")
    exam_sid = api.client.post(f"/api/assignments/{exam_task['id']}/start", headers=jia_hdr).json()["session_id"]
    detail = api.client.get(f"/api/sessions/{exam_sid}", headers=jia_hdr).json()
    assessment = detail["assessment"]
    assert assessment["recorded"] is True
    assert assessment["hint_policy"] == "denied"
    assert assessment["rubric_digest"] == []
    assert assessment["rubric_digest_withheld"] is True
    assert assessment["rubric_digest_notice"]
    serialized = json.dumps(assessment, ensure_ascii=False)
    assert "询问起病时间和诱因" not in serialized
    assert "weight" not in serialized and '"max_score"' not in serialized
    coverage = detail["history_coverage"]
    assert coverage["hint_denied"] is True
    assert coverage["domains"] == [] and coverage["hpi_elements"] == []
    assert "正式考核口径" in coverage["notice"]

    # 对照：练习任务保留量表摘要与结构提示。
    practice_task = api.client.post(f"/api/teacher/classes/{env['class_id']}/assignments",
                                    headers=teacher,
                                    json={"case_public_id": "CASE-001"}).json()
    practice_sid = api.client.post(f"/api/assignments/{practice_task['id']}/start",
                                   headers=jia_hdr).json()["session_id"]
    practice_detail = api.client.get(f"/api/sessions/{practice_sid}", headers=jia_hdr).json()
    assert practice_detail["assessment"]["rubric_digest"]
    assert practice_detail["assessment"]["rubric_digest_withheld"] is False
    assert any(domain["hint"] for domain in practice_detail["history_coverage"]["domains"])
    assert "hint_denied" not in practice_detail["history_coverage"]

    # 封存后学生复盘可看逐项摘要；教师复核始终可看完整量表。
    assert api.client.post(f"/api/sessions/{exam_sid}/seal", headers=jia_hdr,
                           json={"request_id": "s1"}).status_code == 200
    sealed_detail = api.client.get(f"/api/sessions/{exam_sid}", headers=jia_hdr).json()
    assert sealed_detail["history_coverage"]["domains"]
    assert sealed_detail["assessment"]["rubric_digest"]
    assert sealed_detail["assessment"]["rubric_digest_withheld"] is False
    assert api.client.get(f"/api/sessions/{exam_sid}/score", headers=jia_hdr).status_code == 200
    teacher_record = api.client.get(f"/api/teacher/scores/{exam_sid}?owner_id={jia_user['id']}",
                                    headers=teacher).json()
    assert teacher_record["assessment_conditions"]["rubric_digest"]
    assert teacher_record["rubric"]


# ------------------------------------------------------------------ 写入中断与并发

def test_start_recovers_same_training_when_conditions_commit_but_link_is_interrupted(env, monkeypatch):
    """条件已提交、任务关联未完成：重试重新关联同一训练，而不是另开一个无条件的考核。"""
    api, teacher = env["api"], env["teacher"]
    jia_hdr, jia_user = env["jia"]
    task = _assign_exam(api, teacher, env["class_id"], "CASE-002", "中断恢复考核")
    store = main.RUNTIME.assessment_conditions
    original_save = store.save
    state = {"fail": True}

    def save_then_interrupt(*args, **kwargs):
        original_save(*args, **kwargs)
        if state["fail"]:
            raise sqlite3.OperationalError("simulated interruption after conditions commit")

    monkeypatch.setattr(store, "save", save_then_interrupt)
    with pytest.raises(sqlite3.OperationalError):
        api.client.post(f"/api/assignments/{task['id']}/start", headers=jia_hdr)
    frozen_session, _ = store.find_session(task["id"], jia_user["id"])
    assert api.client.get("/api/sessions", headers=jia_hdr).json() == []
    assert frozen_session is not None
    assert store.get(frozen_session)["hint_policy"] == "denied"

    state["fail"] = False
    retried = api.client.post(f"/api/assignments/{task['id']}/start", headers=jia_hdr)
    assert retried.status_code == 200, retried.text
    assert retried.json()["resumed"] is True
    assert retried.json()["session_id"] == frozen_session
    tasks = api.client.get("/api/assignments", headers=jia_hdr).json()
    assert next(item for item in tasks if item["id"] == task["id"])["attempts"] == 1
    detail = api.client.get(f"/api/sessions/{frozen_session}", headers=jia_hdr).json()
    assert detail["assessment"]["recorded"] is True
    assert detail["assessment"]["hint_policy"] == "denied"
    assert detail["history_coverage"]["hint_denied"] is True


def test_start_failure_before_conditions_never_opens_exam_with_hints(env, monkeypatch):
    """条件写入失败：请求失败且不暴露训练；重试得到一个新的、已冻结且禁提示的训练。"""
    api, teacher = env["api"], env["teacher"]
    jia_hdr, jia_user = env["jia"]
    task = _assign_exam(api, teacher, env["class_id"], "CASE-002", "写入失败考核")
    store = main.RUNTIME.assessment_conditions
    state = {"fail": True}

    def fail_before_commit(*args, **kwargs):
        if state["fail"]:
            raise sqlite3.OperationalError("simulated interruption before conditions commit")
        return original_save(*args, **kwargs)

    original_save = store.save
    monkeypatch.setattr(store, "save", fail_before_commit)
    with pytest.raises(sqlite3.OperationalError):
        api.client.post(f"/api/assignments/{task['id']}/start", headers=jia_hdr)
    assert store.find_session(task["id"], jia_user["id"]) is None
    assert api.client.get("/api/sessions", headers=jia_hdr).json() == []

    state["fail"] = False
    retried = api.client.post(f"/api/assignments/{task['id']}/start", headers=jia_hdr)
    assert retried.status_code == 200, retried.text
    assert [row["session_id"] for row in api.client.get("/api/sessions", headers=jia_hdr).json()] == [retried.json()["session_id"]]
    assert retried.json()["resumed"] is False
    detail = api.client.get(f"/api/sessions/{retried.json()['session_id']}", headers=jia_hdr).json()
    assert detail["assessment"]["recorded"] is True
    assert detail["assessment"]["hint_policy"] == "denied"
    assert detail["assessment"]["rubric_digest"] == []
    tasks = api.client.get("/api/assignments", headers=jia_hdr).json()
    assert next(item for item in tasks if item["id"] == task["id"])["attempts"] == 1


def test_simultaneous_start_requests_settle_on_one_training(env):
    """两个同时到达的开训请求只能得到一个会话：一个首开、一个续训。"""
    api, teacher = env["api"], env["teacher"]
    jia_hdr, _ = env["jia"]
    task = _assign_exam(api, teacher, env["class_id"], "CASE-002", "并发开训考核")

    def start(_):
        return api.client.post(f"/api/assignments/{task['id']}/start", headers=jia_hdr)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(start, range(2)))
    assert all(response.status_code == 200 for response in responses), [r.text for r in responses]
    bodies = [response.json() for response in responses]
    assert len({body["session_id"] for body in bodies}) == 1
    assert sorted(body["resumed"] for body in bodies) == [False, True]
    tasks = api.client.get("/api/assignments", headers=jia_hdr).json()
    assert next(item for item in tasks if item["id"] == task["id"])["attempts"] == 1


def test_legacy_training_without_conditions_shows_unrecorded(env):
    """旧训练缺考核条件字段：显示「当时未记录」，不用今天默认配置反推，不触发重评。"""
    api, teacher = env["api"], env["teacher"]
    jia_hdr, jia_user = env["jia"]
    sid = api.client.post("/api/sessions?case_id=CASE-002", headers=jia_hdr).json()["session_id"]
    api.client.post(f"/api/sessions/{sid}/ask", headers=jia_hdr,
                    json={"request_id": "q1", "question": "有没有恶心呕吐？"})
    sealed = api.client.post(f"/api/sessions/{sid}/seal", headers=jia_hdr, json={"request_id": "s1"})
    assert sealed.status_code == 200
    record = api.client.get(f"/api/teacher/scores/{sid}?owner_id={jia_user['id']}",
                            headers=teacher).json()
    conditions = record["assessment_conditions"]
    assert conditions["recorded"] is False
    assert conditions["model"]["mode"] == "当时未记录"
    assert conditions["hint_policy_label"] == "当时未记录"
    assert conditions["rubric_fingerprint"] == "当时未记录"
    detail = api.client.get(f"/api/sessions/{sid}", headers=jia_hdr).json()
    assert "hint_denied" not in detail["history_coverage"]
    score = api.client.get(f"/api/sessions/{sid}/score", headers=jia_hdr).json()
    assert score["total_score"] == record["original_score"]["total_score"]


def test_resuming_a_legacy_exam_training_does_not_backfill_conditions(env):
    """旧训练关联到考核任务后仍显示「当时未记录」，但提示按任务禁止，不用今天配置补写。"""
    api, teacher = env["api"], env["teacher"]
    jia_hdr, jia_user = env["jia"]
    task = _assign_exam(api, teacher, env["class_id"], "CASE-002", "旧训练考核")
    legacy = SessionState(owner_id=jia_user["id"], case_id="APPY-001", case_version=2)
    api.repository.create(legacy)
    with main.ACCOUNTS.connect() as db:
        db.execute("INSERT INTO assignment_sessions VALUES (?,?,?,?)",
                   (task["id"], jia_user["id"], legacy.session_id, 0.0))
    resumed = api.client.post(f"/api/assignments/{task['id']}/start", headers=jia_hdr)
    assert resumed.status_code == 200
    assert resumed.json() == {"session_id": legacy.session_id, "resumed": True}
    detail = api.client.get(f"/api/sessions/{legacy.session_id}", headers=jia_hdr).json()
    assert detail["assessment"]["recorded"] is False
    assert detail["assessment"]["case"]["public_id"] is None
    assert detail["assessment"]["rubric_fingerprint"] == "当时未记录"
    # 快照缺失不能按练习模式开放提示。
    assert detail["history_coverage"]["hint_denied"] is True
    assert all(domain["hint"] == "" for domain in detail["history_coverage"]["domains"])
    assert main.RUNTIME.assessment_conditions.get(legacy.session_id) is None
    # 封存后教师复核仍显示「当时未记录」，原分照常。
    assert api.client.post(f"/api/sessions/{legacy.session_id}/seal", headers=jia_hdr,
                           json={"request_id": "s1"}).status_code == 200
    record = api.client.get(f"/api/teacher/scores/{legacy.session_id}?owner_id={jia_user['id']}",
                            headers=teacher).json()
    assert record["assessment_conditions"]["recorded"] is False
    assert record["assessment_conditions"]["model"]["mode"] == "当时未记录"
    assert record["effective_config"]["selected"]["recorded"] is False
    assert record["effective_config"]["selected"]["mode"] == "当时未记录"
    assert record["original_score"]["total_score"] is not None
    # 读取与复核都不触发重评：学生读回的原分与教师记录一致。
    score = api.client.get(f"/api/sessions/{legacy.session_id}/score", headers=jia_hdr).json()
    assert score["total_score"] == record["original_score"]["total_score"]


def test_exam_task_overrides_a_wrong_allowed_snapshot_for_the_student(env):
    """即使条件行误写 allowed，正式考核任务仍强制禁提示并隐藏逐项量表。"""
    api, teacher = env["api"], env["teacher"]
    jia_hdr, jia_user = env["jia"]
    task = _assign_exam(api, teacher, env["class_id"], "CASE-002", "快照纠错考核")
    state = SessionState(owner_id=jia_user["id"], case_id="APPY-001", case_version=2)
    api.repository.create(state)
    with main.ACCOUNTS.connect() as db:
        db.execute("INSERT INTO assignment_sessions VALUES (?,?,?,?)",
                   (task["id"], jia_user["id"], state.session_id, 1.0))
    main.RUNTIME.assessment_conditions.save(state.session_id, jia_user["id"], {
        "recorded_at": 1.0, "assignment_id": task["id"], "assignment_title": task["title"],
        "case_public_id": "CASE-002", "case_id": "APPY-001", "case_version": 2,
        "case_title": "腹痛一天的青年男性模拟患者",
        "rubric_fingerprint": "sha256:wrong", "hint_policy": "allowed",
        "rubric_digest": [{"item_id": "f_onset", "stage": "病史采集",
                           "description": "询问起病时间和诱因", "weight": 1}],
        "model": {"mode": "simulator"},
    })
    detail = api.client.get(f"/api/sessions/{state.session_id}", headers=jia_hdr).json()
    assert detail["assessment"]["hint_policy"] == "denied"
    assert detail["assessment"]["rubric_digest"] == []
    assert detail["assessment"]["rubric_digest_withheld"] is True
    assert detail["history_coverage"]["hint_denied"] is True
    assert all(domain["hint"] == "" for domain in detail["history_coverage"]["domains"])
    # 教师仍能看到当时记录的原值（历史记录不被改写）。
    stored = main.RUNTIME.assessment_conditions.get(state.session_id)
    assert stored["hint_policy"] == "allowed"


def test_teacher_sees_selected_config_separate_from_per_request_evidence(env):
    """教师页分开给出「开训选定」与逐次问诊/反馈实际证据，角色名不被当作型号。"""
    api, teacher = env["api"], env["teacher"]
    jia_hdr, jia_user = env["jia"]
    task = _assign_exam(api, teacher, env["class_id"], "CASE-002", "配置复核考核")
    sid = api.client.post(f"/api/assignments/{task['id']}/start", headers=jia_hdr).json()["session_id"]
    api.client.post(f"/api/sessions/{sid}/ask", headers=jia_hdr,
                    json={"request_id": "q1", "question": "有没有恶心呕吐？"})
    api.client.post(f"/api/sessions/{sid}/seal", headers=jia_hdr, json={"request_id": "s1"})
    api.client.post(f"/api/sessions/{sid}/feedback", headers=jia_hdr, json={"request_id": "f1"})
    record = api.client.get(f"/api/teacher/scores/{sid}?owner_id={jia_user['id']}",
                            headers=teacher).json()
    effective = record["effective_config"]
    assert effective["selected"]["recorded"] is True
    assert effective["selected"]["mode"] == "simulator"
    assert "不是模型型号" in effective["selected"]["note"]
    assert effective["patient"]["request_count"] == 1
    request = effective["patient"]["requests"][0]
    assert request["seq"] == 1 and request["source"] == "simulator"
    assert request["real_platform"] is False
    assert "不包含供应商返回的型号字段" in effective["patient"]["notice"]
    assert effective["feedback"]["generated"] is True
    assert effective["feedback"]["source"] == "local_rules"
    assert effective["feedback"]["real_platform"] is False
    serialized = json.dumps(record, ensure_ascii=False)
    assert "api_key" not in serialized and "token" not in serialized.lower()


# ------------------------------------------------------------------ 反馈四情形

def _run_feedback_scenario(api, headers, second_question=None):
    """一轮偏题 + 可选第 2 轮主题问 → 封存 → 评分与本地规则反馈。"""
    sid = api.client.post("/api/sessions?case_id=CASE-002", headers=headers).json()["session_id"]
    questions = ["有没有恶心呕吐？"]
    if second_question is not None:
        questions.append(second_question)
    for index, question in enumerate(questions):
        response = api.client.post(f"/api/sessions/{sid}/ask", headers=headers,
                                   json={"request_id": f"q{index}", "question": question})
        assert response.status_code == 200, response.text
    sealed = api.client.post(f"/api/sessions/{sid}/seal", headers=headers, json={"request_id": "s1"})
    assert sealed.status_code == 200, sealed.text
    score = api.client.get(f"/api/sessions/{sid}/score", headers=headers).json()
    feedback = api.client.post(f"/api/sessions/{sid}/feedback", headers=headers,
                               json={"request_id": "fb1"})
    assert feedback.status_code == 200, feedback.text
    detail = api.client.get(f"/api/sessions/{sid}", headers=headers).json()
    events = [event for event in detail["state"]["events"] if event["action"] == "ask"]
    return sid, score, feedback.json(), events


def _onset(score: dict) -> dict:
    return next(item for item in score["items"] if item["item_id"] == "f_onset")


def _history_feedback(feedback: dict) -> dict:
    return next(item for item in feedback["items"] if item["stage"] == "病史采集")


def test_f_onset_full_partial_and_absent_answers(env):
    """按实际答复和保存事件核对全命中、部分命中和未询问。"""
    api = env["api"]
    jia_hdr, jia_user = env["jia"]

    # 情形 1：时间与诱因都取得。
    sid1, score1, feedback1, events1 = _run_feedback_scenario(
        api, jia_hdr, "什么时候开始的？有没有什么诱因？")
    onset1 = _onset(score1)
    assert set(api.repository.get(sid1, jia_user["id"]).events[1].result["answer_atom_ids"]) == {
        "f_onset#a1", "f_onset#a3"}
    assert onset1["score"] == 1 and onset1["improvement"] == ""
    assert "已取得" not in onset1["reason"]
    hist1 = _history_feedback(feedback1)
    assert "仍需追问" not in hist1["improvement"]
    assert "再问起病时间" not in hist1["improvement"]
    assert events1[1]["seq"] == 2
    assert "24小时" in events1[1]["result"]["answer"]
    assert "诱因" in events1[1]["result"]["answer"]

    # 情形 2：只取得时间。三处（评分理由、改进建议、最终发布反馈）都写清已取得与待追问。
    sid2, score2, feedback2, events2 = _run_feedback_scenario(api, jia_hdr, "什么时候开始的？")
    onset2 = _onset(score2)
    assert api.repository.get(sid2, jia_user["id"]).events[1].result["answer_atom_ids"] == ["f_onset#a1"]
    assert onset2["score"] == 0
    assert "已取得：大约24小时前开始的" in onset2["reason"]
    assert "仍缺" in onset2["reason"]
    assert "起病时间已取得，仍需追问起病诱因" in onset2["improvement"]
    assert "没有明显诱因" not in onset2["improvement"]  # 患者未说出的答案不出现
    assert "没有受伤" not in onset2["improvement"]
    hist2 = _history_feedback(feedback2)
    assert "起病时间已取得，仍需追问起病诱因" in hist2["improvement"]
    assert "建议询问：询问起病时间和诱因" not in hist2["improvement"]
    assert "已取得：大约24小时前开始的" in hist2["comment"]
    assert "没有明显诱因" not in json.dumps(feedback2, ensure_ascii=False)
    # 其他同名评分项保持自己的口径。
    migration2 = next(item for item in score2["items"] if item["item_id"] == "f_pain_migration")
    assert migration2["improvement"] == "建议询问疼痛最初出现的位置以及是否发生转移。"
    assert "起病时间" not in migration2["improvement"]
    # 第 2 轮事件可定位，评分证据指向它。
    second = next(event for event in events2 if event["seq"] == 2)
    assert second["intent"] == "什么时候开始的？"
    assert "24小时" in second["result"]["answer"]
    assert second["event_id"] in onset2["evidence_event_ids"]

    # 情形 3：两者均未取得。
    _, score3, feedback3, events3 = _run_feedback_scenario(api, jia_hdr)
    onset3 = _onset(score3)
    assert onset3["score"] == 0
    assert "未找到满足时点和证据类型的事件" in onset3["reason"]
    assert onset3["improvement"] == "建议询问：询问起病时间和诱因"
    assert "建议询问：询问起病时间和诱因" in _history_feedback(feedback3)["improvement"]
    assert len(events3) == 1

def test_onset_question_without_disclosed_answer(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch, agent=select("f_gi"))
    sid = env.client.post("/api/sessions?case_id=CASE-002", headers=env.headers).json()["session_id"]
    assert env.ask(sid, "有没有恶心呕吐？", "q1").is_success
    env.agent = select()
    assert env.ask(sid, "什么时候开始的？", "q2").is_success
    event = env.stored_events(sid)[1]
    assert event.intent == "什么时候开始的？" and event.result["answer"].startswith("我不太确定")
    assert not event.result["answer_atom_ids"] and event.result["fallback"]
    assert env.client.post(f"/api/sessions/{sid}/seal", headers=env.headers, json={"request_id": "s"}).is_success
    onset = _onset(env.client.get(f"/api/sessions/{sid}/score", headers=env.headers).json())
    assert onset["score"] == 0 and event.event_id not in onset["evidence_event_ids"]
    assert onset["improvement"] == "建议询问：询问起病时间和诱因"
    # Read the student-facing rule feedback for this sealed controlled patient exchange.
    env.runtime.feedback_service.settings = replace(env.settings, mode="simulator")
    feedback = env.client.post(f"/api/sessions/{sid}/feedback", headers=env.headers, json={"request_id": "fb"})
    assert feedback.is_success and "起病时间已取得" not in _history_feedback(feedback.json())["improvement"]


def test_historical_case_version_keeps_its_own_follow_up_wording(env):
    """历史病例版本沿用自身评分口径：v1 不套用 v2 的方向性追问措辞。"""
    api = env["api"]
    jia_hdr, jia_user = env["jia"]
    state = SessionState(owner_id=jia_user["id"], case_id="APPY-001", case_version=1)
    api.repository.create(state)
    response = api.client.post(f"/api/sessions/{state.session_id}/ask", headers=jia_hdr,
                               json={"request_id": "q1", "question": "什么时候开始的？"})
    assert response.status_code == 200, response.text
    api.client.post(f"/api/sessions/{state.session_id}/seal", headers=jia_hdr,
                    json={"request_id": "s1"})
    score = api.client.get(f"/api/sessions/{state.session_id}/score", headers=jia_hdr).json()
    onset = _onset(score)
    assert onset["score"] == 0
    assert onset["improvement"] == "建议询问：询问起病时间和诱因"
    assert "起病时间已取得" not in onset["improvement"]


# ------------------------------------------------------------------ 受控 Nexent 草稿

def _contradictory_feedback_items() -> list[dict]:
    return [
        {"stage": "病史采集", "comment": "不必再问起病时间",
         "improvement": "请再问起病时间。", "basis_ids": ["kb_feedback_principles"]},
        *[{"stage": stage, "comment": "本环节保持。", "improvement": "保持当前做法。",
           "basis_ids": ["kb_feedback_principles"]}
          for stage in FEEDBACK_STAGES[1:]],
    ]


def test_controlled_nexent_draft_contradiction_is_located_and_revised(tmp_path, monkeypatch):
    """受控模型原稿建议“再问起病时间”：教师发布前看到与第 2 轮答复矛盾并可定位修订。"""
    bind_demo_class(tmp_path, monkeypatch, ["teacher-reviewer"], ["demo-integration"])
    env = Env(tmp_path, monkeypatch, mode="nexent")
    sid_response = env.client.post("/api/sessions?case_id=CASE-002", headers=env.headers)
    assert sid_response.status_code == 200, sid_response.text
    sid = sid_response.json()["session_id"]

    env.agent = select("f_gi")
    assert env.ask(sid, "有没有恶心呕吐？", "q1").status_code == 200
    env.agent = select("f_onset")
    second = env.ask(sid, "什么时候开始的？", "q2")
    assert second.status_code == 200, second.text
    assert "24小时" in second.json()["answer"]
    sealed = env.client.post(f"/api/sessions/{sid}/seal", headers=env.headers, json={"request_id": "s1"})
    assert sealed.status_code == 200, sealed.text

    # 正常反馈入口：受控 Nexent 运行提交一份含矛盾建议的草稿。
    def contradictory_agent(request, body, service):
        assert service.submit_feedback(token_of(body), _contradictory_feedback_items())["ok"]
        return ok_response("反馈已提交")

    env.agent = contradictory_agent
    generated = env.client.post(f"/api/sessions/{sid}/feedback", headers=env.headers,
                                json={"request_id": "f1"})
    assert generated.status_code == 200, generated.text
    assert generated.json()["review_status"] == "pending_teacher_review"
    assert generated.json()["items"] == []

    state = env.repository.get(sid, "demo-integration")
    stored = env.runtime.feedback_store.get(sid, state.owner_id)
    assert stored is not None and stored["source"] == "nexent"
    draft_hist = next(item for item in stored["items"] if item["stage"] == "病史采集")
    assert draft_hist["improvement"] == "请再问起病时间。"
    assert env.runtime.feedback_store.trace(sid, state.owner_id)["real_platform"] is True

    teacher_headers = {"X-Owner-Id": "teacher-reviewer"}
    review = env.client.get(f"/api/teacher/feedback/{sid}", headers=teacher_headers,
                            params={"owner_id": state.owner_id})
    assert review.status_code == 200, review.text
    record = review.json()
    assert record["editable_items"][0]["improvement"] == "请再问起病时间。"
    conflicts = record["evidence_conflicts"]
    assert conflicts and conflicts[0]["stage"] == "病史采集"
    assert conflicts[0]["rubric_item_id"] == "f_onset"
    assert conflicts[0]["obtained"] == "起病时间"
    assert conflicts[0]["evidence"][0]["seq"] == 2
    assert conflicts[0]["evidence"][0]["question"] == "什么时候开始的？"
    assert "24小时" in conflicts[0]["evidence"][0]["answer"]
    assert record["original_evidence_conflicts"]

    corrected = copy.deepcopy(record["editable_items"])
    corrected[0] = {
        "stage": "病史采集", "comment": "起病时间已问得，诱因尚未追问。",
        "improvement": "起病时间已取得，仍需追问起病诱因（如受伤、受凉或饮食等诱因方向）。",
        "evidence_event_ids": [conflicts[0]["evidence"][0]["event_id"]],
        "basis_ids": ["kb_feedback_principles"],
    }
    case = env.service.cases.get(state.case_id, state.case_version)
    snapshot = KnowledgeStore(ROOT / "knowledge").snapshot(corrected, case.case_id, case.version)
    saved = env.client.post(f"/api/teacher/feedback/{sid}", headers=teacher_headers, json={
        "owner_id": state.owner_id, "request_id": "rev-1", "expected_revision": 0,
        "reason": "模型草稿与第 2 轮已保存答复矛盾：起病时间已取得，不能再建议询问。",
        "items": corrected,
        "basis_hashes": {entry["basis_id"]: entry["content_hash"] for entry in snapshot["entries"]},
    })
    assert saved.status_code == 200, saved.text
    assert saved.json()["revision"] == 1

    # 原始模型草稿、教师修订版本分别可追溯。
    original = env.runtime.feedback_store.get(sid, state.owner_id)
    assert original["source"] == "nexent"
    assert next(item for item in original["items"] if item["stage"] == "病史采集")["improvement"] == "请再问起病时间。"
    reviews = env.runtime.feedback_store.reviews(sid, state.owner_id)
    assert reviews[0]["revision"] == 1
    assert "起病时间已取得" in reviews[0]["items"][0]["improvement"]
    assert "矛盾" in reviews[0]["reason"]
    # 修订后待发布版本不再有矛盾；原始草稿的矛盾仍单独可见。
    repaired = env.client.get(f"/api/teacher/feedback/{sid}", headers=teacher_headers,
                              params={"owner_id": state.owner_id}).json()
    assert repaired["evidence_conflicts"] == []
    assert repaired["original_evidence_conflicts"]

    # 学生读到已发布（教师复核）版本，而不是模型原稿。
    student = env.client.get(f"/api/sessions/{sid}/feedback", headers=env.headers)
    assert student.status_code == 200, student.text
    body = student.json()
    assert body["source"] == "teacher_review" and body["review_revision"] == 1
    hist = next(item for item in body["items"] if item["stage"] == "病史采集")
    assert "起病时间已取得，仍需追问起病诱因" in hist["improvement"]
    assert "再问起病时间" not in hist["improvement"]


def test_exam_template_distributes_with_exam_conditions(env):
    api, teacher = env["api"], env["teacher"]
    tpl = api.client.post("/api/teacher/task-templates", headers=teacher,
                          json={"name": "期中", "case_public_id": "CASE-002", "assessment_mode": "exam"})
    assert tpl.is_success and tpl.json()["assessment_mode"] == "exam"
    assigned = api.client.post(f"/api/teacher/task-templates/{tpl.json()['id']}/assign", headers=teacher,
                               json={"class_ids": [env["class_id"]]})
    assert assigned.is_success
    student = env["jia"][0]
    task = api.client.get("/api/assignments", headers=student).json()[0]
    assert task["assessment_mode"] == "exam"
    sid = api.client.post(f"/api/assignments/{task['id']}/start", headers=student).json()["session_id"]
    assert api.client.get(f"/api/sessions/{sid}", headers=student).json()["history_coverage"]["hint_denied"]


def test_missing_platform_receipts_remain_unknown(env):
    from app.teacher_score_api import _effective_config_summary
    api, (headers, user) = env["api"], env["jia"]
    sid = api.client.post("/api/sessions?case_id=CASE-002", headers=headers).json()["session_id"]
    assert api.client.post(f"/api/sessions/{sid}/ask", headers=headers,
                           json={"request_id": "q", "question": "什么时候开始的？"}).is_success
    state = api.repository.get(sid, user["id"])
    state.events[0].result.pop("adapter", None)
    result = _effective_config_summary(state, None, {"tool_calls": []}, {"source": "nexent"})
    assert result["patient"]["requests"][0]["real_platform"] is None
    assert result["feedback"]["source"] == "nexent" and result["feedback"]["real_platform"] is None
