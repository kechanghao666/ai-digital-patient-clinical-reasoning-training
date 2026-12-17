"""Student-facing case, event and examination projections."""
from __future__ import annotations

import re
from typing import Any

from . import exam_catalog
from .models import ActionKind, CaseDefinition, ExamState, SessionState
from .student_submissions import _safe_differential, _safe_treatment, safe_submissions


def _patient_profile(case: CaseDefinition) -> dict[str, Any]:
    """Age and sex already stated in the public target population; nothing hidden is derived."""
    match = re.search(r"(\d{1,3})岁(男|女)", case.target_population or "")
    return {"age": int(match.group(1)) if match else None, "sex": match.group(2) if match else None}


def safe_case(case: CaseDefinition) -> dict[str, Any]:
    return {
        "public_id": case.public_id,
        "version": case.version,
        "title": case.title,
        "specialty": case.specialty,
        "chief_complaint": case.chief_complaint,
        "review_status": case.review_status.value,
        "patient": _patient_profile(case),
    }


def safe_options(case: CaseDefinition, session_id: str = "") -> dict[str, Any]:
    """Fixed, case-configured choices for the student UI; no hidden or scoring data."""
    # The same hospital-wide catalogue for every case: the menu itself never hints at the answer.
    from .clinical_practice import current, seed
    choices = list(case.treatments)
    differentials = list(case.differential_options)
    if current(case) and session_id:
        choices.sort(key=lambda t: seed(case, session_id+t.treatment_id))
        differentials.sort(key=lambda d: seed(case, session_id+d.candidate_id))
    return {
        "exams": [
            {"exam_id": item["catalog_id"], "name": item["name"], "category": item["category"],
             "cost": item["cost"], "minutes": item["minutes"], "baseline": item["baseline"]}
            for item in exam_catalog.public_catalog(case)
        ],
        "treatments": [{"treatment_id": t.treatment_id, "name": t.name} for t in choices],
        "differentials": [
            {"candidate_id": o.candidate_id, "label": o.label} for o in differentials
        ],
    }


def safe_event(event, case: CaseDefinition | None = None, *, sealed: bool = False) -> dict[str, Any]:
    result = event.result if isinstance(event.result, dict) else {}
    public_result = {
        key: value
        for key, value in result.items()
        if key in {
            "answer", "demeanor", "submitted", "planned", "executed", "state",
            "clinical_state", "advanced_minutes", "clinical_updates",
        }
    }
    if event.action == ActionKind.ASK:
        adapter = result.get("adapter") or {}
        trace = adapter.get("trace") or {}
        if adapter.get("source") == "nexent" and trace.get("real_platform") and trace.get("nexent_request_id"):
            public_result["reply_source"] = "Nexent 选取事实"
        elif adapter.get("source") == "spark" and trace.get("real_platform") and trace.get("provider_request_id"):
            public_result["reply_source"] = "星火直连选取事实"
        elif adapter.get("source") == "simulator":
            public_result["reply_source"] = "本地模拟"
        elif adapter.get("source") == "local_no_candidates":
            public_result["reply_source"] = "本地应答"
    if sealed and event.action == ActionKind.ASK and result.get("review_question"):
        public_result["review_question"] = True
        if result.get("review_reason"):
            public_result["review_reason"] = result["review_reason"]
    if sealed and event.action == ActionKind.ASK and result.get("history_status") in {
        "重复取得", "已问，未取得新事实", "已完整取得", "已部分取得",
    }:
        public_result["history_status"] = result["history_status"]
    if "ready_exam_ids" in result:
        public_result["exam_results"] = _ready_exam_results(result, case) if case else []
    if event.action == ActionKind.SUBMIT_DIAGNOSIS:
        public_result["diagnosis"] = str(event.payload.get("diagnosis", ""))
    elif event.action == ActionKind.SUBMIT_DIFFERENTIAL:
        public_result["candidates"] = _safe_differential(event.payload.get("candidates", []))
    elif event.action in {ActionKind.PLAN_TREATMENT, ActionKind.EXECUTE_TREATMENT}:
        public_result["treatment"] = _safe_treatment(event.payload)
    return {
        "event_id": event.event_id,
        "request_id": event.request_id,
        "seq": event.seq,
        "action": event.action.value,
        "intent": event.intent,
        "result": public_result,
        "sim_time": event.sim_time,
        "state_after": {
            key: value
            for key, value in event.state_after.items()
            if key in {"workflow", "clinical_state", "sim_time_minutes"}
        },
    }


def _exam_name(case: CaseDefinition, exam_id: str) -> str:
    exam = next((e for e in case.exams if e.exam_id == exam_id), None)
    if exam is not None:
        return exam.standard_name
    entry = exam_catalog.find(exam_id)
    return entry.name if entry else "未命名检查"


def _exam_meta(case: CaseDefinition, exam_id: str) -> tuple[str, int, str | None]:
    """Category, cost and catalogue id for an order, matching the student catalogue by name or alias."""
    name = _exam_name(case, exam_id)
    entry = exam_catalog.find(exam_id) or exam_catalog.entry_for_name(name)
    return (entry.category, entry.cost, entry.catalog_id) if entry else ("其他", 100, None)


def _ready_exam_results(response: dict[str, Any], case: CaseDefinition) -> list[dict[str, Any]]:
    results = []
    for exam_id in response.get("ready_exam_ids", []):
        exam = next((e for e in case.exams if e.exam_id == exam_id), None)
        results.append({"name": _exam_name(case, exam_id),
                        "result": response.get("released_reports", {}).get(exam_id) or response.get("practice_report")
                        or (exam.result if exam is not None else exam_catalog.GENERIC_RESULT)})
    return results


def safe_action_response(response: dict[str, Any], case: CaseDefinition) -> dict[str, Any]:
    result = {
        key: value
        for key, value in response.items()
        if key in {
            "submitted", "planned", "executed", "state", "clinical_state",
            "advanced_minutes", "clinical_updates", "sealed", "seal_seq",
        }
    }
    if "ready_exam_ids" in response:
        result["exam_results"] = _ready_exam_results(response, case)
        result["ready_exam_names"] = [_exam_name(case, exam_id) for exam_id in response["ready_exam_ids"]]
    return result


def _order_classification(case: CaseDefinition, order, *, instant=False) -> str | None:
    if order.state == ExamState.NOT_CONFIGURED:
        return "not_provided"
    if order.state != ExamState.READY:
        return None
    result = (order.result or "").strip()
    exam = next((e for e in case.exams if e.exam_id == order.exam_id), None)
    if not exam:
        entry = exam_catalog.find(order.exam_id)
        if not entry or result in {"", exam_catalog.GENERIC_RESULT, exam_catalog.LEGACY_GENERIC_RESULT}:
            return "not_provided"
        if "需结合酸碱指标" in result or "未确认空腹状态" in result or result.startswith((
                "不适用", "尿 hCG 定性阳性", "指脉氧 98%", "未见明确盆腔占位", "未见胆道扩张")):
            return "undeterminable"
        from .clinical_practice import current, observations
        from .immersive import COMPANIONS, CORE, LINKED
        from .specialty_curriculum import has_course
        if has_course(case):
            companion = COMPANIONS.get(case.case_id) if case.version == 6 else None
            if companion and companion[:2] == (entry.name, result):
                return companion[2]
            phases = LINKED.get(case.case_id, {}).get(entry.name)
            if phases and result == phases[0]:
                if (case.case_id, entry.name) in {
                    ("SP-0402", "神经查体"), ("SP-0801", "功能评估"), ("SP-2301", "神经查体")
                }:
                    return "undeterminable"
                if (case.case_id, entry.name) in {
                    ("SP-0502", "血压评估"), ("SP-0502", "心电图"), ("SP-0503", "心电图"),
                    ("SP-0503", "血压评估"), ("SP-0405", "心电图"), ("SP-0709", "血气分析"),
                    ("DKA-001", "血压评估"), ("APPY-001", "心电图"),
                }:
                    return "normal"
        if (not case.source_case_id and case.case_id == "SP-0709" and entry.name == "血酮体或尿酮体"
                and result == exam_catalog.RELATED[case.case_id][entry.name]):
            return "normal"
        if (current(case) or (case.version == 6 and case.case_id in CORE and not case.source_case_id)) and result == observations(case, entry.name):
            return "normal"
        if "同龄参考范围" in result or (entry.name == "血常规" and result.startswith("白细胞 6.3×")):
            return "normal"
        return "normal" if result == exam_catalog.REFERENCE_REPORTS[entry.name] else "abnormal"
    if not instant:
        if result in {"正常", "正常范围", "未见明显异常"}:
            return "normal"
        if result in {"明显升高", "明显降低"} or result.endswith(("（偏低）", "（偏高）")):
            return "abnormal"
        return "undeterminable"
    if result in {"未见出血", "未见红细胞"}:
        return "undeterminable"
    if result == exam.negative_explicit:
        return "normal"
    # Match the sampled finding, not just the case ID. A necessary exclusion
    # test can be normal; a changed repeat must be interpreted on its own.
    if not case.source_case_id and exam.exam_id == "ex_focus" and result == {
        "SP-0603": "TSH及FT4在参考范围",
        "SP-5003": "未见子宫附件结构异常",
        "SP-5009": "三系细胞在参考范围",
    }.get(case.case_id):
        return "normal"
    if case.version == 6 and not case.source_case_id and case.case_id == "CAP-001" and exam.exam_id == "ex_spo2":
        return "abnormal"
    if case.case_id.startswith("SP-") and exam.exam_id == "ex_focus":
        return "abnormal"
    if result in {"II/III/aVF导联ST段抬高", "升高", "心房颤动", "阳性（强）", "代谢性酸中毒",
                  "白细胞及中性粒细胞比例升高", "白细胞及中性粒细胞升高", "右下肺斑片状浸润影",
                  "阑尾增粗并周围渗出"}:
        return "abnormal"
    if result in {"正常", "正常范围", "未见明显异常"}:
        return "normal"
    if result in {"明显升高", "明显降低"} or result.endswith(("（偏低）", "（偏高）")):
        return "abnormal"
    return "undeterminable"


# Display only. Never infer a diagnosis or grade an order from the interval.
_ADULT_RANGES = {
    ("白细胞", "×10⁹/L"): (4.5, 11), ("血小板", "×10⁹/L"): (150, 400),
    ("钾", "mmol/L"): (3.7, 5.2), ("钠", "mmol/L"): (135, 145),
    ("氯", "mmol/L"): (98, 107), ("肌酐", "μmol/L"): (70.72, 106.08),
    ("尿素", "mmol/L"): (2.14, 7.14),
    ("ALT", "U/L"): (4, 36), ("AST", "U/L"): (8, 33),
    ("总胆红素", "μmol/L"): (2, 21), ("白蛋白", "g/L"): (34, 54),
    ("纤维蛋白原", "g/L"): (2, 4), ("PaO₂", "mmHg"): (75, 100),
    ("PaCO₂", "mmHg"): (38, 42), ("HCO₃⁻", "mmol/L"): (22, 28),
    ("动脉血 pH", ""): (7.38, 7.42),
}
_MEASUREMENT = re.compile(
    r"(SpO₂|心率|脉率|血红蛋白|白细胞|血小板|中性粒细胞|血钾|钾|钠|氯|肌酐|尿素|静脉血乳酸|乳酸|CRP|"
    r"高敏肌钙蛋白 I|D-二聚体|血 β-羟丁酸|PaCO₂|PaO₂|HCO₃⁻|ALT|AST|总胆红素|白蛋白|PT|APTT|纤维蛋白原|指尖血糖|随机血糖|HbA1c|PCT|TSH|FT4|"
    r"总胆固醇|甘油三酯|LDL-C|血淀粉酶|脂肪酶|BNP|AFP|CEA|CA19-9)"
    r"为?\s*([0-9]+(?:\.[0-9]+)?)\s*(×10⁹/L|μmol/L|mmol/L|g/L|mg/L FEU|mg/L|ng/L|%|s|U/L|U/mL|pg/mL|ng/mL|mIU/L|pmol/L|mmHg|次/分)(.*)"
)


def report_rows(case, order):
    """Preserve free text and split only recognized analyte/value/unit triples."""
    if order.state != ExamState.READY or not order.result:
        return []
    if order.result.startswith("不适用"):
        return [{"label": "适用性", "value": order.result}]
    category = _exam_meta(case, order.exam_id)[0]
    if category == "影像" or _exam_name(case, order.exam_id).endswith(("超声", "造影", "MRI", "X线")):
        rows = [{"label": "检查方法", "value": _exam_name(case, order.exam_id)},
                {"label": "影像所见", "value": order.result}]
        if order.result == exam_catalog.REFERENCE_REPORTS.get(_exam_name(case, order.exam_id)):
            rows.append({"label": "影像印象", "value": "本次模拟检查范围内未见明确异常。"})
        return rows
    profile = _patient_profile(case)
    adult = (profile["age"] or 0) >= 18 and case.case_id not in {"SP-0502", "SP-0503", "SP-0602"}
    rows = []
    for value in order.result.split("，"):
        match = _MEASUREMENT.fullmatch(value)
        if not match and case.version in (4, 5, 6):
            match = _MEASUREMENT.fullmatch(re.sub(r"^(?:静息空气下 |静息 |复测 )(?=SpO₂)", "", value))
        urine = re.fullmatch(r"(比重|pH) ([0-9]+[.][0-9]+)", value)
        if urine and _exam_name(case, order.exam_id) == "尿常规":
            rows.append({"label": urine[1], "value": urine[2]})
            continue
        ph = re.fullmatch(r"动脉血 pH ([0-9]+[.][0-9]+)", value)
        if ph:
            name, number, unit, note = "动脉血 pH", ph[1], "", ""
        elif match:
            name, number, unit, note = match.groups()
        else:
            rows.append({"label": "所见", "value": value})
            continue
        name = "钾" if name == "血钾" else name
        if name == "SpO₂":
            rows.append({"label": value.partition("SpO₂")[0] + name, "value": number + unit + note})
            continue
        row = {"label": name, "value": (number + " " + unit).rstrip() + note}
        interval = _ADULT_RANGES.get((name, unit))
        if name == "血红蛋白" and unit == "g/L":
            interval = (130, 180) if profile["sex"] == "男" else (120, 160)
        if case.case_id in {"SP-25", "SP-5102"} and name in {"PaO₂", "血红蛋白"}:
            interval = None
        if adult and interval:
            low, high = interval
            row.update(reference=f"{low}–{high} {unit}".rstrip(),
                       flag="低" if float(number) < low else "高" if float(number) > high else "范围内")
        rows.append(row)
    return rows


def project_state(state: SessionState, case: CaseDefinition) -> dict[str, Any]:
    from .clinical_practice import communication
    immediate = {e.result.get("order_id") for e in state.events if "practice_report" in e.result}
    if state.practice_revision >= 2:
        immediate.update(o.order_id for o in state.orders if o.state == ExamState.READY)
    metas = [_exam_meta(case, order.exam_id) for order in state.orders]
    return {
        **({"communication": communication(state.events)} if state.sealed else {}),
        "exam_cost_total": sum(meta[1] for meta in metas),
        "session_id": state.session_id,
        "workflow": state.workflow.value,
        "clinical_state": state.clinical_state.value,
        "sim_time_minutes": state.sim_time_minutes,
        "case_notes": state.case_notes,
        "submissions": safe_submissions(state, case),
        "disclosed_fact_count": len(state.disclosed_fact_ids),
        "clinical_updates": list(state.clinical_updates),
        "latest_updates": next((e.result["clinical_updates"] for e in reversed(state.events)
                                if e.result.get("clinical_updates")), []),
        "orders": [
            {
                "state": order.state.value,
                "exam_name": _exam_name(case, order.exam_id),
                "category": meta[0],
                "cost": meta[1],
                "catalog_id": meta[2],
                **({"can_repeat": True} if exam_catalog.can_repeat(case, state, order) else {}),
                "ordered_sim_time": order.ordered_sim_time,
                "sample_sim_time": order.sample_sim_time,
                "return_sim_time": order.return_sim_time,
                "result": (exam_catalog.GENERIC_RESULT if order.result == exam_catalog.LEGACY_GENERIC_RESULT
                           and exam_catalog.find(order.exam_id) else order.result),
                **({"report_basis": "合成参考值" if order.result == exam_catalog.REFERENCE_REPORTS.get(_exam_name(case, order.exam_id))
                    else "模拟采样"} if order.order_id in immediate and order.state == ExamState.READY and state.practice_revision else {}),
                "classification": _order_classification(case, order, instant=order.order_id in immediate),
                **({"report_rows": report_rows(case, order)} if order.order_id in immediate else {}),
                "viewed": order.viewed,
            }
            for order, meta in zip(state.orders, metas)
        ],
        "events": [safe_event(event, case, sealed=state.sealed) for event in state.events],
        "sealed": state.sealed,
        "seal_seq": state.seal_seq,
        "seal_sim_time": state.seal_sim_time,
        "state_version": state.state_version,
    }
