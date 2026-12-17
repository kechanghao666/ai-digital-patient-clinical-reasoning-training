"""Teacher to-do: one inbox that separates student appeals, unjudgeable scores and
feedback waiting to be published.

Every entry names the class, the student, the case and its version, and links straight to
the reviewing surface that already handles it (score review or feedback review). The list is
scoped to the current teacher's own classes through the existing fail-closed membership
check; another teacher sees neither the entries nor the trainings behind them.
"""
from __future__ import annotations

import logging
from typing import Callable

from fastapi import APIRouter, Depends

from .learning_progress import effective_score
from .teacher_scope import teacher_member_ids

logger = logging.getLogger(__name__)

KINDS = ("appeal", "needs_review", "feedback_pending")
KIND_LABELS = {
    "appeal": "学生异议",
    "needs_review": "系统无法判定",
    "feedback_pending": "反馈待发布",
}


def build_router(get_repository: Callable, get_cases: Callable, get_accounts: Callable,
                 current_teacher: Callable, get_roster: Callable | None,
                 get_feedback_store: Callable, get_appeals: Callable, get_score_reviews: Callable):
    router = APIRouter(prefix="/api/teacher")

    def _entry(kind: str, state, person: dict, class_names: list[str], detail: str,
               created_at: float | None = None) -> dict:
        case = get_cases().for_session(state)
        return {
            "kind": kind,
            "kind_label": KIND_LABELS[kind],
            "session_id": state.session_id,
            "owner_id": state.owner_id,
            "username": person.get("username", ""),
            "display_name": person.get("display_name") or person.get("username", ""),
            "class_name": "、".join(class_names) if class_names else "（未分班）",
            "public_id": case.public_id,
            "case_version": case.version,
            "case_title": case.title,
            "score_status": state.score_snapshot.status if state.score_snapshot else None,
            "detail": detail,
            "created_at": created_at,
        }

    @router.get("/todo")
    def todo(class_id: str | None = None, teacher_id: str = Depends(current_teacher)) -> dict:
        members = set(teacher_member_ids(get_roster, teacher_id, class_id))
        roster = get_roster()
        history = roster.assignment_history(teacher_id, class_id)
        classes = {c["id"]: c["name"] for c in roster.classes(teacher_id) if not class_id or c["id"] == class_id}
        class_names: dict[str, list[str]] = {}
        for cid, name in classes.items():
            for member_id in roster.member_ids(cid):
                class_names.setdefault(member_id, []).append(name)

        def names_for(state):
            task = history.get(state.session_id)
            return [classes[task["class_id"]]] if task else class_names.get(state.owner_id, [])

        appeals = get_appeals().pending(members)
        sealed = [state for member in members for state in get_repository().list_for_owner(member)
                  if state.sealed and history.get(state.session_id, {}) is not None]
        by_owner_session = {(state.owner_id, state.session_id): state for state in sealed}
        people = get_accounts().directory(
            [appeal["owner_id"] for appeal in appeals] + [state.owner_id for state in sealed])

        entries: list[dict] = []
        for appeal in appeals:
            state = by_owner_session.get((appeal["owner_id"], appeal["session_id"]))
            if state is None:
                continue  # sealed record since removed from the business store; skip, never guess
            item_note = "、".join(appeal["item_ids"])
            evidence_note = f"，附证据 {len(appeal['evidence_event_ids'])} 条" if appeal["evidence_event_ids"] else ""
            entries.append(_entry("appeal", state, people.get(appeal["owner_id"], {}),
                                  names_for(state),
                                  f"对失分项（{item_note}）提出异议{evidence_note}：{appeal['message']}",
                                  appeal["created_at"]))
        for state in sealed:
            person = people.get(state.owner_id, {})
            names = names_for(state)
            snapshot = state.score_snapshot
            effective, _ = effective_score(state, get_score_reviews())
            if snapshot and effective and effective.status == "needs_review":
                # Per-item "needs review" is carried in the item reason text; surface those items.
                pending = [item for item in snapshot.items
                           if "复核" in item.reason]
                flags = [f"第{e.seq}次操作问答待核对：{e.result.get('review_reason') or '核实问答证据'}" for e in state.events if e.result.get("review_question")]
                flags.extend(f"{item.stage}：{item.reason}" for item in pending)
                names_of_items = "；".join(flags[:4])
                entries.append(_entry("needs_review", state, person, names,
                                      f"规则评分无法自动判定：{names_of_items}"
                                      if names_of_items else "规则评分存在待复核项", snapshot.generated_at.timestamp()))
            stored = get_feedback_store().effective(state.session_id, state.owner_id)
            if stored is not None and stored.get("source") in {"nexent", "spark"}:
                entries.append(_entry("feedback_pending", state, person, names,
                                      "模型反馈草稿待教师复核后发布"))
        entries.sort(key=lambda entry: (KINDS.index(entry["kind"]), -(entry["created_at"] or 0)))
        counts = {kind: sum(1 for entry in entries if entry["kind"] == kind) for kind in KINDS}
        return {
            "entries": entries,
            "counts": counts,
            "notice": "待办仅含当前教师所教班级的学生；处理后经复核入口保存，本列表随之更新。"
                      "系统无法判定指规则评分标记需人工复核的项目；反馈待发布指模型草稿尚未经教师复核。",
        }

    return router
