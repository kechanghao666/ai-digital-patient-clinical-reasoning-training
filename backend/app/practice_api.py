"""Student API routes for targeted practice and cross-case comparison."""
from __future__ import annotations

import sqlite3
from typing import Callable
from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends, HTTPException, Query

from .case_store import CaseStore
from .integration.runtime import IntegrationRuntime
from .department_config import DepartmentConfig
from .models import CaseDefinition, ReviewStatus, SealRequest, SessionState
from .practice_pairing import practice_recommendations, practice_report
from .scoring import score_session
from .storage import SessionRepository


def build_router(
    get_state: Callable[[str, str], SessionState],
    get_case_store: Callable[[], CaseStore],
    get_repository: Callable[[], SessionRepository],
    get_runtime: Callable[[], IntegrationRuntime],
    current_owner: Callable[..., str],
    department_config: Callable[[], DepartmentConfig],
    department_enabled: Callable[[CaseDefinition, DepartmentConfig], bool],
) -> APIRouter:
    """Build routes using the application-owned stores and authorization dependency."""
    router = APIRouter()

    @router.get("/api/sessions/{session_id}/practice-targets")
    def practice_targets(session_id: str, owner_id: str = Depends(current_owner)) -> dict:
        """Targeted re-practice targets for the student's own sealed training.

        For each lost item, a *different* published, available case that trains the same capability is
        offered only with explicit matching evidence (identical rubric wording, or same history fact
        field plus a shared learning goal). Same-subspecialty is a candidate filter, never the reason.
        Items without a pair report a gap instead of a same-case re-run.
        """
        state = get_state(session_id, owner_id)
        if not state.sealed:
            raise HTTPException(status_code=409, detail="提交训练后才能查看练习目标")
        case_store = get_case_store()
        runtime = get_runtime()
        case = case_store.get(state.case_id, state.case_version)
        snapshot = state.score_snapshot or score_session(state, case)
        config = department_config()

        def available(other: CaseDefinition) -> bool:
            return (other.review_status == ReviewStatus.PUBLISHED
                    and not runtime.case_training.is_stopped(other.case_id, other.version)
                    and department_enabled(other, config))

        candidates = [case_store.resolve_for_student(c["public_id"], include_unpublished=False)
                      for c in case_store.list_public(include_unpublished=False, available=available)]
        return practice_recommendations(case, snapshot, candidates)

    @router.post("/api/sessions/{session_id}/practice")
    def start_practice(session_id: str, item_id: str, public_id: str, version: int,
                       request: SealRequest, owner_id: str = Depends(current_owner)) -> dict:
        # Reuse the child training after a lost response or concurrent retry.
        repository = get_repository()
        child_id = str(uuid5(NAMESPACE_URL, repository.hash_payload(
            [owner_id, session_id, item_id, public_id, version, request.request_id])))
        try:
            return {"session_id": repository.get(child_id, owner_id).session_id}
        except KeyError:
            pass

        targets = practice_targets(session_id, owner_id)["targets"]
        pair = next((target["pair"] for target in targets if target["item_id"] == item_id), None)
        if not pair or (pair["public_id"], pair["version"]) != (public_id, version):
            raise HTTPException(409, "配对目标或发布版本已改变，请刷新")
        case = get_case_store().resolve_for_student(public_id, include_unpublished=False)
        if case.version != version:
            raise HTTPException(409, "配对病例已有新版本，请刷新")
        state = SessionState(session_id=child_id, owner_id=owner_id, case_id=case.case_id,
                             case_version=version, practice_origin=session_id, practice_item=item_id)
        try:
            repository.create(state)
        except sqlite3.IntegrityError:
            if repository.get(child_id, owner_id).practice_origin != session_id:
                raise
        return {"session_id": state.session_id}

    @router.get("/api/sessions/{session_id}/practice-comparison")
    def practice_comparison(session_id: str, other: str = Query(min_length=8),
                            owner_id: str = Depends(current_owner)) -> dict:
        """Line up this sealed training with the follow-up practice training of the same student.

        Only identically-worded rubric items are compared; differing rubrics are listed as not
        comparable. Both trainings must belong to the requesting student and be sealed.
        """
        state = get_state(session_id, owner_id)
        other_state = get_state(other, owner_id)
        if not state.sealed or not other_state.sealed:
            raise HTTPException(status_code=409, detail="两次训练都已提交后才能对照")
        if state.session_id == other_state.session_id:
            raise HTTPException(status_code=422, detail="对照需要两次不同的训练")
        case_store = get_case_store()
        case = case_store.get(state.case_id, state.case_version)
        other_case = case_store.get(other_state.case_id, other_state.case_version)
        if case.case_id == other_case.case_id:
            raise HTTPException(status_code=422, detail="同一病例的两次重练不构成配对对照，请选择不同病例的训练")
        if other_state.practice_origin != session_id:
            raise HTTPException(422, "请选择从本次失分目标开启的配对训练")
        runtime = get_runtime()
        snapshot = state.score_snapshot or score_session(state, case)
        other_snapshot = other_state.score_snapshot or score_session(other_state, other_case)
        reviews = runtime.score_reviews.list(session_id, owner_id)
        other_reviews = runtime.score_reviews.list(other, owner_id)
        return practice_report(case, snapshot, state, reviews, other_case, other_snapshot,
                              other_state, other_reviews)

    return router
