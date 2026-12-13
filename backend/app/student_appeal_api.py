"""Student score appeals pinned to sealed events and a specific decision revision."""
from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException

from .models import AppealRequest, ScoreSnapshot
from .scoring import score_session, student_score_snapshot
from .storage import ConcurrentUpdateError


def build_router(get_state: Callable, get_cases: Callable, get_runtime: Callable,
                 current_owner: Callable) -> APIRouter:
    router = APIRouter()

    @router.post("/api/sessions/{session_id}/appeal")
    def submit_appeal(session_id: str, request: AppealRequest, owner_id: str = Depends(current_owner)) -> dict:
        """A student challenges lost score items on their own sealed training.

        The appeal is append-only: it never edits the sealed score, and a teacher resolves it by
        saving an independent score-review revision. Only lost items may be appealed and the
        referenced evidence must come from this training's own events.
        """
        state = get_state(session_id, owner_id)
        if not state.sealed:
            raise HTTPException(status_code=409, detail="提交训练后才能对评分提出异议")
        case = get_cases().get(state.case_id, state.case_version)
        snapshot = state.score_snapshot or score_session(state, case)
        by_item = {item.item_id: item for item in snapshot.items}
        unknown = [item_id for item_id in request.item_ids if item_id not in by_item]
        if unknown:
            raise HTTPException(status_code=422, detail=f"评分项不存在：{'、'.join(unknown)}")
        not_lost = [item_id for item_id in request.item_ids if by_item[item_id].score >= by_item[item_id].max_score]
        if not_lost:
            raise HTTPException(status_code=422, detail=f"只能对失分项提出异议：{'、'.join(not_lost)} 已得满分")
        sealed_event_ids = {event.event_id for event in state.events[:state.seal_seq]}
        invalid_events = [event_id for event_id in request.evidence_event_ids if event_id not in sealed_event_ids]
        if invalid_events:
            raise HTTPException(status_code=422, detail="证据事件不属于本次训练")
        try:
            appeal = get_runtime().appeals.submit(
                session_id, owner_id, request.request_id,
                list(dict.fromkeys(request.item_ids)), request.message.strip(),
                list(dict.fromkeys(request.evidence_event_ids)),
            )
        except ConcurrentUpdateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"appeal": appeal,
                "notice": "异议已提交给教师。原封存评分保持不变，教师裁定后在本页显示结论。"}


    @router.get("/api/sessions/{session_id}/appeals")
    def list_appeals(session_id: str, owner_id: str = Depends(current_owner)) -> dict:
        """The student's own appeals on this training, with their resolution status."""
        state = get_state(session_id, owner_id)
        appeals = get_runtime().appeals.list_for_session(session_id, owner_id)
        resolved = [appeal for appeal in appeals if appeal["resolved_revision"] is not None]
        if resolved:
            case = get_cases().get(state.case_id, state.case_version)
            reviews = {r["revision"]: r for r in get_runtime().score_reviews.list(session_id, owner_id)}
            for appeal in resolved:
                review = reviews[appeal["resolved_revision"]]
                snapshot = student_score_snapshot(ScoreSnapshot.model_validate(review["snapshot"]), case)
                appeal["decisions"] = [item.model_dump(include={"item_id", "score", "max_score", "reason"})
                                       for item in snapshot.items if item.item_id in appeal["item_ids"]]
        return {"appeals": appeals}


    return router
