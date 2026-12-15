"""Targeted re-practice: pair finding, gap honesty and two-run comparison.

正式五例全为 draft：失分目标必须如实显示“无配对”（不允许同病例冒充、不允许仅凭科室配对）。
配对路径用隔离的合成已发布病例验证——用与 APPY f_onset 完全同名量表项（「询问起病时间和诱因」，
STEMI 原生即有）证明 find_practice_pair 的两种匹配依据；再用 CAP（无同描述项）验证不匹配。
对照端点按 (stage, description) 严格可比/不可比分列，两次训练必须同属一名学生。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from app import main
from app.accounts import AccountStore
from app.department_config import save_department_config
from app.integration.runtime import IntegrationRuntime
from app.models import CaseDefinition
from app.case_store import CaseStore
from app.practice_pairing import comparison_rows, find_practice_pair
from test_cases_config import ROOT, Api
from test_integration import settings_for
from reviewer_helpers import activate_synthetic_qualification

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
    # 合成审核资质（隔离夹具，非真实医学审核）：覆盖 03/03.04 与 04/04.01，发布配对病例用。
    activate_synthetic_qualification(accounts, "teacher-a", "03", "03.04")
    activate_synthetic_qualification(accounts, "teacher-a", "04", "04.01")
    from app.roster import roster_for
    roster = roster_for(accounts)
    with accounts.connect() as db:
        teacher_id = db.execute("SELECT id FROM accounts WHERE username='teacher-a'").fetchone()["id"]
    klass = roster.create_class(teacher_id, "临床2024级1班")
    added = roster.add_students(klass["id"], teacher_id, [{"username": "stu-zhang", "display_name": "张三"}])
    temp_pw = next(r["temporary_password"] for r in added if r["username"] == "stu-zhang")

    def login(username, password):
        response = api.client.post("/api/auth/login", json={"username": username, "password": password})
        assert response.status_code == 200, response.text
        return {"Authorization": "Bearer " + response.json()["token"]}, response.json()["user"]

    teacher, _ = login("teacher-a", PW)
    student, student_user = login("stu-zhang", temp_pw)
    changed = api.client.post("/api/auth/password", headers=student,
                              json={"current_password": temp_pw, "new_password": SPW})
    assert changed.status_code == 200, changed.text
    student, student_user = login("stu-zhang", SPW)
    return {"api": api, "teacher": teacher, "student": student, "student_user": student_user}


def test_formal_cases_show_gap_without_pair(env):
    """正式五例全 draft：任何失分目标的 pair 均为 None，理由仍完整可见。"""
    api, student = env["api"], env["student"]
    sid = api.client.post("/api/sessions?case_id=CAP-001", headers=student).json()["session_id"]
    api.client.post(f"/api/sessions/{sid}/ask", headers=student,
                    json={"request_id": "q1", "question": "有没有气短？"})
    api.client.post(f"/api/sessions/{sid}/seal", headers=student, json={"request_id": "s1"})
    data = api.client.get(f"/api/sessions/{sid}/practice-targets", headers=student).json()
    assert data["targets"], "失分目标不为空"
    assert all(target["pair"] is None for target in data["targets"])
    assert "不足以构成配对" in data["notice"]
    # 别的学生看不到这次训练。
    assert api.client.get(f"/api/sessions/{sid}/practice-targets",
                          headers={"X-Owner-Id": "student-other"}).status_code in (401, 403)


def test_pair_requires_capability_evidence_not_subspecialty(tmp_path):
    """配对必须有能力依据：同描述项可配对；仅同科室/描述不同不可配对。"""
    store = CaseStore(ROOT / "cases")
    appy = store.get("APPY-001", 2)
    stemi = store.get("STEMI-001", 3)
    cap = store.get("CAP-001", 2)
    # 同环节同名量表项「询问起病时间和诱因」→ 配对，并带出证据说明。
    pair = find_practice_pair(appy, "f_onset", [stemi, cap])
    assert pair is not None and pair["public_id"] == "CASE-001"
    assert pair["match_reason"] == "identical_rubric_item"
    assert "同环节同名评分项" in pair["match_evidence"]
    assert pair["matched_item"]["description"] == "询问起病时间和诱因"
    # 「开立血常规」vs「开立血常规评估感染」描述不同 → 不配对（即使同科室）。
    assert find_practice_pair(appy, "ex_cbc", [cap]) is None
    # 不存在的评分项 → 不配对。
    assert find_practice_pair(appy, "f_nope", [stemi, cap]) is None


def _publish_pair_case(api, teacher):
    """走既有发布状态机（draft→validated→under_review→published）发布合成配对病例。"""
    base = CaseDefinition.model_validate(json.loads((ROOT / "cases" / "stemi_case_v3.json").read_text(encoding="utf-8")))
    payload = json.loads(base.model_copy(deep=True).model_copy(update={
        "case_id": "TEACH-PAIR-001", "public_id": "PAIR-001", "version": 1,
        "title": "配对起病时间问诊训练（合成）", "department_code": "03", "subspecialty_code": "03.04",
        "source_case_id": None, "source_version": None,
    }).model_dump_json())
    payload["review_status"] = "draft"
    saved = api.client.put("/api/teacher/cases/TEACH-PAIR-001", headers=teacher, json=payload)
    assert saved.status_code == 200, saved.text
    assert api.client.post("/api/teacher/cases/TEACH-PAIR-001/versions/1/validate",
                           headers=teacher).status_code == 200
    assert api.client.post("/api/teacher/cases/TEACH-PAIR-001/versions/1/submit-review",
                           headers=teacher).status_code == 200
    published = api.client.post(
        "/api/teacher/cases/TEACH-PAIR-001/versions/1/publish", headers=teacher,
        json={"review_date": "2026-12-08", "confirm_medical_review": True})
    assert published.status_code == 200, published.text


def test_teacher_publishes_pair_case_then_student_gets_target(env):
    """合成夹具：配对病例发布后，学生的失分目标可拿到带证据的配对。

    目标清单按失分从高到低取前三项；本测试用「跳过前三直接验证 f_onset 的配对可见性」，
    同时保留 f_onset 出现在清单时的完整断言。
    """
    api, teacher, student = env["api"], env["teacher"], env["student"]
    _publish_pair_case(api, teacher)
    sid = api.client.post("/api/sessions?case_id=CASE-002", headers=student).json()["session_id"]
    # 完全偏题的问题 → 多项失分；前三项仍构成目标清单。
    api.client.post(f"/api/sessions/{sid}/ask", headers=student,
                    json={"request_id": "q1", "question": "今天天气怎么样？"})
    api.client.post(f"/api/sessions/{sid}/seal", headers=student, json={"request_id": "s1"})
    data = api.client.get(f"/api/sessions/{sid}/practice-targets", headers=student).json()
    assert 0 < len(data["targets"]) <= 3
    onset = next(t for t in data["targets"] if t["item_id"] == "f_onset")
    assert onset["pair"]["public_id"] == "PAIR-001"
    original = api.store.get("TEACH-PAIR-001", 1)
    api.store.save_draft(original.model_copy(update={"title":"后续未发布草稿"}), "fixture")
    updated = api.client.get(f"/api/sessions/{sid}/practice-targets", headers=student).json()
    still_published = next(t["pair"] for t in updated["targets"] if t["item_id"] == "f_onset")
    assert still_published["version"] == 1 and still_published["title"] == original.title
    assert onset["pair"]["version"] == 1
    assert onset["pair"]["matched_item"]["description"] == "询问起病时间和诱因"



def test_practice_run_and_comparison_with_comparable_items(env):
    """失分 → 开配对训练 → 封存 → 两次对照：可比项/不可比项分列，同病例拒绝。"""
    api, teacher, student = env["api"], env["teacher"], env["student"]
    _publish_pair_case(api, teacher)
    # 第一次：APPY 只问恶心 → f_onset 失分。
    first = api.client.post("/api/sessions?case_id=CASE-002", headers=student).json()["session_id"]
    api.client.post(f"/api/sessions/{first}/ask", headers=student,
                    json={"request_id": "q1", "question": "恶心呕吐吗？"})
    api.client.post(f"/api/sessions/{first}/seal", headers=student, json={"request_id": "s1"})
    # 第二次：配对病例问起病时间。
    second = api.client.post(f"/api/sessions/{first}/practice?item_id=f_onset&public_id=PAIR-001&version=1", headers=student, json={"request_id":"retry"}).json()["session_id"]
    replay = api.client.post(f"/api/sessions/{first}/practice?item_id=f_onset&public_id=PAIR-001&version=1",
                             headers=student, json={"request_id":"retry"})
    assert replay.json()["session_id"] == second
    api.client.post(f"/api/sessions/{second}/ask", headers=student,
                    json={"request_id": "q1", "question": "胸痛是什么时候开始的？"})
    api.client.post(f"/api/sessions/{second}/seal", headers=student, json={"request_id": "s1"})
    progress = api.client.get("/api/teacher/dashboard", headers=teacher).json()["practice_progress"]
    assert len(progress["items"]) == 1
    tracked = progress["items"][0]
    assert tracked["skill"] == "询问起病时间和诱因" and tracked["pairs"] == tracked["students"] == 1
    assert tracked["before"] == 0
    # 对照：可比项包含「询问起病时间和诱因」，其余列为不可比。
    response = api.client.get(f"/api/sessions/{first}/practice-comparison?other={second}",
                              headers=student)
    assert response.status_code == 200, response.text
    comparison = response.json()
    comparable = [row["description"] for row in comparison["comparable_items"]]
    assert "询问起病时间和诱因" in comparable
    assert comparison["not_comparable_items"], "量表不同的项目必须列为不可比"
    assert comparison["current"]["adjudication_revision"] == 0
    assert comparison["other"]["adjudication_revision"] == 0
    assert any(r.get("side") == "other" for r in comparison["not_comparable_items"])
    assert comparison["other"]["session_id"] == second
    assert api.client.post(f"/api/sessions/{first}/practice?item_id=f_onset&public_id=PAIR-001&version=2", headers=student, json={"request_id":"retry"}).status_code == 409
    unrelated = api.client.post("/api/sessions?case_id=PAIR-001", headers=student).json()["session_id"]
    api.client.post(f"/api/sessions/{unrelated}/seal", headers=student, json={"request_id":"seal"})
    assert api.client.get(f"/api/sessions/{first}/practice-comparison?other={unrelated}", headers=student).status_code == 422
    # 同一病例的两次重练不构成对照。
    again = api.client.post("/api/sessions?case_id=CASE-002", headers=student).json()["session_id"]
    api.client.post(f"/api/sessions/{again}/ask", headers=student,
                    json={"request_id": "q1", "question": "腹痛吗？"})
    api.client.post(f"/api/sessions/{again}/seal", headers=student, json={"request_id": "s1"})
    rejected = api.client.get(f"/api/sessions/{first}/practice-comparison?other={again}",
                              headers=student)
    assert rejected.status_code == 422
    assert "不构成配对对照" in rejected.json()["detail"]
    # 未封存训练不能对照。
    unsealed = api.client.post("/api/sessions?case_id=PAIR-001", headers=student).json()["session_id"]
    assert api.client.get(f"/api/sessions/{first}/practice-comparison?other={unsealed}",
                          headers=student).status_code == 409


def test_comparison_rows_marks_not_comparable_for_different_rubrics():
    """纯函数级：同名项可比、异名项进不可比清单且不计分。"""
    store = CaseStore(ROOT / "cases")
    appy = store.get("APPY-001", 2)
    stemi = store.get("STEMI-001", 3)
    # 用两个封存快照代替真实训练（comparison_rows 只读快照与量表）。
    from app.models import ScoreItem, ScoreSnapshot
    snap_a = ScoreSnapshot(session_id="s-a", seal_seq=2, total_score=1, max_score=14, status="complete",
                           items=[
                               ScoreItem(item_id="f_onset", stage="病史采集", hit=True, score=1, max_score=1,
                                         evidence_event_ids=[], reason="ok", improvement=""),
                               ScoreItem(item_id="f_pain_migration", stage="病史采集", hit=False, score=0,
                                         max_score=1, evidence_event_ids=[], reason="未问", improvement=""),
                           ])
    snap_b = ScoreSnapshot(session_id="s-b", seal_seq=2, total_score=1, max_score=10, status="complete",
                           items=[
                               ScoreItem(item_id="f_pain_onset", stage="病史采集", hit=True, score=1, max_score=1,
                                         evidence_event_ids=[], reason="ok", improvement=""),
                               ScoreItem(item_id="f_pain_character", stage="病史采集", hit=True, score=1,
                                         max_score=1, evidence_event_ids=[], reason="ok", improvement=""),
                           ])
    result = comparison_rows(appy, snap_a, stemi, snap_b)
    comparable = {row["description"] for row in result["comparable_items"]}
    assert "询问起病时间和诱因" in comparable
    descriptions = {row["description"] for row in result["not_comparable_items"]}
    assert "疼痛从哪里开始" not in descriptions  # APPY 描述为「转移性右下腹痛…」等，不与 STEMI 同名
    assert all("不可比" in row["reason"] for row in result["not_comparable_items"])
    assert "不可比" in result["notice"]


@pytest.mark.parametrize("file", sorted((ROOT / "evaluation/practice_drafts").glob("CASE-*.json")),
                         ids=lambda path: path.stem)
def test_synthetic_pair_import_publish_and_resume(env, file):
    """Only the isolated test store can transition these synthetic drafts."""
    api, teacher, student = env["api"], env["teacher"], env["student"]
    draft = CaseDefinition.model_validate_json(file.read_text(encoding="utf8"))
    source = api.store.get(draft.source_case_id, draft.source_version)
    if draft.subspecialty_code not in {"03.04", "04.01"}:
        activate_synthetic_qualification(main.ACCOUNTS, "teacher-a", draft.department_code,
                                         draft.subspecialty_code)
    first = api.client.post(f"/api/sessions?case_id={source.public_id}", headers=student).json()["session_id"]
    prefix = f"/api/sessions/{first}"
    assert api.client.post(prefix + "/seal", headers=student, json={"request_id": "seal"}).is_success
    case_url = f"/api/teacher/cases/{draft.case_id}"
    saved = api.client.put(case_url, headers=teacher, json=draft.model_dump(mode="json"))
    assert saved.status_code == 200, saved.text
    version = case_url + f"/versions/{saved.json()['version']}"
    for step in ("validate", "submit-review"):
        response = api.client.post(f"{version}/{step}", headers=teacher)
        assert response.status_code == 200, response.text
    assert all(not row["pair"] for row in api.client.get(
        prefix + "/practice-targets", headers=student).json()["targets"])
    published = api.client.post(version + "/publish", headers=teacher,
                                json={"review_date": "2026-12-08", "confirm_medical_review": True})
    assert published.status_code == 200, published.text
    targets = api.client.get(prefix + "/practice-targets", headers=student).json()["targets"]
    target = next(row for row in targets if row["pair"])
    pair = target["pair"]
    assert pair["public_id"] == draft.public_id and pair["match_evidence"]
    params = dict(item_id=target["item_id"], public_id=draft.public_id, version=pair["version"])
    child = api.client.post(prefix + "/practice", headers=student, params=params,
                            json={"request_id": "start"}).json()["session_id"]
    stored = api.store.get(draft.case_id, pair["version"])
    api.store.save_draft(stored.model_copy(update={"title": "未发布的后续编辑"}), "fixture")
    detail = api.client.get(f"/api/sessions/{child}", headers=student).json()["case"]
    assert detail["version"] == pair["version"] and detail["title"] == draft.title
    assert api.client.post(f"/api/sessions/{child}/seal", headers=student,
                           json={"request_id": "seal"}).is_success
    comparison = api.client.get(prefix + "/practice-comparison", headers=student, params={"other": child})
    assert comparison.status_code == 200 and comparison.json()["comparable_items"]
