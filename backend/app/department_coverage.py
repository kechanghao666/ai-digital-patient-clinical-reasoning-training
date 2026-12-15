"""Read-only department / case coverage aggregation.

This module answers five separate questions with separate evidence:

* which reference departments are catalogued;
* which are enabled by the target institution;
* which have cases;
* which have a complete training record;
* which have completed medical review.

It never invents cases, medical reviews or hospital departments. The result is
derived from the controlled catalog, the institution enablement file, the case
store, the teaching-basis manifest and versioned evidence files.
"""
from __future__ import annotations

from collections import defaultdict
import json
from pathlib import Path
from typing import Any

from .case_store import CaseStore
from .department_catalog import (
    get_department_display_name,
    get_parent_department,
    get_subspecialty_display_name,
    map_legacy_specialty,
)
from .department_catalog_data import (
    DEPARTMENT_NAMES,
    EXCLUDED_LEVEL_2_ITEMS,
    EXCLUDED_LEVEL_2_KINDS,
    EXCLUDED_LEVEL_2_SOURCE_IDS,
    REFERENCE_CATALOG_SCOPE,
    REFERENCE_CATALOG_VERSION,
    REFERENCE_COUNT_RECONCILIATION,
    REFERENCE_SOURCES,
    SUBSPECIALTY_NAMES,
    UNRESOLVED_SOURCE_DETAILS,
)
from .department_config import DepartmentConfig
from .integration.knowledge import KnowledgeStore
from .models import CaseDefinition, ReviewStatus

ROOT = Path(__file__).resolve().parents[2]

# Versioned training evidence. A record is only marked complete when it covers the
# whole chain from history taking through sealed scoring and feedback. The engineering
# simulator files are not real Nexent or real-student evidence, and none of them is a
# medical review.
TRAINING_EVIDENCE: tuple[dict[str, Any], ...] = (
    {
        "case_id": "STEMI-001",
        "case_version": 3,
        "kind": "engineering_simulator",
        "evidence_path": "docs/evidence/2026-12-02-engineering-samples-12-final/SIM-01.json",
        "code_sha": "141c3c270fa1b8b1c4ac485f945e3e638e8db3a2",
        "scope": "本地 FastAPI TestClient + Nexent 模拟器正常路径：问诊、检查、病历、鉴别/诊断、处置、封存、评分、反馈",
        "limitations": "工程模拟器，不是真实 Nexent、真实学生、正式评测或医学审核。",
    },
    {
        "case_id": "APPY-001",
        "case_version": 2,
        "kind": "engineering_simulator",
        "evidence_path": "docs/evidence/2026-12-02-engineering-samples-12-final/SIM-02.json",
        "code_sha": "141c3c270fa1b8b1c4ac485f945e3e638e8db3a2",
        "scope": "本地 FastAPI TestClient + Nexent 模拟器正常路径：问诊、检查、病历、鉴别/诊断、处置、封存、评分、反馈",
        "limitations": "工程模拟器，不是真实 Nexent、真实学生、正式评测或医学审核。",
    },
    {
        "case_id": "STROKE-001",
        "case_version": 2,
        "kind": "engineering_simulator",
        "evidence_path": "docs/evidence/2026-12-02-engineering-samples-12-final/SIM-03.json",
        "code_sha": "141c3c270fa1b8b1c4ac485f945e3e638e8db3a2",
        "scope": "本地 FastAPI TestClient + Nexent 模拟器正常路径：问诊、检查、病历、鉴别/诊断、处置、封存、评分、反馈",
        "limitations": "工程模拟器，不是真实 Nexent、真实学生、正式评测或医学审核。",
    },
    {
        "case_id": "CAP-001",
        "case_version": 2,
        "kind": "engineering_simulator",
        "evidence_path": "docs/evidence/2026-12-02-engineering-samples-12-final/SIM-04.json",
        "code_sha": "141c3c270fa1b8b1c4ac485f945e3e638e8db3a2",
        "scope": "本地 FastAPI TestClient + Nexent 模拟器正常路径：问诊、检查、病历、鉴别/诊断、处置、封存、评分、反馈",
        "limitations": "工程模拟器，不是真实 Nexent、真实学生、正式评测或医学审核。",
    },
    {
        "case_id": "DKA-001",
        "case_version": 2,
        "kind": "engineering_simulator",
        "evidence_path": "docs/evidence/2026-12-02-engineering-samples-12-final/SIM-05.json",
        "code_sha": "141c3c270fa1b8b1c4ac485f945e3e638e8db3a2",
        "scope": "本地 FastAPI TestClient + Nexent 模拟器正常路径：问诊、检查、病历、鉴别/诊断、处置、封存、评分、反馈",
        "limitations": "工程模拟器，不是真实 Nexent、真实学生、正式评测或医学审核。",
    },
    {
        "case_id": "STEMI-001",
        "case_version": 3,
        "kind": "real_platform_http",
        "evidence_path": "docs/evidence/2026-12-08-patient-latency/full-five.json",
        "code_sha": None,
        "scope": "真实 Nexent HTTP 全流程：问诊、检查、病历、处置、诊断、封存、评分、反馈均返回 200",
        "limitations": "演示学生身份、合成病例、临时训练库；反馈待教师复核，不是正式课堂或医学审核。",
    },
    {
        "case_id": "APPY-001",
        "case_version": 2,
        "kind": "real_platform_http",
        "evidence_path": "docs/evidence/2026-12-08-patient-latency/full-five.json",
        "code_sha": None,
        "scope": "真实 Nexent HTTP 全流程：问诊、检查、病历、处置、诊断、封存、评分、反馈均返回 200",
        "limitations": "演示学生身份、合成病例、临时训练库；反馈待教师复核，不是正式课堂或医学审核。",
    },
    {
        "case_id": "STROKE-001",
        "case_version": 2,
        "kind": "real_platform_http",
        "evidence_path": "docs/evidence/2026-12-08-patient-latency/full-five.json",
        "code_sha": None,
        "scope": "真实 Nexent HTTP 全流程；本文件在反馈步骤返回 HTTP 502，故该文件单独不计为完整",
        "limitations": "失败保留；同一病例的重试证据见 case003-feedback-retry.json。",
    },
    {
        "case_id": "STROKE-001",
        "case_version": 2,
        "kind": "real_platform_http_retry",

        "evidence_path": "docs/evidence/2026-12-08-patient-latency/case003-feedback-retry.json",
        "code_sha": None,
        "scope": "同一病例新开训练重试：问诊、检查、病历、处置、诊断、封存、评分、反馈均返回 200",
        "limitations": "重试成功记录；仍为演示身份和临时训练库，不是正式验收。",
    },
    {
        "case_id": "CAP-001",
        "case_version": 2,
        "kind": "real_platform_http",
        "evidence_path": "docs/evidence/2026-12-08-patient-latency/full-five.json",
        "code_sha": None,
        "scope": "真实 Nexent HTTP 全流程：问诊、检查、病历、处置、诊断、封存、评分、反馈均返回 200",
        "limitations": "演示学生身份、合成病例、临时训练库；反馈待教师复核，不是正式课堂或医学审核。",
    },
    {
        "case_id": "DKA-001",
        "case_version": 2,
        "kind": "real_platform_http",
        "evidence_path": "docs/evidence/2026-12-08-patient-latency/full-five.json",
        "code_sha": None,
        "scope": "真实 Nexent HTTP 全流程：问诊、检查、病历、处置、诊断、封存、评分、反馈均返回 200",
        "limitations": "演示学生身份、合成病例、临时训练库；反馈待教师复核，不是正式课堂或医学审核。",
    },
)

STATUS_DEFINITIONS = {
    "catalogued": "在受控参考目录中有编码、名称和层级，可追溯到来源文档。",
    "enabled": "目标院校的 department-catalog.json 明确启用；未配置时为待确认，不推定启用。",
    "has_cases": "存在至少一个病例版本按科室/亚专科分类；按 case_id 去重，不按版本重复计数。",
    "full_training_evidence": "存在覆盖问诊、检查、病历、鉴别/诊断、处置、封存、评分、反馈的版本化训练记录；证据须核对病例、版本和成功结果。",
    "medical_review": "病例版本 review_status=published 且绑定 reviewer/review_date 与审核账号、资质；仅文字审核人和日期只算“已发布，审核凭证待核”。",
}

REVIEW_STATUS_LABELS = {
    "draft": "草稿",
    "validated": "结构校验通过",
    "under_review": "待审核",
    "published": "已发布",
}


def _enabled_state(config: DepartmentConfig, enabled: bool) -> str:
    if not config.configured:
        return "unconfirmed"
    return "enabled" if enabled else "disabled"


def _department_path(department_code: str | None, subspecialty_code: str | None) -> str:
    if department_code and subspecialty_code:
        return (
            f"{get_department_display_name(department_code)}/"
            f"{get_subspecialty_display_name(subspecialty_code)}"
            f"（{department_code}/{subspecialty_code}）"
        )
    if department_code:
        return f"{get_department_display_name(department_code)}（{department_code}）"
    return "未映射（待教师确认）"


def _classification(case: CaseDefinition) -> tuple[str | None, str | None, str]:
    if case.department_code or case.subspecialty_code:
        department_code = case.department_code
        subspecialty_code = case.subspecialty_code
        source = "case_fields"
    else:
        department_code, subspecialty_code = map_legacy_specialty(case.specialty)
        source = "legacy_specialty_mapping" if (department_code or subspecialty_code) else "unmapped"
    if subspecialty_code and not department_code:
        department_code = get_parent_department(subspecialty_code)
    return department_code, subspecialty_code, source


def _evidence_path(item: dict[str, Any]) -> Path:
    path = Path(item["evidence_path"])
    return path if path.is_absolute() else ROOT / path


def _request_action(request: dict[str, Any]) -> Any:
    payload = request.get("input")
    return payload.get("action") if isinstance(payload, dict) else None


def _request_payload(request: dict[str, Any]) -> dict[str, Any]:
    payload = request.get("input")
    value = payload.get("payload") if isinstance(payload, dict) else {}
    return value if isinstance(value, dict) else {}


def _request_output(request: dict[str, Any]) -> dict[str, Any]:
    output = request.get("output")
    return output if isinstance(output, dict) else {}


def _response(request: dict[str, Any]) -> dict[str, Any]:
    output = _request_output(request)
    response = output.get("response")
    return response if isinstance(response, dict) else {}


def _engineering_evidence_result(data: Any, case: CaseDefinition) -> tuple[bool, list[str]]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return False, ["证据不是 JSON 对象"]
    if data.get("kind") not in ("engineering_only", "engineering_simulator"):
        errors.append("证据类型不是工程样本")
    if data.get("complete") is not True or data.get("engineering_pass") is not True:
        errors.append("证据未标记 complete/engineering_pass")
    if data.get("public_id") != case.public_id:
        errors.append("证据公开病例 ID 与病例不一致")
    versions = data.get("versions")
    if not isinstance(versions, dict):
        errors.append("证据缺少 versions")
    elif versions.get("case_id") != case.case_id or versions.get("case_version") != case.version:
        errors.append("证据病例编号或版本与病例不一致")
    requests = data.get("requests")
    if not isinstance(requests, list) or not requests:
        errors.append("证据缺少请求记录")
        return False, errors

    records = [request for request in requests if isinstance(request, dict)]
    if len(records) != len(requests):
        errors.append("证据存在格式损坏的请求记录")
    start = _request_output(records[0]).get("case") if records else None
    if not isinstance(start, dict) or (start.get("public_id"), start.get("version")) != (case.public_id, case.version):
        errors.append("起始请求的病例或版本不匹配")
    statuses = [request.get("status") for request in records]
    if any(status != 200 for status in statuses):
        errors.append("证据存在失败或缺失的请求状态")
    urls = [str(request.get("url", "")).split("?", 1)[0] for request in records]
    for suffix in ("/seal", "/score", "/feedback"):
        if not any(url.endswith(suffix) for url in urls):
            errors.append(f"证据缺少 {suffix} 成功记录")

    asks = [
        request for request in records
        if str(request.get("url", "")).split("?", 1)[0].endswith("/ask")
        and isinstance(_request_output(request).get("answer"), str)
        and _request_output(request).get("answer").strip()
    ]
    ordered_exams: list[str] = []
    has_exam_result = False
    has_notes = False
    has_differential = False
    has_diagnosis = False
    has_treatment = False
    for request in records:
        action = _request_action(request)
        url = str(request.get("url", "")).split("?", 1)[0]
        response = _response(request)
        if action == "order_exam":
            exam_id = _request_payload(request).get("exam_id")
            if isinstance(exam_id, str) and exam_id:
                ordered_exams.append(exam_id)
        if action == "wait" and isinstance(response.get("exam_results"), list) and response["exam_results"]:
            has_exam_result = True
        if action == "update_notes" and (
            response.get("submitted") is True
            or isinstance(_request_output(request).get("state"), dict)
            and bool(_request_output(request)["state"].get("case_notes"))
        ):
            has_notes = True
        differential_input = request.get("input")
        differential_candidates = (
            differential_input.get("candidates")
            if isinstance(differential_input, dict) else None
        )
        if differential_candidates is None:
            differential_candidates = _request_payload(request).get("candidates")
        if url.endswith("/differential") and isinstance(differential_candidates, list) \
                and differential_candidates and response.get("submitted") is True:
            has_differential = True
        if action == "submit_diagnosis" and response.get("submitted") is True:
            has_diagnosis = True
        if action == "execute_treatment" and response.get("executed") is True:
            has_treatment = True
    if not asks:
        errors.append("证据缺少有效的问诊记录")
    expected_exams = {exam.exam_id for exam in case.exams}
    if set(ordered_exams) != expected_exams:
        errors.append("证据开单检查与本病例定义不一致或缺失")
    if not has_exam_result:
        errors.append("证据缺少检查回报")
    if not has_notes:
        errors.append("证据缺少病历保存记录")
    if not has_differential:
        errors.append("证据缺少有效鉴别诊断记录")
    if not has_diagnosis:
        errors.append("证据缺少诊断提交记录")
    if not has_treatment:
        errors.append("证据缺少处置执行记录")

    checks = data.get("checks")
    required_checks = {
        "病历保存并重新读取一致",
        "现有量表各项均命中",
        "现有量表总分匹配",
        "五环节评分存在",
        "反馈生成后可重新读取",
        "五环节反馈完整",
    }
    if not isinstance(checks, list) or not checks:
        errors.append("证据缺少检查结果")
    else:
        check_names = {
            check.get("name") for check in checks
            if isinstance(check, dict) and isinstance(check.get("name"), str) and check.get("passed") is True
        }
        if any(not isinstance(check, dict) or not isinstance(check.get("name"), str)
               or check.get("passed") is not True for check in checks):
            errors.append("证据存在未通过的检查")
        missing_checks = required_checks - check_names
        if missing_checks:
            errors.append("证据缺少关键检查项：" + "、".join(sorted(missing_checks)))
    return not errors, errors


def _platform_evidence_result(data: Any, case: CaseDefinition) -> tuple[bool, list[str]]:
    if not isinstance(data, list):
        return False, ["平台证据不是记录数组"]
    matched = [
        row for row in data
        if isinstance(row, dict)
        and row.get("case") == case.public_id
        and row.get("version") == case.version
    ]
    if len(matched) != 1:
        return False, ["平台证据未找到唯一的病例版本记录"]
    row = matched[0]
    errors: list[str] = []
    if row.get("ok") is not True:
        errors.append("平台证据标记 ok=false")
    if row.get("answer_saved") is not True:
        errors.append("平台证据未确认回答已保存")
    returned_exams = row.get("returned_exams")
    if type(returned_exams) is not int or returned_exams < len(case.exams):
        errors.append("平台证据检查回报数量不足")
    feedback_items = row.get("feedback_items")
    if type(feedback_items) is not int or feedback_items < 5:
        errors.append("平台证据五环节反馈项不完整")
    feedback_stages = row.get("feedback_stages")
    required_stages = {"病史采集", "检查选择", "鉴别诊断", "诊断", "治疗"}
    if (not isinstance(feedback_stages, list)
            or not all(isinstance(stage, str) for stage in feedback_stages)
            or set(feedback_stages) != required_stages):
        errors.append("平台证据五环节反馈覆盖面不完整")
    steps = row.get("steps")
    if not isinstance(steps, list) or not steps:
        errors.append("平台证据缺少步骤")
    else:
        names: set[str] = set()
        for step in steps:
            if not isinstance(step, (list, tuple)) or len(step) < 2:
                errors.append("平台步骤格式无效")
                continue
            name, status = step[0], step[1]
            if not isinstance(name, str) or not name:
                errors.append("平台步骤名称无效")
                continue
            names.add(name)
            if status != 200:
                errors.append("平台证据存在失败步骤")
        required = {
            "start", "ask", "results", "note", "diagnosis",
            "seal", "score", "feedback", "saved_feedback",
        }
        missing = required - names
        if missing:
            errors.append("平台证据缺少步骤：" + "、".join(sorted(missing)))
        if case.treatments and not any(t.treatment_id in names for t in case.treatments):
            errors.append("平台证据缺少本病例处置步骤")
        missing_exams = {exam.exam_id for exam in case.exams} - names
        if missing_exams:
            errors.append("平台证据缺少本病例检查：" + "、".join(sorted(missing_exams)))
    return not errors, errors


def _training_evidence_for(case: CaseDefinition, version: int) -> list[dict[str, Any]]:
    result = []
    for item in TRAINING_EVIDENCE:
        if item["case_id"] != case.case_id or item["case_version"] != version:
            continue
        record = dict(item)
        path = _evidence_path(item)
        record["exists"] = path.is_file()
        errors: list[str] = []
        complete = False
        if not record["exists"]:
            errors.append("证据文件不存在")
        else:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                errors.append("证据文件不可读取或不是有效 JSON")
            else:
                if item["kind"] == "engineering_simulator":
                    complete, detail_errors = _engineering_evidence_result(data, case)
                elif item["kind"].startswith("real_platform_http"):
                    complete, detail_errors = _platform_evidence_result(data, case)
                else:
                    detail_errors = ["未知的证据类型"]
                errors.extend(detail_errors)
        record["complete"] = bool(complete and not errors)
        record["validation_errors"] = errors
        result.append(record)
    return result


def _version_detail(
    case: CaseDefinition,
    knowledge: KnowledgeStore,
    stop: dict[str, Any] | None,
) -> dict[str, Any]:
    department_code, subspecialty_code, classification_source = _classification(case)
    evidence = _training_evidence_for(case, case.version)
    coverage = knowledge.coverage(case.case_id, case.version)
    clinical = [
        entry for entry in knowledge.coverage_details(case.case_id, case.version)
        if entry["kind"] == "clinical"
    ]
    published = case.review_status == ReviewStatus.PUBLISHED
    credential_complete = bool(
        published
        and case.reviewer
        and case.review_date
        and case.reviewer_account_id
        and case.reviewer_qualification_id
    )
    short_label = REVIEW_STATUS_LABELS.get(case.review_status.value, case.review_status.value)
    if published:
        review_status_label = (
            "已发布，医学审核凭证齐备" if credential_complete else "已发布，审核凭证待核"
        )
    else:
        review_status_label = short_label
    return {
        "version": case.version,
        "department_code": department_code,
        "subspecialty_code": subspecialty_code,
        "department_path": _department_path(department_code, subspecialty_code),
        "classification_source": classification_source,
        "review_status": case.review_status.value,
        "review_status_short_label": short_label,
        "review_status_label": review_status_label,
        "medical_review_status_label": review_status_label if published else "未发布",
        "published": published,
        "reviewer": case.reviewer,
        "review_date": case.review_date,
        "reviewer_account_id": case.reviewer_account_id,
        "reviewer_qualification_id": case.reviewer_qualification_id,
        "medical_review_credential_complete": credential_complete,
        "medical_review_completed": credential_complete,
        "training_stopped": stop is not None,
        "stop_reason": stop.get("reason") if stop else None,
        "training_evidence": evidence,
        "full_training_evidence": any(item["complete"] for item in evidence),
        "clinical_basis": {
            "library_status": knowledge.status,
            "clinical_entry_count": len(clinical),
            "covered_stages": [
                stage for stage, ids in coverage["clinical_by_stage"].items() if ids
            ],
            "missing_clinical_stages": coverage["missing_clinical_stages"],
            "basis_ids": [entry["basis_id"] for entry in clinical],
            "notice": coverage["notice"],
        },
    }


def build_department_coverage(
    store: CaseStore,
    config: DepartmentConfig,
    knowledge: KnowledgeStore,
    training_stops: dict[tuple[str, int], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a traceable, read-only coverage view.

    ``training_stops`` comes from the existing case-training store; it only marks
    versions that refuse new training and never changes historical evidence.
    """
    stops = training_stops or {}
    versions: list[CaseDefinition] = [
        store.get(item["case_id"], item["version"]) for item in store.list_all()
    ]
    grouped: dict[str, list[CaseDefinition]] = defaultdict(list)
    for case in versions:
        grouped[case.case_id].append(case)

    case_summaries: list[dict[str, Any]] = []
    for case_id, case_versions in sorted(
        grouped.items(), key=lambda item: min(case.public_id for case in item[1])
    ):
        ordered = sorted(case_versions, key=lambda case: case.version)
        latest = ordered[-1]
        details = [
            _version_detail(case, knowledge, stops.get((case.case_id, case.version)))
            for case in ordered
        ]
        latest_detail = details[-1]
        summary = {
            "public_id": latest.public_id,
            "case_id": case_id,
            "specialty": latest.specialty,
            "department_code": latest_detail["department_code"],
            "subspecialty_code": latest_detail["subspecialty_code"],
            "department_path": latest_detail["department_path"],
            "classification_source": latest_detail["classification_source"],
            "chief_complaint": latest.chief_complaint,
            "learning_goals": list(latest.learning_goals),
            "training_capabilities": {
                "learning_goals": list(latest.learning_goals),
                "rubric_stages": sorted({item.stage for item in latest.rubric}),
                "rubric_item_count": len(latest.rubric),
            },
            "difficulty": None,
            "difficulty_status": "未定义（病例无 difficulty 字段；待教学/临床定义）",
            "latest_version": latest.version,
            "versions": [case.version for case in ordered],
            "version_count": len(ordered),
            "latest": latest_detail,
            "versions_detail": details,
            "has_full_training_evidence": any(
                item["full_training_evidence"] for item in details
            ),
            "latest_full_training_evidence": latest_detail["full_training_evidence"],
            "historical_full_training_evidence": any(
                item["full_training_evidence"] for item in details[:-1]
            ),
            "has_medical_review": any(
                item["medical_review_completed"] for item in details
            ),
            "latest_medical_review_completed": latest_detail["medical_review_completed"],
            "historical_medical_review": any(
                item["medical_review_completed"] for item in details[:-1]
            ),
        }
        case_summaries.append(summary)

    departments: dict[str, dict[str, Any]] = {}
    for code, name in DEPARTMENT_NAMES.items():
        departments[code] = {
            "code": code,
            "name": name,
            "level": 1,
            "catalog_status": "selectable",
            "enabled": code in config.enabled_departments,
            "enabled_state": _enabled_state(config, code in config.enabled_departments),
            "case_ids": set(),
            "version_count": 0,
            "full_training_case_ids": set(),
            "full_training_versions": set(),
            "reviewed_case_ids": set(),
            "reviewed_versions": set(),
            "subspecialties": [],
        }
    for code, name in SUBSPECIALTY_NAMES.items():
        parent = get_parent_department(code)
        if parent is None:
            continue
        departments[parent]["subspecialties"].append({
            "code": code,
            "name": name,
            "level": 2,
            "catalog_status": "selectable",
            "enabled": code in config.enabled_subspecialties,
            "enabled_state": _enabled_state(config, code in config.enabled_subspecialties),
            "case_ids": set(),
            "version_count": 0,
            "full_training_case_ids": set(),
            "full_training_versions": set(),
            "reviewed_case_ids": set(),
            "reviewed_versions": set(),
        })

    def add_version_to_node(node: dict[str, Any], summary: dict[str, Any], detail: dict[str, Any]) -> None:
        node["case_ids"].add(summary["case_id"])
        node["version_count"] += 1
        version_key = (summary["case_id"], detail["version"])
        if detail["full_training_evidence"]:
            node["full_training_case_ids"].add(summary["case_id"])
            node["full_training_versions"].add(version_key)
        if detail["medical_review_completed"]:
            node["reviewed_case_ids"].add(summary["case_id"])
            node["reviewed_versions"].add(version_key)

    for summary in case_summaries:
        for detail in summary["versions_detail"]:
            department_code = detail["department_code"]
            if department_code in departments:
                add_version_to_node(departments[department_code], summary, detail)
            subspecialty_code = detail["subspecialty_code"]
            if department_code in departments and subspecialty_code:
                for child in departments[department_code]["subspecialties"]:
                    if child["code"] == subspecialty_code:
                        add_version_to_node(child, summary, detail)
                        break

    def summarize_node(node: dict[str, Any]) -> dict[str, Any]:
        case_ids = sorted(node["case_ids"])
        node["case_ids"] = case_ids
        node["case_count"] = len(case_ids)
        node["has_cases"] = bool(case_ids)
        node["has_full_training_evidence"] = bool(node["full_training_case_ids"])
        node["has_medical_review"] = bool(node["reviewed_case_ids"])
        node["construction_priority"] = ("暂未启用" if not node["enabled"] else "优先建例" if not case_ids
                                         else "补训练验证" if not node["has_full_training_evidence"] else "扩充配对病例")
        node["organization"] = config.organization.get(node["code"], {})
        node["full_training_versions"] = [
            {"case_id": case_id, "version": version}
            for case_id, version in sorted(node["full_training_versions"])
        ]
        node["reviewed_versions"] = [
            {"case_id": case_id, "version": version}
            for case_id, version in sorted(node["reviewed_versions"])
        ]
        node.pop("full_training_case_ids")
        node.pop("reviewed_case_ids")
        return node

    for department in departments.values():
        department["subspecialties"] = [
            summarize_node(child)
            for child in sorted(department["subspecialties"], key=lambda child: child["code"])
        ]
        summarize_node(department)

    department_codes: set[str] = set()
    paths: set[tuple[str, str | None]] = set()
    for summary in case_summaries:
        for detail in summary["versions_detail"]:
            if detail["department_code"]:
                department_codes.add(detail["department_code"])
                paths.add((detail["department_code"], detail["subspecialty_code"]))
    selectable_paths = {
        (get_parent_department(code), code) for code in SUBSPECIALTY_NAMES
    }
    coded_rows_verified = len(SUBSPECIALTY_NAMES) + len(EXCLUDED_LEVEL_2_ITEMS)
    candidate_unresolved = len(UNRESOLVED_SOURCE_DETAILS)
    public_total = REFERENCE_COUNT_RECONCILIATION["public_reported_level_2"]
    totals = {
        "level_1_selectable": len(DEPARTMENT_NAMES),
        "level_2_selectable": len(SUBSPECIALTY_NAMES),
        "level_2_reference_only": len(EXCLUDED_LEVEL_2_ITEMS),
        "level_2_unresolved": len(UNRESOLVED_SOURCE_DETAILS),
        "level_2_public_reported": public_total,
        "coded_rows_verified": coded_rows_verified,
        "candidate_unresolved": candidate_unresolved,
        "arithmetic_total": coded_rows_verified + candidate_unresolved,
        "arithmetic_matches_public_total": coded_rows_verified + candidate_unresolved == public_total,
        "official_item_confirmation": False,
        "cases_unique": len(case_summaries),
        "case_versions": sum(summary["version_count"] for summary in case_summaries),
        "departments_with_cases": len(department_codes),
        "subspecialty_paths_with_cases": len(paths),
        "cases_with_full_training_evidence": sum(
            summary["has_full_training_evidence"] for summary in case_summaries
        ),
        "cases_with_latest_full_training_evidence": sum(
            summary["latest_full_training_evidence"] for summary in case_summaries
        ),
        "cases_with_medical_review": sum(
            summary["latest_medical_review_completed"] for summary in case_summaries
        ),
        "versions_with_full_training_evidence": sum(
            detail["full_training_evidence"]
            for summary in case_summaries for detail in summary["versions_detail"]
        ),
        "versions_with_medical_review": sum(
            detail["medical_review_completed"]
            for summary in case_summaries for detail in summary["versions_detail"]
        ),
        "selectable_level_1_without_cases": len(DEPARTMENT_NAMES) - len(department_codes),
        "selectable_level_2_without_cases": len(selectable_paths - paths),
    }

    reference_only = [
        {
            "code": code,
            "name": name,
            "parent_code": code.split(".", 1)[0],
            "level": 2,
            "catalog_status": "reference_only",
            "kind": EXCLUDED_LEVEL_2_KINDS[code],
            "source_ids": [EXCLUDED_LEVEL_2_SOURCE_IDS[code]],
            "disposition": "国家参考目录中存在，但按教学口径不作为可选专科",
        }
        for code, name in EXCLUDED_LEVEL_2_ITEMS.items()
    ]

    unresolved = [
        {**item, "catalog_status": "unresolved", "selectable": False,
         "local_registration_code": {"小儿血液病专业": "07.07", "美容外科": "14.01", "美容牙科": "14.02",
                                     "美容皮肤科": "14.03", "美容中医科": "14.04"}.get(item["name"]),
         "local_registration_source": "https://xzspj.sjz.gov.cn/columns/82dab922-bb4f-4f11-a919-4ccf0f650e6a/202510/30/d4036ba0-5359-4f46-b77d-ab59d497fd89.html"}
        for item in UNRESOLVED_SOURCE_DETAILS
    ]

    return {
        "catalog_version": REFERENCE_CATALOG_VERSION,
        "scope": REFERENCE_CATALOG_SCOPE,
        "source_documents": REFERENCE_SOURCES,
        "status_definitions": STATUS_DEFINITIONS,
        "institution": {
            "configured": config.configured,
            "status": (
                "待目标医院确认（未配置 department-catalog.json，全部参考项默认不启用）"
                if not config.configured
                else "已配置院校启用清单"
            ),
            "enabled_departments": sorted(config.enabled_departments),
            "enabled_subspecialties": sorted(config.enabled_subspecialties),
            "updated_by": config.updated_by,
            "updated_at": config.updated_at,
            "notice": "参考目录不等于目标医院实际开设科室；未取得医院书面清单前不代填。",
        },
        "reference_reconciliation": REFERENCE_COUNT_RECONCILIATION,
        "totals": totals,
        "departments": [
            departments[code] for code in sorted(departments)
        ],
        "reference_only": reference_only,
        "unresolved": unresolved,
        "cases": case_summaries,
    }