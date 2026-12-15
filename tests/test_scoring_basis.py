"""Item-level scoring-basis coverage for the five frozen case versions."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from app.case_store import CaseStore
from app.integration.knowledge import KnowledgeStore
from app.integration.scoring_basis import build_score_basis
from test_cases_config import Api, ROOT
from test_teacher_cases import TEACHER

LATEST = {
    "STEMI-001": 3,
    "APPY-001": 2,
    "STROKE-001": 2,
    "CAP-001": 2,
    "DKA-001": 2,
}
EXPECTED_ITEMS = {
    "STEMI-001": 10,
    "APPY-001": 13,
    "STROKE-001": 12,
    "CAP-001": 12,
    "DKA-001": 12,
}


def _basis(case_id: str, version: int) -> dict:
    return build_score_basis(
        CaseStore(ROOT / "cases").get(case_id, version),
        KnowledgeStore(ROOT / "knowledge"),
    )


def test_existing_teaching_basis_baseline_is_five_of_twentyfive_stages():
    store = KnowledgeStore(ROOT / "knowledge")
    covered = 0
    generic_only = 0
    for case_id, version in LATEST.items():
        coverage = store.coverage(case_id, version)
        covered += sum(1 for ids in coverage["clinical_by_stage"].values() if ids)
        generic_only += len(coverage["missing_clinical_stages"])
    assert covered == 5
    assert generic_only == 20


def test_five_latest_cases_have_item_level_scoring_basis():
    for case_id, version in LATEST.items():
        data = _basis(case_id, version)
        assert data["summary"]["stage_count"] == 5
        assert data["summary"]["item_count"] == EXPECTED_ITEMS[case_id]
        assert data["summary"]["items_missing"] == 0
        assert data["summary"]["items_with_clinical_source"] == EXPECTED_ITEMS[case_id]
        if case_id == "DKA-001":
            assert data["summary"]["items_with_specific_location"] == 2
            assert data["summary"]["items_with_candidate_literature"] == 10
            assert data["summary"]["items_existing_draft"] == 0
        elif case_id == "CAP-001":
            assert data["summary"]["items_with_specific_location"] == 4
            assert data["summary"]["items_with_candidate_literature"] == 8
            assert data["summary"]["items_existing_draft"] == 0
        elif case_id == "STROKE-001":
            assert data["summary"]["items_with_specific_location"] == 6
            assert data["summary"]["items_with_candidate_literature"] == 6
            assert data["summary"]["items_existing_draft"] == 0
        elif case_id == "STEMI-001":
            assert data["summary"]["items_with_specific_location"] == 0
            assert data["summary"]["items_with_candidate_literature"] == 0
            assert data["summary"]["items_existing_draft"] == EXPECTED_ITEMS[case_id]
        elif case_id == "APPY-001":
            assert data["summary"]["items_with_specific_location"] == 7
            assert data["summary"]["items_with_candidate_literature"] == 6
            assert data["summary"]["items_existing_draft"] == 0
        assert data["summary"]["stages_with_specific_basis"] == 5
        assert all(stage["items"] for stage in data["stages"])
        assert all(item["basis"] for stage in data["stages"] for item in stage["items"])


@pytest.mark.parametrize("case,located,basis_id,siblings,locator,located_count,candidate_count", [
    ("APPY-001", "ex_cbc", "sb_appy_cbc", ("ex_us",), "FBC", 7, 6),
    ("APPY-001", "ex_urine", "sb_appy_urine", ("ex_us",), "Urinalysis", 7, 6),
    ("CAP-001", "ex_cbc", "sb_pneumonia_ex_cbc", (), "CBC", 4, 8),
    ("CAP-001", "ex_cxr", "sb_cap_cxr", (), "第 9 条", 4, 8),
    ("CAP-001", "ex_spo2", "sb_cap_spo2", (), "pulse oximetry", 4, 8),
    ("DKA-001", "ex_ketone", "sb_dka_ketone", ("ex_abg",), "Clinical Presentation", 2, 10),
    ("DKA-001", "ex_glucose", "sb_dka_glucose", ("ex_abg",), "initial samples", 2, 10),
])
def test_located_exam_does_not_upgrade_siblings_or_stage(
    case, located, basis_id, siblings, locator, located_count, candidate_count
):
    data = _basis(case, 2)
    exam = next(stage for stage in data["stages"] if stage["stage"] == "检查选择")
    located_item = next(item for item in exam["items"] if item["item_id"] == located)
    assert located_item["status"] == "source_located"
    assert located_item["missing_reason"] is None
    record = located_item["basis"][0]
    assert record["basis_id"] == basis_id
    assert record["source_quality"] == "located"
    reference = record["sources"][0]["located_reference"]
    assert locator in reference
    assert record["clinical_review_status"] == "pending"
    assert record["teaching_setting"]
    # Locating one item must not upgrade its siblings or the whole stage.
    for item_id in siblings:
        sibling = next(item for item in exam["items"] if item["item_id"] == item_id)
        assert sibling["status"] == "candidate_literature"
        assert not sibling["basis"][0]["sources"][0].get("located_reference")
    assert exam["status"] == ("partial" if siblings else "source_located")
    assert data["summary"]["items_with_specific_location"] == located_count
    assert data["summary"]["items_with_candidate_literature"] == candidate_count


def test_dka_abg_specimen_gap_stays_candidate_and_is_visible_to_teachers():
    """病例要求动脉血气；共识原文只支持静脉血气。标本差异写给教师，保持候选。"""
    data = _basis("DKA-001", 2)
    exam = next(stage for stage in data["stages"] if stage["stage"] == "检查选择")
    abg = next(item for item in exam["items"] if item["item_id"] == "ex_abg")
    assert abg["status"] == "candidate_literature"
    assert abg["missing_reason"] is None
    record = abg["basis"][0]
    assert record["basis_id"] == "sb_dka_exam"
    assert record["source_quality"] == "candidate_literature"
    assert not record["sources"][0].get("located_reference")
    # The specimen gap itself (case: arterial vs consensus: venous) is teacher-visible.
    assert "回报“代谢性酸中毒”未注明标本" in record["support"]
    assert "静脉血气" in record["support"]
    assert "动脉" in record["support"]
    assert "动脉" in record["teaching_setting"]
    # The gap must not drag the two located siblings back down, nor borrow from them.
    for item_id, basis_id in (("ex_ketone", "sb_dka_ketone"), ("ex_glucose", "sb_dka_glucose")):
        sibling = next(item for item in exam["items"] if item["item_id"] == item_id)
        assert sibling["status"] == "source_located"
        assert sibling["basis"][0]["basis_id"] == basis_id
    glucose = next(item for item in exam["items"] if item["item_id"] == "ex_glucose")
    assert "未注明标本或检测方法" in glucose["basis"][0]["conditions"]
    assert exam["status"] == "partial"


def test_dka_v1_does_not_borrow_v2_located_entries():
    old = _basis("DKA-001", 1)
    assert all(stage["status"] == "version_not_covered" for stage in old["stages"])
    old_exam = next(stage for stage in old["stages"] if stage["stage"] == "检查选择")
    for item in old_exam["items"]:
        assert item["status"] == "version_not_covered"
        assert not item["basis"]


def test_stroke_sources_match_scoring_actions_and_keep_composite_pending():
    data = _basis("STROKE-001", 2)
    stages = {stage["stage"]: stage for stage in data["stages"]}
    assert stages["检查选择"]["status"] == "source_located"
    assert stages["病史采集"]["status"] == "partial"
    items = {item["item_id"]: item for stage in stages.values() for item in stage["items"]}
    for key, basis_id, locator in [
        ("ex_ct_head", "sb_stroke_ct_head", "IVT evaluation"),
        ("ex_glucose", "sb_stroke_glucose", "4.6.1"),
        ("ex_ecg", "sb_stroke_ecg", "3.3"),
        ("f_symptom_detail", "sb_stroke_f_symptom_detail", "Medical history"),
        ("f_onset_time", "sb_stroke_onset", "3.2"),
        ("stroke_pathway", "sb_stroke_pathway", "4.1"),
    ]:
        assert items[key]["status"] == "source_located"
        record = items[key]["basis"][0]
        assert record["basis_id"] == basis_id
        assert locator in record["sources"][0]["located_reference"]
        assert all(source["located_reference"] for source in record["sources"])
        assert record["clinical_review_status"] == "pending"

    assert stages["治疗"]["status"] == "partial"
    assert items["supportive_care"]["status"] == "candidate_literature"
    assert "不表示已经实施" in items["stroke_pathway"]["basis"][0]["teaching_setting"]
    composite = items["f_anticoag"]
    assert composite["status"] == "candidate_literature"
    assert all(word in composite["basis"][0]["support"] for word in ("抗凝", "出血", "手术", "外伤"))
    assert all(not s["located_reference"] for s in composite["basis"][0]["sources"])
    assert "报告编号 110" in composite["basis"][0]["teaching_setting"]

    dka = _basis("DKA-001", 2)
    glucose = next(i for s in dka["stages"] for i in s["items"] if i["item_id"] == "ex_glucose")
    assert {s["source_id"] for s in glucose["basis"][0]["sources"]} == {"src_dka_2024"}
    assert "src_dka_2024" not in {s["source_id"] for s in items["ex_glucose"]["basis"][0]["sources"]}


def test_candidate_items_stay_candidate_without_direct_textual_support():
    for case_id, item_id, reason in (
        ("APPY-001", "ex_us", "推荐 3.1"),
        ("CAP-001", "f_dyspnea", "四个问题"),
    ):
        data = _basis(case_id, 2)
        item = next(
            item for stage in data["stages"] for item in stage["items"]
            if item["item_id"] == item_id
        )
        assert item["status"] == "candidate_literature"
        assert item["missing_reason"] is None
        record = item["basis"][0]
        assert record["source_quality"] == "candidate_literature"
        assert reason in record["support"]
        assert record["teaching_setting"]


def test_cap_review_links_match_frozen_scores():
    report = json.loads((ROOT / "evaluation/reports/o3_compound_post_c5c50ce.json").read_text("utf-8"))
    cases = [row for row in report["runs"] if row["fact_id"] == "f_dyspnea" and row["case_id"] == "CAP-001"]
    grouped = {}
    for row in cases:
        grouped.setdefault(row["verdict"], []).append((row["index"], row["score_item"]["score"]))
    assert grouped["deviation_rubric_asked_no_credit"] == [(35, 0), (36, 0), (39, 0), (40, 0)]
    assert grouped["for_teaching_review"] == [(37, 0), (41, 0)]
    assert (38, 1) in grouped["as_rubric_text"] and (42, 1) in grouped["as_rubric_text"]
    data = _basis("CAP-001", 2)
    items = {item["item_id"]: item for stage in data["stages"] for item in stage["items"]}
    for name in ("f_dyspnea",):
        assert items[name]["status"] == "candidate_literature"
        assert {s["source_id"] for s in items[name]["basis"][0]["sources"]} == {
            "src_cap_ats_2025", "src_cap_ats_idsa_2019"
        }
    text = items["f_dyspnea"]["basis"][0]["teaching_setting"]
    for verdict in ("deviation_rubric_asked_no_credit", "for_teaching_review"):
        assert "、".join(str(index) for index, _ in grouped[verdict]) in text


def test_cap_v1_does_not_borrow_v2_verification_notes():
    old = _basis("CAP-001", 1)
    assert all(stage["status"] == "version_not_covered" for stage in old["stages"])
    for item_id in ("f_dyspnea", "ex_cxr", "ex_cbc", "ex_spo2"):
        item = next(
            item for stage in old["stages"] for item in stage["items"]
            if item["item_id"] == item_id
        )
        assert item["status"] == "version_not_covered"
        assert not item["basis"]


def test_cap_exam_item_does_not_borrow_foreign_located_entry(tmp_path):
    """把其他病例的 located 条目换绑到 CAP ex_cxr 须判不适用，不得借为已定位。"""

    def bind_foreign(manifest):
        manifest["case_versions"]["CAP-001"]["stages"]["检查选择"]["items"]["ex_cxr"] = [
            "sb_stroke_ct_head"
        ]

    data = build_score_basis(
        CaseStore(ROOT / "cases").get("CAP-001", 2),
        _manifest_copy(tmp_path, bind_foreign),
    )
    item = next(
        item for stage in data["stages"] for item in stage["items"]
        if item["item_id"] == "ex_cxr"
    )
    assert item["status"] == "missing"
    assert item["missing_reason"] == "依据条目声明不适用于当前病例"
    assert not item["basis"]
    siblings = {item["item_id"]: item["status"] for stage in data["stages"] for item in stage["items"]}
    assert siblings["ex_cbc"] == "source_located"
    assert siblings["ex_spo2"] == "source_located"
    assert siblings["antibiotics"] == "source_located" and siblings["oxygen_support"] == "candidate_literature"
    assert data["summary"]["items_with_specific_location"] == 3



def test_mixed_basis_item_and_missing_siblings_keep_partial_stage(tmp_path):
    def edit(manifest):
        items = manifest["case_versions"]["DKA-001"]["stages"]["检查选择"]["items"]
        items["ex_ketone"].append("sb_dka_exam")
        del items["ex_abg"], items["ex_glucose"]

    data = build_score_basis(CaseStore(ROOT / "cases").get("DKA-001", 2), _manifest_copy(tmp_path, edit))
    exam = next(stage for stage in data["stages"] if stage["stage"] == "检查选择")
    assert exam["status"] == "partial"
    assert data["summary"]["stages_with_specific_basis"] == 5


def test_old_version_does_not_borrow_newer_scoring_basis():
    for case_id in ("APPY-001", "STROKE-001", "CAP-001", "DKA-001"):
        old = _basis(case_id, 1)
        assert all(stage["status"] == "version_not_covered" for stage in old["stages"])
        assert all(
            item["status"] == "version_not_covered" and not item["basis"]
            for stage in old["stages"] for item in stage["items"]
        )

    apy_v2 = _basis("APPY-001", 2)
    assert apy_v2["summary"]["items_missing"] == 0
    assert [s["status"] for s in apy_v2["stages"]] == [
        "source_located", "partial", "candidate_literature", "candidate_literature", "candidate_literature"
    ]
    assert all(i["missing_reason"] is None for s in apy_v2["stages"] for i in s["items"])


def test_general_feedback_guidance_is_not_counted_as_clinical_basis(tmp_path):
    target = tmp_path / "knowledge"
    shutil.copytree(ROOT / "knowledge", target)
    manifest_path = target / "scoring_basis" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    stage = manifest["case_versions"]["STEMI-001"]["stages"]["病史采集"]
    stage["basis_ids"] = ["kb_feedback_principles"]
    stage["items"] = {
        item_id: ["kb_feedback_principles"] for item_id in stage["items"]
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

    data = build_score_basis(
        CaseStore(ROOT / "cases").get("STEMI-001", 3),
        KnowledgeStore(target),
    )
    history = next(stage for stage in data["stages"] if stage["stage"] == "病史采集")
    assert history["status"] == "generic_only"
    assert all(item["status"] == "generic_only" for item in history["items"])
    assert all(item["missing_reason"] is None for item in history["items"])
    assert data["summary"]["items_with_clinical_source"] == 7
    assert data["summary"]["items_with_specific_location"] == 0
    assert data["summary"]["items_missing"] == 3


def test_cap_dyspnea_and_appy_exam_have_teaching_settings_and_candidate_literature():
    for case_id, version, item_id in (
        ("APPY-001", 2, "ex_us"),
        ("CAP-001", 2, "f_dyspnea"),
    ):
        data = _basis(case_id, version)
        item = next(
            item for stage in data["stages"] for item in stage["items"]
            if item["item_id"] == item_id
        )
        record = item["basis"][0]
        assert record["source_quality"] == "candidate_literature"
        assert record["teaching_setting"]
        assert "项目" in record["teaching_setting"]
        assert record["sources"]


def test_appy_wses_full_supplement_is_visible_without_overstating_candidate_support():
    data = _basis("APPY-001", 2)
    items = {i["item_id"]: i for s in data["stages"] for i in s["items"]}
    for item_id in ("ex_us", "ureteral_stone", "gastroenteritis", "acute_appendicitis",
                    "surgical_consult", "fluids_antibiotics"):
        item = items[item_id]
        assert item["status"] == "candidate_literature"
        source, = item["basis"][0]["sources"]
        assert source["source_id"] == "src_appy_wses_2025"
        assert "Supplemental Online Content" in source["locator"]
        assert item["basis"][0]["teaching_setting"]
    assert "CT 不易取得" in items["ex_us"]["basis"][0]["support"]
    assert "未规定" in items["surgical_consult"]["basis"][0]["support"]
    assert data["summary"]["items_with_specific_location"] == 7
    assert data["summary"]["items_with_candidate_literature"] == 6


def test_pending_clinical_questions_remain_pending_not_reviewed():
    for case_id, version in LATEST.items():
        data = _basis(case_id, version)
        records = [
            record for stage in data["stages"] for item in stage["items"] for record in item["basis"]
        ]
        assert records
        assert all(record["review_status"] == "draft_unreviewed" for record in records)
        assert all(record["clinical_review_status"] == "pending" for record in records)
        assert all(
            "reviewed" not in record["clinical_review_status"].lower()
            for record in records
        )


def test_teacher_teaching_basis_endpoint_exposes_item_level_basis(tmp_path, monkeypatch):
    api = Api(tmp_path, monkeypatch)
    response = api.client.get(
        "/api/teacher/cases/APPY-001/versions/2/teaching-basis",
        headers=TEACHER,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    score_basis = body["score_basis"]
    assert score_basis["summary"]["stage_count"] == 5
    assert score_basis["summary"]["item_count"] == EXPECTED_ITEMS["APPY-001"]
    assert score_basis["summary"]["items_missing"] == 0
    item_ids = {
        item["item_id"]
        for stage in score_basis["stages"]
        for item in stage["items"]
    }
    assert {"f_pain_migration", "ex_us", "ureteral_stone", "acute_appendicitis", "surgical_consult"} <= item_ids
    assert body["score_basis"]["stages"][0]["items"][0]["basis"][0]["sources"][0]["locator"]
    history = {i["item_id"]: i["basis"][0] for i in score_basis["stages"][0]["items"]}
    assert len(history) == 5
    assert all(x["teaching_setting"] and all(s["located_reference"] for s in x["sources"]) for x in history.values())
    assert "诱因" in history["f_onset"]["support"]
    assert "食欲" in history["f_gi"]["support"]


def _manifest_copy(tmp_path, mutate) -> KnowledgeStore:
    target = tmp_path / "knowledge"
    shutil.copytree(ROOT / "knowledge", target)
    path = target / "scoring_basis" / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    mutate(manifest)
    path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return KnowledgeStore(target)


def test_unresolved_or_missing_source_is_not_counted_as_located(tmp_path):
    def remove_sources(manifest):
        for basis in manifest["basis"]:
            if basis["basis_id"] in {"sb_appy_exam", "sb_appy_cbc", "sb_appy_urine"}:
                basis["source_ids"] = []

    data = build_score_basis(
        CaseStore(ROOT / "cases").get("APPY-001", 2),
        _manifest_copy(tmp_path, remove_sources),
    )
    assert data["summary"]["items_with_specific_location"] == 5
    assert data["summary"]["items_with_candidate_literature"] == 5
    assert data["summary"]["items_missing"] == 3
    exam_stage = next(stage for stage in data["stages"] if stage["stage"] == "检查选择")
    assert exam_stage["status"] == "missing"
    assert all(item["status"] == "missing" for item in exam_stage["items"])
    assert all(item["missing_reason"] for item in exam_stage["items"])


def test_item_without_explicit_mapping_is_missing_and_stage_is_partial():
    source = CaseStore(ROOT / "cases").get("APPY-001", 2)
    extra = source.rubric[0].model_copy(update={
        "item_id": "f_unmapped_extra",
        "description": "未登记的新增评分项",
    })
    case = source.model_copy(update={"rubric": [*source.rubric, extra]})
    data = build_score_basis(case, KnowledgeStore(ROOT / "knowledge"))
    assert data["summary"]["item_count"] == 14
    assert data["summary"]["items_with_clinical_source"] == 13
    assert data["summary"]["items_missing"] == 1
    history = next(stage for stage in data["stages"] if stage["stage"] == "病史采集")
    assert history["status"] == "partial"
    missing = next(item for item in history["items"] if item["item_id"] == "f_unmapped_extra")
    assert missing["status"] == "missing"
    assert missing["missing_reason"] == "无显式评分项映射"


def test_existing_basis_for_another_case_is_not_borrowed(tmp_path):
    def wrong_case(manifest):
        history = manifest["case_versions"]["APPY-001"]["stages"]["病史采集"]
        history["basis_ids"] = ["kb_chest_pain_history"]
        history["items"] = {
            item_id: ["kb_chest_pain_history"] for item_id in history["items"]
        }

    data = build_score_basis(
        CaseStore(ROOT / "cases").get("APPY-001", 2),
        _manifest_copy(tmp_path, wrong_case),
    )
    assert data["summary"]["items_with_clinical_source"] == 8
    assert data["summary"]["items_missing"] == 5
    history = next(stage for stage in data["stages"] if stage["stage"] == "病史采集")
    assert history["status"] == "missing"
    assert all(item["status"] == "missing" for item in history["items"])


def test_candidate_basis_bound_to_a_foreign_case_is_not_counted(tmp_path):
    def wrong_candidate(manifest):
        items = manifest["case_versions"]["APPY-001"]["stages"]["病史采集"]["items"]
        items["f_fever"] = ["sb_stroke_history"]

    data = build_score_basis(
        CaseStore(ROOT / "cases").get("APPY-001", 2),
        _manifest_copy(tmp_path, wrong_candidate),
    )
    assert data["summary"]["items_with_clinical_source"] == 12
    assert data["summary"]["items_with_candidate_literature"] == 6
    assert data["summary"]["items_with_specific_location"] == 6
    assert data["summary"]["items_missing"] == 1
    fever = next(
        item for stage in data["stages"] for item in stage["items"]
        if item["item_id"] == "f_fever"
    )
    assert fever["status"] == "missing"
    assert fever["basis"] == []
    assert fever["missing_reason"] == "依据条目声明不适用于当前病例"


def test_unknown_source_quality_is_excluded_from_located_count(tmp_path):
    def unknown_quality(manifest):
        ids = manifest["case_versions"]["APPY-001"]["stages"]["病史采集"]["basis_ids"]
        for basis in manifest["basis"]:
            if basis["basis_id"] in ids:
                basis["source_quality"] = "unverified"

    data = build_score_basis(
        CaseStore(ROOT / "cases").get("APPY-001", 2),
        _manifest_copy(tmp_path, unknown_quality),
    )
    assert data["summary"]["items_with_specific_location"] == 2
    assert data["summary"]["items_with_candidate_literature"] == 6
    assert data["summary"]["items_with_clinical_source"] == 8
    assert data["summary"]["items_missing"] == 5
    history = next(stage for stage in data["stages"] if stage["stage"] == "病史采集")
    assert history["status"] == "missing"
    assert all(item["status"] == "missing" for item in history["items"])
    assert all(
        item["missing_reason"] == "来源质量未识别：unverified"
        for item in history["items"]
    )


def test_located_quality_requires_a_concrete_locator(tmp_path):
    def claim_located(manifest):
        for basis in manifest["basis"]:
            if basis["basis_id"] in {"sb_appy_exam", "sb_appy_cbc", "sb_appy_urine"}:
                basis["source_quality"] = "located"
                basis.pop("located_references", None)

    data = build_score_basis(
        CaseStore(ROOT / "cases").get("APPY-001", 2),
        _manifest_copy(tmp_path, claim_located),
    )
    assert data["summary"]["items_with_specific_location"] == 5
    exam_stage = next(stage for stage in data["stages"] if stage["stage"] == "检查选择")
    assert all(item["status"] == "missing" for item in exam_stage["items"])
    assert all(
        item["missing_reason"] == "来源声明已定位但缺少具体章节、表图或推荐条目"
        for item in exam_stage["items"]
    )


@pytest.mark.parametrize("scenario, expected", [
    ("empty_versions", "missing"), ("empty_stages", "missing"),
    ("null_locator", "missing"), ("unregistered_source", "missing"),
    ("missing_item", "missing"), ("complete_locator", "source_located"),
])
def test_candidate_requires_scope_and_located_sources(tmp_path, scenario, expected):
    def change(manifest):
        basis = next(b for b in manifest["basis"] if b["basis_id"] == "sb_appy_exam")
        basis["source_quality"] = "located"
        if scenario != "missing_item":
            basis["applies_to"]["item_id"] = "ex_us"
        if scenario == "empty_versions":
            basis["applies_to"]["versions"] = {}
        if scenario == "empty_stages":
            basis["applies_to"]["stages"] = []
        if scenario == "unregistered_source":
            basis["source_ids"].append("unregistered")
        basis["located_references"] = {
            sid: None if scenario == "null_locator" else "表 1（合成回归）"
            for sid in basis["source_ids"]
        }

    case = CaseStore(ROOT / "cases").get("APPY-001", 2)
    data = build_score_basis(case, _manifest_copy(tmp_path, change))
    exams = next(stage for stage in data["stages"] if stage["stage"] == "检查选择")
    assert {i["item_id"]: i["status"] for i in exams["items"]} == {
        "ex_us": expected, "ex_cbc": "source_located", "ex_urine": "source_located",
    }
    assert data["summary"]["items_with_specific_location"] == (8 if expected == "source_located" else 7)


def test_located_exam_cannot_be_reused_for_another_item_in_the_same_stage(tmp_path):
    def misbind(manifest):
        exams = manifest["case_versions"]["APPY-001"]["stages"]["检查选择"]["items"]
        exams["ex_us"] = exams["ex_cbc"]

    case = CaseStore(ROOT / "cases").get("APPY-001", 2)
    data = build_score_basis(case, _manifest_copy(tmp_path, misbind))
    items = {i["item_id"]: i for s in data["stages"] for i in s["items"]}
    assert items["ex_us"]["status"] == "missing" and not items["ex_us"]["basis"]
    assert "评分项" in items["ex_us"]["missing_reason"]
    assert items["ex_cbc"]["status"] == "source_located"
    assert data["summary"]["items_with_specific_location"] == 7
