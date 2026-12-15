"""Teacher-only review of sealed actions. Never infers a drug, outcome or score."""
from dataclasses import dataclass

from .models import ActionKind, CaseDefinition, SessionState


@dataclass(frozen=True)
class Pathway:
    action: str
    adjunct: str
    source: str
    url: str
    exception: str
    adjunct_only: str


PATHWAYS = {
    ("STEMI-001", 3): Pathway(
        "reperfusion_pathway", "aspirin", "NICE NG185 · 1.1.1–1.1.3",
        "https://www.nice.org.uk/guidance/NG185/chapter/recommendations",
        "确诊后应立即评估再灌注资格。路径启动不等于已再灌注；不适用时核查具体理由。",
        "阿司匹林的执行记录不能替代再灌注资格评估。"),
    ("APPY-001", 2): Pathway(
        "surgical_consult", "fluids_antibiotics", "WSES 2025 · 非手术治疗",
        "https://doi.org/10.1001/jamasurg.2025.6218",
        "部分单纯性阑尾炎患者可考虑抗生素方案。仅凭本例超声不能确认适用，核查分型、共同决策和随访条件。",
        "已执行含抗生素的组合处置，不能据此推定漏治或已经选择合适的非手术方案。"),
    ("STROKE-001", 2): Pathway(
        "stroke_pathway", "supportive_care", "NICE NG128 · 1.3、1.4",
        "https://www.nice.org.uk/guidance/NG128/chapter/recommendations",
        "通道启动不等于已溶栓，可与影像评估并行。溶栓前须排除颅内出血，排除出血本身不足以确认适用。",
        "支持治疗不能证明已完成再灌注评估。"),
    ("CAP-001", 2): Pathway(
        "antibiotics", "oxygen_support", "NICE NG250 · 1.5.1、1.5.3",
        "https://www.nice.org.uk/guidance/NG250/chapter/recommendations",
        "确诊后尽快启动抗生素。核对诊断依据与就诊场景；疑似脓毒症另走相应路径，不能仅按胸片回报顺序判错。",
        "吸氧和监测不能替代抗感染治疗。"),
    ("DKA-001", 2): Pathway(
        "fluids_insulin", "monitoring", "成人高血糖危象共识 2024 · Potassium",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC11272983/",
        "成人初始血钾低于 3.5 mmol/L 时应暂缓胰岛素，待纠正至高于 3.5 mmol/L。此条件不针对补液。"
        "本版无具体血钾值且为组合动作，不能判定胰岛素启动是否恰当。",
        "监测医嘱不代表已有血钾结果。"),
}


def review_pathway(state: SessionState, case: CaseDefinition) -> dict | None:
    path = PATHWAYS.get((state.case_id, state.case_version))
    if not path or not state.sealed or state.seal_seq is None:
        return None
    if (case.case_id, case.version) != (state.case_id, state.case_version):
        return None
    rule = next((r for r in case.rules if r.delay_anchor_exam and
                 path.action in r.delay_exclusion_treatments), None)
    names = {t.treatment_id: t.name for t in case.treatments}
    if not rule or not {path.action, path.adjunct} <= names.keys():
        return None
    exam = next(e for e in case.exams if e.exam_id == rule.delay_anchor_exam)
    events = state.events[:state.seal_seq]
    done = {}
    for event in events:
        if event.action == ActionKind.EXECUTE_TREATMENT and event.executed:
            done.setdefault(event.payload.get("treatment_id"), event)
    primary = done.get(path.action)
    adjunct = done.get(path.adjunct)
    ready = next((e for e in events if exam.exam_id in e.result.get("ready_exam_ids", [])), None)
    delay = next((e for e in events if e.rule_id == rule.rule_id), None)
    planned = next((e for e in events if e.action == ActionKind.PLAN_TREATMENT
                    and e.payload.get("treatment_id") == path.action), None)

    notes = []
    if primary:
        notes.append(f"已执行「{names[path.action]}」。")
        if not ready or ready.seq > primary.seq:
            notes.append(f"执行前没有「{exam.standard_name}」回报记录，需结合当时信息复核。")
    else:
        status = "仅有计划，未见执行" if planned else "未见执行"
        notes.append(f"「{names[path.action]}」{status}记录。")
        if adjunct:
            notes.append(path.adjunct_only)
    if delay:
        # Compare event order: a response may follow deterioration in the same simulated minute.
        if primary and primary.seq > delay.seq:
            notes.append("模拟延误后已补做处置，保留原延误记录，不能推断病情已恢复。")
        elif not primary:
            notes.append("触发模拟延误后，到封存时仍未见该处置执行记录。")
    milestones = [(ready, exam.standard_name + "回报"), (delay, "模拟处置延误"),
                  (planned, "计划：" + names[path.action]), (primary, names[path.action]),
                  (adjunct, names[path.adjunct])]
    evidence = [{"event_id": e.event_id, "seq": e.seq, "minute": e.sim_time, "label": label}
                for e, label in milestones if e]
    return {"item_id": path.action, "summary": "".join(notes), "exception": path.exception,
            "source": path.source, "url": path.url, "evidence": sorted(evidence, key=lambda x: x["seq"])}
