"""科室—病例覆盖清单的去重、映射与证据可追溯性测试。

本文件不执行真实训练或外部服务；使用仓库内病例文件和临时测试数据目录。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import app.department_coverage as department_coverage
from app.case_store import CaseStore
from app.department_catalog import map_legacy_specialty
from app.department_catalog_data import (
    DEPARTMENT_NAMES,
    EXCLUDED_LEVEL_2_ITEMS,
    REFERENCE_COUNT_RECONCILIATION,
    SUBSPECIALTY_NAMES,
    UNRESOLVED_SOURCE_DETAILS,
)
from app.department_config import DepartmentConfig, save_department_config
from app.department_coverage import TRAINING_EVIDENCE, build_department_coverage
from app.integration.knowledge import KnowledgeStore

ROOT = Path(__file__).parents[1]

EXPECTED_CASES = {
    "CASE-001": ("STEMI-001", "03", "03.04", [1, 2, 3], "突发胸痛2小时"),
    "CASE-002": ("APPY-001", "04", "04.01", [1, 2], "腹痛1天"),
    "CASE-003": ("STROKE-001", "03", "03.03", [1, 2], "突发言语含糊、右侧肢体无力1小时"),
    "CASE-004": ("CAP-001", "03", "03.01", [1, 2], "发热、咳嗽3天"),
    "CASE-005": ("DKA-001", "03", "03.07", [1, 2], "口渴多尿、恶心呕吐2天"),
}


def _coverage(config: DepartmentConfig | None = None) -> dict:
    return build_department_coverage(
        CaseStore(ROOT / "cases"),
        config or DepartmentConfig(frozenset(), frozenset(), False),
        KnowledgeStore(ROOT / "knowledge"),
    )


def test_five_unique_cases_and_eleven_versions_are_not_double_counted():
    coverage = _coverage()
    assert coverage["totals"]["cases_unique"] == 5
    assert coverage["totals"]["case_versions"] == 11
    assert len(coverage["cases"]) == 5

    actual = {
        item["public_id"]: (
            item["case_id"],
            item["department_code"],
            item["subspecialty_code"],
            item["versions"],
            item["chief_complaint"],
        )
        for item in coverage["cases"]
    }
    assert actual == EXPECTED_CASES
    assert len({item["case_id"] for item in coverage["cases"]}) == 5
    assert len({item["public_id"] for item in coverage["cases"]}) == 5
    assert all(item["version_count"] == len(item["versions"]) for item in coverage["cases"])


def test_department_and_subspecialty_case_paths_are_derived_from_case_metadata():
    coverage = _coverage()
    assert coverage["totals"]["departments_with_cases"] == 2
    assert coverage["totals"]["subspecialty_paths_with_cases"] == 5

    internal = next(item for item in coverage["departments"] if item["code"] == "03")
    assert internal["has_cases"] is True
    children = {child["code"]: child for child in internal["subspecialties"]}
    assert set(children) == {
        "03.01", "03.02", "03.03", "03.04", "03.05",
        "03.06", "03.07", "03.08", "03.09", "03.10",
    }
    assert children["03.01"]["case_ids"] == ["CAP-001"]
    assert children["03.03"]["case_ids"] == ["STROKE-001"]
    assert children["03.04"]["case_ids"] == ["STEMI-001"]
    assert children["03.07"]["case_ids"] == ["DKA-001"]
    assert children["03.02"]["case_ids"] == []

    surgery = next(item for item in coverage["departments"] if item["code"] == "04")
    assert surgery["subspecialties"][0]["code"] == "04.01"
    assert surgery["subspecialties"][0]["case_ids"] == ["APPY-001"]


def test_empty_departments_are_explicit_and_do_not_create_cases():
    coverage = _coverage()
    assert coverage["totals"]["selectable_level_1_without_cases"] == 32
    assert coverage["totals"]["selectable_level_2_without_cases"] == 115

    pediatrics = next(item for item in coverage["departments"] if item["code"] == "05")
    assert pediatrics["case_count"] == 0
    assert pediatrics["has_cases"] is False
    assert pediatrics["version_count"] == 0
    assert [child["code"] for child in pediatrics["subspecialties"]] == [
        "05.01", "05.02", "05.03", "05.04", "05.05",
    ]
    assert all(child["case_count"] == 0 for child in pediatrics["subspecialties"])


def test_reference_catalog_count_reconciliation_is_complete():
    coverage = _coverage()
    assert len(DEPARTMENT_NAMES) == 34
    assert len(SUBSPECIALTY_NAMES) == 120
    assert len(set(DEPARTMENT_NAMES)) == len(DEPARTMENT_NAMES)
    assert len(set(SUBSPECIALTY_NAMES)) == len(SUBSPECIALTY_NAMES)
    assert all(code.split(".", 1)[0] in DEPARTMENT_NAMES for code in SUBSPECIALTY_NAMES)
    assert len(EXCLUDED_LEVEL_2_ITEMS) == 18
    assert len(UNRESOLVED_SOURCE_DETAILS) == 5
    assert REFERENCE_COUNT_RECONCILIATION["public_reported_level_2"] == 143
    assert REFERENCE_COUNT_RECONCILIATION["selectable_level_2"] == 120
    assert REFERENCE_COUNT_RECONCILIATION["coded_rows_verified"] == 138
    assert REFERENCE_COUNT_RECONCILIATION["official_item_confirmation"] is False
    assert coverage["totals"]["level_2_reference_only"] == 18
    assert coverage["totals"]["level_2_unresolved"] == 5
    assert coverage["totals"]["coded_rows_verified"] == 138
    assert coverage["totals"]["candidate_unresolved"] == 5
    assert coverage["totals"]["arithmetic_total"] == 143
    assert coverage["totals"]["arithmetic_matches_public_total"] is True
    assert coverage["totals"]["official_item_confirmation"] is False
    assert len(coverage["reference_only"]) == 18
    assert len(coverage["unresolved"]) == 5
    assert {item["status"] for item in coverage["unresolved"]} == {
        "version_conflict", "uncoded",
    }


def test_training_evidence_paths_exist_and_medical_review_is_not_claimed():
    coverage = _coverage()
    assert TRAINING_EVIDENCE
    for item in TRAINING_EVIDENCE:
        assert (ROOT / item["evidence_path"]).is_file(), item["evidence_path"]

    for case in coverage["cases"]:
        assert case["has_full_training_evidence"] is True
        assert case["has_medical_review"] is False
        assert case["latest"]["medical_review_completed"] is False
        assert case["latest"]["review_status"] == "draft"
        assert case["latest"]["reviewer"] is None
        assert case["latest"]["review_date"] is None


def test_old_versions_have_no_borrowed_training_evidence():
    coverage = _coverage()
    stemi = next(item for item in coverage["cases"] if item["case_id"] == "STEMI-001")
    first = next(item for item in stemi["versions_detail"] if item["version"] == 1)
    assert first["training_evidence"] == []
    assert first["full_training_evidence"] is False
    assert first["medical_review_completed"] is False


def test_legacy_specialty_mapping_is_preserved_for_all_five_cases():
    assert map_legacy_specialty("心内科/急诊") == ("03", "03.04")
    assert map_legacy_specialty("普外科/急诊") == ("04", "04.01")
    assert map_legacy_specialty("神经内科/急诊") == ("03", "03.03")
    assert map_legacy_specialty("呼吸内科/急诊") == ("03", "03.01")
    assert map_legacy_specialty("内分泌科/急诊") == ("03", "03.07")
    assert map_legacy_specialty("未登记专科") == (None, None)


def test_institution_enablement_is_separate_from_catalogued_status():
    coverage = _coverage()
    assert coverage["institution"]["configured"] is False
    assert all(item["enabled"] is False for item in coverage["departments"])
    assert all(item["enabled_state"] == "unconfirmed" for item in coverage["departments"])

    config = DepartmentConfig(
        frozenset({"03", "04"}),
        frozenset({"03.01", "03.02", "03.03", "03.04", "03.05", "03.07", "04.01"}),
        True,
        "synthetic-test-operator",
        "test-fixture",
    )
    enabled = _coverage(config)
    by_code = {item["code"]: item for item in enabled["departments"]}
    assert by_code["03"]["enabled_state"] == "enabled"
    assert by_code["04"]["enabled_state"] == "enabled"
    assert by_code["05"]["enabled_state"] == "disabled"
    assert by_code["03"]["subspecialties"][0]["enabled_state"] == "enabled"


def test_teacher_catalog_marks_enabled_but_empty_department(tmp_path, monkeypatch):
    from test_cases_config import Api

    api = Api(tmp_path, monkeypatch)
    save_department_config(
        tmp_path / "department-catalog.json",
        {"03", "04", "05"},
        {"03.01", "03.02", "03.03", "03.04", "03.05", "03.07", "04.01", "05.01"},
        "synthetic-test-operator",
    )
    response = api.client.get(
        "/api/teacher/department-catalog", headers={"X-Owner-Id": "teacher-wang"}
    )
    assert response.status_code == 200, response.text
    catalog = response.json()
    pediatrics = next(item for item in catalog["departments"] if item["code"] == "05")
    assert pediatrics["case_count"] == 0
    assert pediatrics["version_count"] == 0
    assert pediatrics["has_cases"] is False
    assert pediatrics["subspecialties"][0]["case_count"] == 0


def test_teacher_coverage_endpoint_reports_traceable_totals(tmp_path, monkeypatch):
    from test_cases_config import Api

    api = Api(tmp_path, monkeypatch)
    response = api.client.get(
        "/api/teacher/department-coverage", headers={"X-Owner-Id": "teacher-wang"}
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["totals"]["cases_unique"] == 5
    assert data["totals"]["case_versions"] == 11
    assert data["totals"]["departments_with_cases"] == 2
    assert data["totals"]["subspecialty_paths_with_cases"] == 5
    assert data["totals"]["cases_with_full_training_evidence"] == 5
    assert data["totals"]["cases_with_latest_full_training_evidence"] == 5
    assert data["totals"]["cases_with_medical_review"] == 0
    assert data["totals"]["coded_rows_verified"] == 138
    assert data["totals"]["candidate_unresolved"] == 5
    assert data["totals"]["official_item_confirmation"] is False
    assert data["institution"]["configured"] is True
    assert {item["public_id"] for item in data["cases"]} == {
        "CASE-001", "CASE-002", "CASE-003", "CASE-004", "CASE-005",
    }


def _write_case(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_versions_are_aggregated_by_each_versions_own_department(tmp_path):
    """v3 内科有证据、v4 外科无证据时，两个科室各按 1 版统计，最新行不借旧证据。"""
    cases_dir = tmp_path / "cases"
    teacher_dir = tmp_path / "teacher_cases"
    cases_dir.mkdir()
    teacher_dir.mkdir()
    v3 = json.loads((ROOT / "cases" / "stemi_case_v3.json").read_text(encoding="utf-8"))
    v4 = json.loads(json.dumps(v3))
    v4.update({
        "version": 4,
        "department_code": "04",
        "subspecialty_code": "04.01",
        "review_status": "draft",
        "reviewer": None,
        "review_date": None,
        "reviewer_account_id": None,
        "reviewer_qualification_id": None,
    })
    _write_case(cases_dir / "STEMI-v3.json", v3)
    _write_case(teacher_dir / "STEMI-v4.json", v4)

    coverage = build_department_coverage(
        CaseStore(cases_dir, teacher_dir),
        DepartmentConfig(frozenset(), frozenset(), False),
        KnowledgeStore(ROOT / "knowledge"),
    )
    stemi = next(item for item in coverage["cases"] if item["case_id"] == "STEMI-001")
    assert stemi["latest_version"] == 4
    assert stemi["department_code"] == "04"
    assert stemi["latest"]["department_code"] == "04"
    assert stemi["latest"]["full_training_evidence"] is False
    assert stemi["latest_full_training_evidence"] is False
    assert stemi["historical_full_training_evidence"] is True
    by_version = {item["version"]: item for item in stemi["versions_detail"]}
    assert by_version[3]["department_code"] == "03"
    assert by_version[3]["full_training_evidence"] is True
    assert by_version[4]["department_code"] == "04"
    assert by_version[4]["full_training_evidence"] is False

    by_department = {item["code"]: item for item in coverage["departments"]}
    assert by_department["03"]["version_count"] == 1
    assert by_department["03"]["full_training_versions"] == [
        {"case_id": "STEMI-001", "version": 3},
    ]
    assert by_department["04"]["version_count"] == 1
    assert by_department["04"]["full_training_versions"] == []
    assert coverage["totals"]["cases_unique"] == 1
    assert coverage["totals"]["case_versions"] == 2
    assert coverage["totals"]["subspecialty_paths_with_cases"] == 2


def test_empty_or_corrupt_or_wrong_version_evidence_is_not_complete(tmp_path, monkeypatch):
    empty = tmp_path / "empty.json"
    empty.write_text("{}", encoding="utf-8")
    wrong = tmp_path / "wrong-version.json"
    _write_case(wrong, [{
        "case": "CASE-001",
        "version": 99,
        "ok": True,
        "steps": [["start", 200], ["ask", 200], ["seal", 200], ["score", 200],
                  ["feedback", 200], ["saved_feedback", 200]],
    }])
    base = {
        "case_id": "STEMI-001",
        "case_version": 3,
        "code_sha": None,
        "scope": "负例测试证据",
        "limitations": "仅用于验证损坏/错版/失败证据不能计为完整。",
    }

    for entry in (
        {**base, "kind": "engineering_simulator", "evidence_path": str(empty)},
        {**base, "kind": "engineering_simulator", "evidence_path": str(tmp_path / "missing.json")},
        {**base, "kind": "real_platform_http", "evidence_path": str(wrong)},
    ):
        monkeypatch.setattr(department_coverage, "TRAINING_EVIDENCE", (entry,))
        coverage = build_department_coverage(
            CaseStore(ROOT / "cases"),
            DepartmentConfig(frozenset(), frozenset(), False),
            KnowledgeStore(ROOT / "knowledge"),
        )
        stemi = next(item for item in coverage["cases"] if item["case_id"] == "STEMI-001")
        assert stemi["latest"]["full_training_evidence"] is False
        assert stemi["latest"]["training_evidence"][0]["complete"] is False
        assert stemi["latest"]["training_evidence"][0]["validation_errors"]


def test_case003_keeps_failed_first_platform_attempt_and_successful_retry():
    coverage = _coverage()
    stroke = next(item for item in coverage["cases"] if item["case_id"] == "STROKE-001")
    evidence = stroke["latest"]["training_evidence"]
    statuses = [(item["kind"], item["complete"]) for item in evidence]
    assert ("real_platform_http", False) in statuses
    assert ("real_platform_http_retry", True) in statuses
    assert stroke["latest"]["full_training_evidence"] is True


def test_published_without_credential_is_not_counted_as_medical_review(tmp_path):
    cases_dir = tmp_path / "cases"
    teacher_dir = tmp_path / "teacher_cases"
    cases_dir.mkdir()
    teacher_dir.mkdir()
    v3 = json.loads((ROOT / "cases" / "stemi_case_v3.json").read_text(encoding="utf-8"))
    legacy = json.loads(json.dumps(v3))
    legacy.update({
        "version": 4,
        "review_status": "published",
        "reviewer": "旧格式审核人",
        "review_date": "2026-01-01",
        "reviewer_account_id": None,
        "reviewer_qualification_id": None,
    })
    _write_case(cases_dir / "STEMI-v3.json", v3)
    _write_case(teacher_dir / "STEMI-legacy-published.json", legacy)

    coverage = build_department_coverage(
        CaseStore(cases_dir, teacher_dir),
        DepartmentConfig(frozenset(), frozenset(), False),
        KnowledgeStore(ROOT / "knowledge"),
    )
    stemi = next(item for item in coverage["cases"] if item["case_id"] == "STEMI-001")
    assert stemi["latest"]["published"] is True
    assert stemi["latest"]["medical_review_completed"] is False
    assert stemi["latest"]["medical_review_credential_complete"] is False
    assert stemi["latest"]["review_status_label"] == "已发布，审核凭证待核"
    assert stemi["latest"]["medical_review_status_label"] == "已发布，审核凭证待核"
    assert coverage["totals"]["cases_with_medical_review"] == 0

def _patched_coverage(monkeypatch, entry):
    monkeypatch.setattr(department_coverage, "TRAINING_EVIDENCE", (entry,))
    return build_department_coverage(
        CaseStore(ROOT / "cases"),
        DepartmentConfig(frozenset(), frozenset(), False),
        KnowledgeStore(ROOT / "knowledge"),
    )


def _source_entry(kind: str) -> dict:
    return next(
        dict(row) for row in TRAINING_EVIDENCE
        if row["case_id"] == "STEMI-001" and row["kind"] == kind
    )


def test_engineering_evidence_rejects_missing_teaching_steps_and_unrelated_checks(tmp_path, monkeypatch):
    source = _source_entry("engineering_simulator")
    data = json.loads((ROOT / source["evidence_path"]).read_text(encoding="utf-8"))
    data["requests"] = data["requests"][:1] + [
        request for request in data["requests"]
        if request["url"].endswith(("/seal", "/score", "/feedback"))
    ]
    data["checks"] = [{"name": "unrelated", "passed": True}]
    path = tmp_path / "engineering-missing-steps.json"
    _write_case(path, data)
    entry = {**source, "evidence_path": str(path)}

    coverage = _patched_coverage(monkeypatch, entry)
    assert len(coverage["cases"]) == 5
    stemi = next(item for item in coverage["cases"] if item["case_id"] == "STEMI-001")
    evidence = stemi["latest"]["training_evidence"][0]
    assert evidence["complete"] is False
    assert any("问诊" in error or "开单检查" in error for error in evidence["validation_errors"])
    assert any("关键检查项" in error for error in evidence["validation_errors"])


def test_platform_evidence_rejects_missing_answer_exams_and_feedback(tmp_path, monkeypatch):
    source = _source_entry("real_platform_http")
    data = json.loads((ROOT / source["evidence_path"]).read_text(encoding="utf-8"))
    row = next(item for item in data if item["case"] == "CASE-001")
    row["steps"] = [
        step for step in row["steps"]
        if step[0] in {"start", "ask", "seal", "score", "feedback", "saved_feedback"}
    ]
    row.update(answer_saved=False, returned_exams=0, feedback_items=0, feedback_stages=[])
    path = tmp_path / "platform-missing-steps.json"
    _write_case(path, [row])
    entry = {**source, "evidence_path": str(path)}

    coverage = _patched_coverage(monkeypatch, entry)
    assert len(coverage["cases"]) == 5
    stemi = next(item for item in coverage["cases"] if item["case_id"] == "STEMI-001")
    evidence = stemi["latest"]["training_evidence"][0]
    assert evidence["complete"] is False
    assert any("回答" in error for error in evidence["validation_errors"])
    assert any("检查回报" in error for error in evidence["validation_errors"])
    assert any("反馈" in error for error in evidence["validation_errors"])


def test_malformed_platform_step_marks_only_that_evidence_invalid(tmp_path, monkeypatch):
    source = _source_entry("real_platform_http")
    data = json.loads((ROOT / source["evidence_path"]).read_text(encoding="utf-8"))
    row = next(item for item in data if item["case"] == "CASE-001")
    row["steps"][0][0] = []
    path = tmp_path / "platform-malformed-step.json"
    _write_case(path, [row])
    entry = {**source, "evidence_path": str(path)}

    coverage = _patched_coverage(monkeypatch, entry)
    assert len(coverage["cases"]) == 5
    stemi = next(item for item in coverage["cases"] if item["case_id"] == "STEMI-001")
    evidence = stemi["latest"]["training_evidence"][0]
    assert evidence["complete"] is False
    assert any("步骤名称无效" in error for error in evidence["validation_errors"])

@pytest.mark.parametrize("change,kind", [
    ("check_name", "engineering_simulator"),
    ("start_version", "engineering_simulator"),
    ("feedback_stage", "real_platform_http"),
    ("no_treatment", "real_platform_http"),
])
def test_bad_record_leaves_other_case_evidence_available(tmp_path, monkeypatch, change, kind):
    source = _source_entry(kind)
    data = json.loads((ROOT / source["evidence_path"]).read_text(encoding="utf-8"))
    if change == "check_name":
        data["checks"][0]["name"] = []
    elif change == "start_version":
        data["requests"][0]["output"]["case"]["version"] = 99
    else:
        row = next(item for item in data if item["case"] == "CASE-001")
        if change == "feedback_stage":
            row["feedback_stages"][0] = []
        else:
            row["steps"] = [s for s in row["steps"] if s[0] not in {"aspirin", "reperfusion_pathway"}]
    path = tmp_path / "bad-record.json"
    _write_case(path, data)
    other = next(x for x in TRAINING_EVIDENCE if x["case_id"] == "APPY-001" and x["kind"] == kind)
    monkeypatch.setattr(department_coverage, "TRAINING_EVIDENCE", ({**source, "evidence_path": str(path)}, other))
    cases = {item["case_id"]: item["latest"] for item in _coverage()["cases"]}
    assert not cases["STEMI-001"]["full_training_evidence"]
    assert cases["STEMI-001"]["training_evidence"][0]["validation_errors"]
    assert cases["APPY-001"]["full_training_evidence"]
