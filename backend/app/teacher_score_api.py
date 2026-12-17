from __future__ import annotations

from typing import Callable

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from .case_store import CaseStore
from .decision_review import review_pathway
from .assessment_conditions import project_conditions
from .integration.feedback import treatment_evidence_by_item
from .integration.runtime import IntegrationRuntime
from .integration.tools import _event_digest
from .models import ScoreSnapshot
from .scoring import student_score_snapshot
from .storage import ConcurrentUpdateError, SessionRepository
from .teacher_scope import require_teacher_student


def _direct_receipt(trace: dict) -> dict:
    """Project only validated response metadata; keep the request digest private."""
    if trace.get("provider") != "spark" or not trace.get("real_platform") or not trace.get("provider_request_id"):
        return {}
    return {"receipt": {key: trace[key] for key in ("model", "effort", "elapsed_ms", "total_tokens", "priority_stage")
                        if key in trace}}


def _effective_config_summary(state, conditions: dict | None, feedback_trace: dict | None,
                              feedback: dict | None) -> dict:
    """Selected-at-start vs actually-effective config, split by evidence type.

    The frozen record is what the server *selected* (mode and agent role names), not a supplier
    receipt: a role name is not a model identifier, and a selection is not proof of what the
    vendor ran. Each request's actual evidence lives in the sealed event (adapter source and
    tool-call trace) or the feedback trace. This projection shows exactly what those records
    prove, marks missing/legacy values as「当时未记录」, and never backfills from today's settings.
    No keys, tokens or auth headers are read or emitted (the traces do not contain them).
    """
    selected_model = (conditions or {}).get("model") or {}
    ask_events = [event for event in state.events if event.action.value == "ask"]
    requests = []
    for event in ask_events:
        adapter = event.result.get("adapter") or {}
        trace = adapter.get("trace") or {}
        tool_calls = [
            str(call.get("tool")) for call in trace.get("tool_calls", [])
            if isinstance(call, dict) and call.get("tool")
        ]
        requests.append({
            "seq": event.seq,
            "event_id": event.event_id,
            "source": adapter.get("source") or "当时未记录",
            "real_platform": trace.get("real_platform", False if adapter.get("source") == "simulator" else None),
            "tool_calls": tool_calls,
            **_direct_receipt(trace),
        })
    sources = sorted({request["source"] for request in requests})
    trace = feedback_trace or {}
    feedback_real = trace.get("real_platform")
    feedback_calls = [
        str(call.get("tool")) for call in trace.get("tool_calls", [])
        if isinstance(call, dict) and call.get("tool")
    ]
    return {
        "selected": {
            "recorded": conditions is not None,
            "mode": selected_model.get("mode") or "当时未记录",
            "patient_agent_name": selected_model.get("patient_agent_name") or "当时未记录",
            "feedback_agent_name": selected_model.get("feedback_agent_name") or "当时未记录",
            "patient_protocol": selected_model.get("patient_protocol") or "当时未记录",
            "feedback_protocol": selected_model.get("feedback_protocol") or "当时未记录",
            "note": "以上是开训时服务器选定的运行模式与智能体角色名；角色名不是模型型号，"
                    "选定配置也不能替代供应商回执。",
        },
        "patient": {
            "request_count": len(requests),
            "requests": requests,
            "sources": sources or ["无问诊请求记录"],
            "notice": (
                "星火直连核对型号与推理档后保存请求摘要；Nexent 记录适配器来源与工具调用回执，不包含供应商返回的型号字段。"
                "模拟器请求未调用真实供应商。"
            ),
        },
        "feedback": {
            "generated": feedback is not None or feedback_trace is not None,
            "source": (feedback or {}).get("source") or "当时未记录",
            "real_platform": feedback_real,
            "tool_calls": feedback_calls,
            **_direct_receipt(trace),
            "notice": (
                "星火直连选择讲评重点，核对型号与档位；Nexent 回执只证明平台调用与工具是否成功。"
                if feedback_real is not None else "缺少平台调用回执。"
            ),
        },
    }


class ScoreDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    item_id: str = Field(min_length=1, max_length=200)
    score: float = Field(ge=0, strict=True, allow_inf_nan=False)
    reason: str = Field(min_length=1, max_length=600)
    evidence_event_ids: list[str] = Field(max_length=100)


class ScoreReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    owner_id: str = Field(min_length=1, max_length=200)
    request_id: str = Field(min_length=1, max_length=100)
    appeal_id: int | None = Field(default=None, ge=1, strict=True)
    expected_revision: int = Field(ge=0, strict=True)
    reason: str = Field(min_length=1, max_length=1000)
    confirmed: bool = Field(strict=True)
    items: list[ScoreDecision] = Field(min_length=1, max_length=1000)


def reviewed_snapshot(original: ScoreSnapshot, request: ScoreReviewRequest, event_ids: set[str]) -> ScoreSnapshot:
    decisions = {item.item_id: item for item in request.items}
    if len(decisions) != len(request.items) or set(decisions) != {item.item_id for item in original.items}:
        raise ValueError("须逐项裁定原始快照中的全部评分项，不得增加、重复或遗漏")
    items = []
    for item in original.items:
        decision = decisions[item.item_id]
        evidence = list(dict.fromkeys(decision.evidence_event_ids))
        if decision.score > item.max_score:
            raise ValueError("裁定分数不得超过原始评分项上限")
        if set(evidence) - event_ids or decision.score > 0 and not evidence:
            raise ValueError("得分项须引用封存前真实事件，所有引用须在封存范围内")
        items.append(item.model_copy(update={"score": decision.score, "hit": decision.score == item.max_score,
                                            "reason": decision.reason, "evidence_event_ids": evidence,
                                            "improvement": "" if decision.score == item.max_score else "请结合教师裁定说明复盘本项训练。"}))
    # Keep the original timestamp in the payload so a retried request hashes identically.
    return original.model_copy(update={"items": items, "total_score": sum(item.score for item in items), "status": "complete"})


def build_router(get_repository: Callable[[], SessionRepository], get_cases: Callable[[], CaseStore],
                 get_runtime: Callable[[], IntegrationRuntime], current_teacher: Callable[..., str],
                 get_roster: Callable | None = None) -> APIRouter:
    router = APIRouter(prefix="/api/teacher/scores", tags=["teacher"])

    def context(session_id: str, owner_id: str, teacher_id: str):
        require_teacher_student(get_roster, teacher_id, owner_id, session_id)
        try:
            state = get_repository().get(session_id, owner_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="训练不存在或学生账号不匹配") from exc
        if not state.sealed or state.score_snapshot is None or state.score_snapshot.status not in {"complete", "needs_review"}:
            raise HTTPException(status_code=409, detail="仅可复核已封存且有完整规则评分快照的训练")
        try:
            case = get_cases().get(state.case_id, state.case_version)
        except KeyError as exc:
            raise HTTPException(status_code=409, detail="原病例版本不可用，请先恢复该版本") from exc
        return state, case

    @router.get("/{session_id}")
    def read(session_id: str, owner_id: str = Query(min_length=1, max_length=200),
             teacher_id: str = Depends(current_teacher)) -> dict:
        state, case = context(session_id, owner_id, teacher_id)
        reviews = get_runtime().score_reviews.list(session_id, owner_id)
        feedback = get_runtime().feedback_store.get(session_id, owner_id)
        model_comments = {item["stage"]: item.get("comment", "") for item in feedback["items"]} if (
            feedback and feedback.get("source") in {"nexent", "spark"}) else {}
        # Frozen exam conditions + per-request effective config, for the teacher to reconstruct
        # what this training actually ran with. Missing records show "当时未记录", never
        # inferred from today's defaults; reading never triggers a re-score.
        conditions = get_runtime().assessment_conditions.get(session_id)
        assessment = project_conditions(conditions)
        feedback_trace = get_runtime().feedback_store.trace(session_id, owner_id)
        # context() has checked the teacher, student and assignment together.
        roster = get_roster()
        person = roster.accounts.directory([owner_id]).get(owner_id, {})
        task = roster.assignment_history(teacher_id).get(session_id)
        class_names = [c["name"] for c in roster.classes(teacher_id)
                       if (c["id"] == task["class_id"] if task else owner_id in roster.member_ids(c["id"]))]
        return {"session_id": session_id, "owner_id": owner_id,
                "display_name": person.get("display_name") or person.get("username") or owner_id,
                "class_name": "、".join(class_names),
                "case": {"title": case.title, "public_id": case.public_id, "version": case.version},
                "original_score": state.score_snapshot.model_dump(mode="json"), "reviews": reviews,
                "current_revision": reviews[-1]["revision"] if reviews else 0,
                "appeals": get_runtime().appeals.list_for_session(session_id, owner_id),
                "assessment_conditions": assessment,
                "effective_config": _effective_config_summary(state, conditions, feedback_trace, feedback),
                "events": [_event_digest(event, case) for event in state.events[:state.seal_seq]],
                "rubric": [item.model_dump(mode="json") for item in case.rubric]
                + [{"item_id": "exam_stewardship", "description": "检查合理性（避免无关检查）", "stage": "检查选择"}],
                "submissions": {"diagnosis": state.diagnosis_submission, "differential": state.differential_submission,
                                "treatment": state.treatment_submission}, "case_notes": state.case_notes,
                "basis_coverage": get_runtime().knowledge.coverage(case.case_id, case.version),
                "treatment_evidence": treatment_evidence_by_item(state, case),
                "decision_review": review_pathway(state, case),
                "model_comments": model_comments}

    @router.post("/{session_id}")
    def save(session_id: str, request: ScoreReviewRequest, teacher_id: str = Depends(current_teacher)) -> dict:
        state, case = context(session_id, request.owner_id, teacher_id)
        if not request.confirmed:
            raise HTTPException(status_code=422, detail="须明确确认已逐项核对分数、事件和量表")
        try:
            snapshot = reviewed_snapshot(state.score_snapshot, request, {event.event_id for event in state.events[:state.seal_seq]})
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        safe = student_score_snapshot(snapshot, case)
        if any(item.reason != checked.reason for item, checked in zip(snapshot.items, safe.items)):
            raise HTTPException(status_code=422, detail="分项裁定说明含参考答案或受保护内容，请改写为可公开的判断依据")
        try:
            revision = get_runtime().score_reviews.append(session_id, request.owner_id, teacher_id, request.request_id,
                request.expected_revision, request.reason, snapshot.model_dump(mode="json"), request.appeal_id)
        except ConcurrentUpdateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        resolved = int(request.appeal_id is not None)
        notice = "裁定已独立保存；原始规则评分、反馈和训练轨迹保留。"
        if resolved:
            notice += f"学生的 {resolved} 条异议已标记由本版裁定处理，学生可在复盘页看到结论。"
        return {"revision": revision, "resolved_appeals": resolved, "notice": notice}

    return router
