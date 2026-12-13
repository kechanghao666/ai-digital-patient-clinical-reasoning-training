"""Targeted re-practice: find a *different* case that trains the same rubric capability.

A pair is only offered when there is explicit, checkable evidence that the other case trains the
same capability as the lost item — never because two cases merely share a subspecialty code.
Matching signals (all derived from case data, no manual registry to keep in sync):

* ``stage`` must be equal (same five-stage capability family).
* The rubric ``description`` wording must be identical (e.g. 「开立血常规」 vs 「开立血常规评估感染」
  differs, so it is NOT a pair), or — for history items — the fact ``field`` matches AND the
  case's own ``learning_goals`` contain a shared capability sentence.

Every offered pair carries the matching evidence (which item, which goal) so the UI and the
teacher can verify why it counts as the same capability. Items without a pair stay unpaired and
the UI must say so, rather than falling back to a same-case re-run.
"""
from __future__ import annotations

from typing import Any

from .adapters import diagnosis_leak_terms
from .models import ActionKind, CaseDefinition, ScoreSnapshot, SessionState
from .scoring import student_score_snapshot


def _case_summary(case: CaseDefinition) -> dict[str, Any]:
    return {
        "public_id": case.public_id,
        "version": case.version,
        "title": case.title,
        "chief_complaint": case.chief_complaint,
        "review_status": case.review_status.value,
    }


def _shared_goal(current: CaseDefinition, other: CaseDefinition) -> str | None:
    current_goals = {goal.strip() for goal in current.learning_goals}
    for goal in other.learning_goals:
        if goal.strip() and goal.strip() in current_goals:
            return goal.strip()
    return None


def find_practice_pair(current_case: CaseDefinition, lost_item_id: str,
                       candidates: list[CaseDefinition]) -> dict[str, Any] | None:
    """Find a different case that trains the same capability as one lost item.

    ``candidates`` are pre-filtered published and available cases from the caller;
    this function adds the *capability* evidence check and never relaxes it.
    """
    item = next((r for r in current_case.rubric if r.item_id == lost_item_id), None)
    if item is None or not item.description.strip():
        return None
    fact = next((f for f in current_case.facts if f.fact_id == lost_item_id), None)
    fallback = None
    for other in candidates:
        if other.case_id == current_case.case_id:
            continue
        other_item = next(
            (r for r in other.rubric if r.stage == item.stage and r.description == item.description),
            None,
        )
        protected = diagnosis_leak_terms(current_case) | diagnosis_leak_terms(other)
        if any(term in "".join(item.description.casefold().split()) for term in protected):
            continue
        if other_item is not None:
            return {
                **_case_summary(other),
                "matched_item": {
                    "item_id": other_item.item_id,
                    "stage": other_item.stage,
                    "description": other_item.description,
                    "max_score": other_item.weight,
                },
                "match_reason": "identical_rubric_item",
                "match_evidence": (
                    f"两病例量表存在同环节同名评分项「{item.description}」"
                    f"（{current_case.public_id} {item.item_id} ↔ {other.public_id} {other_item.item_id}）。"
                ),
            }
        if item.evidence_type == "ask_event" and fact is not None:
            other_fact = next(
                (f for f in other.facts if f.field == fact.field and any(r.item_id == f.fact_id and r.stage == item.stage for r in other.rubric)
                 and (f.fact_id == fact.fact_id or set(f.disclosure_triggers) & set(fact.disclosure_triggers))),
                None,
            )
            shared_goal = _shared_goal(current_case, other)
            if other_fact is not None and shared_goal is not None:
                other_item = next(
                    (r for r in other.rubric
                     if r.stage == item.stage and r.item_id == other_fact.fact_id),
                    None,
                )
                public_text = "".join((shared_goal + (other_item.description if other_item else "")).casefold().split())
                if other_item is not None and fallback is None and not any(term in public_text for term in protected):
                    fallback = {
                        **_case_summary(other),
                        "matched_item": {
                            "item_id": other_item.item_id,
                            "stage": other_item.stage,
                            "description": other_item.description,
                            "max_score": other_item.weight,
                        },
                        "match_reason": "same_history_domain_and_shared_goal",
                        "match_evidence": (
                            f"两病例同环节病史域「{fact.field}」各有对应评分项"
                            f"（{current_case.public_id} {item.item_id} ↔ {other.public_id} {other_item.item_id}），"
                            f"且病例学习目标同列「{shared_goal}」。"
                        ),
                    }
    return fallback


def comparison_rows(current_case: CaseDefinition, current_snapshot: ScoreSnapshot,
                    other_case: CaseDefinition, other_snapshot: ScoreSnapshot) -> dict[str, Any]:
    """Line up two sealed trainings item by item for the student's comparison view.

    Only items with identical (stage, description) are comparable; everything else is listed as
    not comparable so the page never implies a score where the rubrics differ. The wording comes
    from each case's own rubric (score snapshots do not carry it).
    """
    protected = diagnosis_leak_terms(current_case) | diagnosis_leak_terms(other_case)
    def wording(case, item):
        return next((r.description for r in case.rubric if r.item_id == item.item_id), None)

    def label(description, item):
        if description and not any(t in "".join(description.casefold().split()) for t in protected):
            return description
        return "检查合理性" if item.item_id == "exam_stewardship" else item.stage

    comparable, not_comparable = [], []
    used = set()
    for item in current_snapshot.items:
        desc = wording(current_case, item)
        matches = [other for other in other_snapshot.items if desc and other.stage == item.stage
                   and wording(other_case, other) == desc]
        unique = sum(row.stage == item.stage and wording(current_case, row) == desc for row in current_snapshot.items) == 1
        row = {"item_id": item.item_id, "stage": item.stage, "description": label(desc, item),
               "current_score": item.score, "current_max": item.max_score,
               "current_evidence": item.evidence_event_ids}
        if len(matches) == 1 and unique:
            other = matches[0]
            used.add(other.item_id)
            comparable.append({**row, "other_item_id": other.item_id, "other_score": other.score,
                               "other_max": other.max_score, "other_evidence": other.evidence_event_ids})
        else:
            not_comparable.append({**row, "reason": "无唯一对应的同名评分项，分值不可比"})
    for item in other_snapshot.items:
        if item.item_id not in used:
            not_comparable.append({"item_id": item.item_id, "side": "other", "stage": item.stage,
                                   "description": label(wording(other_case, item), item),
                                   "other_score": item.score, "other_max": item.max_score,
                                   "reason": "无唯一对应的同名评分项，分值不可比"})
    return {
        "current": {
            "case": _case_summary(current_case),
            "session_id": current_snapshot.session_id,
            "total": current_snapshot.total_score, "max": current_snapshot.max_score,
        },
        "other": {
            "case": _case_summary(other_case),
            "session_id": other_snapshot.session_id,
            "total": other_snapshot.total_score, "max": other_snapshot.max_score,
        },
        "comparable_items": comparable,
        "not_comparable_items": not_comparable,
        "notice": ("对照仅按两病例量表中同环节同名评分项计算；"
                   "其余项目因量表不同不可比，只列出不计分。"),
    }


def practice_recommendations(case: CaseDefinition, snapshot: ScoreSnapshot,
                             candidates: list[CaseDefinition]) -> dict[str, Any]:
    """Rank confirmed capability matches first, preserving loss order within each group."""
    snapshot = student_score_snapshot(snapshot, case)
    protected = diagnosis_leak_terms(case)
    lost = [item for item in snapshot.items if item.score < item.max_score]
    lost.sort(key=lambda i: (i.max_score - i.score), reverse=True)
    targets = []
    for item in lost:
        description = next(
            (r.description for r in case.rubric if r.item_id == item.item_id), item.stage)
        if any(term in "".join(description.casefold().split()) for term in protected):
            description = item.stage
        pair = find_practice_pair(case, item.item_id, candidates)
        targets.append({
            "item_id": item.item_id, "stage": item.stage, "description": description,
            "lost_points": item.max_score - item.score, "reason": item.reason,
            "pair": pair,
        })
    targets.sort(key=lambda target: target["pair"] is None)
    return {"targets": targets[:3],
            "notice": "配对病例必须有可核对的同能力依据（同名评分项或同病史域加共同学习目标）；"
                      "仅同科室不同病例不足以构成配对。无配对时显示缺口，不用同一病例重练冒充。"}


def practice_report(case: CaseDefinition, snapshot: ScoreSnapshot, state: SessionState, reviews: list[dict],
                    other_case: CaseDefinition, other_snapshot: ScoreSnapshot, other_state: SessionState,
                    other_reviews: list[dict]) -> dict[str, Any]:
    """Attach teacher decisions and evidence strictly from each training's sealed events."""
    result = comparison_rows(case, snapshot, other_case, other_snapshot)
    result["current"]["adjudication_revision"] = reviews[-1]["revision"] if reviews else 0
    result["other"]["adjudication_revision"] = other_reviews[-1]["revision"] if other_reviews else 0
    for key, state_, history in (("current", state, reviews), ("other", other_state, other_reviews)):
        result[key]["reviewed_total"] = history[-1]["snapshot"]["total_score"] if history else None
        scores = {r["item_id"]: r["score"] for r in history[-1]["snapshot"]["items"]} if history else {}
        events = {e.event_id: {"seq": e.seq, "action": e.action.value, "question": e.intent if e.action == ActionKind.ASK else None}
                  for e in state_.events[:state_.seal_seq]}
        for row in result["comparable_items"]:
            row[key + "_reviewed"] = scores.get(row["item_id" if key == "current" else "other_item_id"])
            row[key + "_evidence"] = [events[i] for i in row[key + "_evidence"] if i in events]
    result["notice"] += " 教师裁定版本分列；原始封存评分与证据不受对照影响。"
    return result
