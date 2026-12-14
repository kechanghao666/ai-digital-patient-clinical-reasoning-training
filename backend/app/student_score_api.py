from __future__ import annotations

from typing import Callable

from fastapi import APIRouter, Depends, HTTPException

from .case_store import CaseStore
from .adapters import diagnosis_leak_terms
from .integration.runtime import IntegrationRuntime
from .models import ScoreSnapshot, SessionState
from .scoring import student_score_snapshot


def build_router(get_state: Callable[[str, str], SessionState],
                 get_case_store: Callable[[], CaseStore],
                 get_runtime: Callable[[], IntegrationRuntime],
                 current_owner: Callable[..., str], score_session: Callable) -> APIRouter:
    router = APIRouter()

    @router.get("/api/sessions/{session_id}/score")
    def score(session_id: str, owner_id: str = Depends(current_owner)) -> dict:
        state = get_state(session_id, owner_id)
        if not state.sealed:
            raise HTTPException(status_code=409, detail="提交训练后才能评分")
        case = get_case_store().get(state.case_id, state.case_version)
        snapshot = state.score_snapshot or score_session(state, case)
        payload = student_score_snapshot(snapshot, case).model_dump(mode="json")
        # Attach the rubric wording for display (practice targets, appeal picks); stored snapshots
        # keep their original shape and are not rewritten.
        protected = diagnosis_leak_terms(case)
        descriptions = {item.item_id: item.description for item in case.rubric
                        if not any(term in "".join(item.description.casefold().split()) for term in protected)}
        for item in payload["items"]:
            item["description"] = descriptions.get(item["item_id"], item["stage"])
        return payload


    @router.get("/api/sessions/{session_id}/score-review")
    def score_review(session_id: str, owner_id: str = Depends(current_owner)) -> dict:
        state = get_state(session_id, owner_id)
        if not state.sealed:
            raise HTTPException(status_code=409, detail="提交训练后才能查看评分裁定")
        reviews = get_runtime().score_reviews.list(session_id, owner_id)
        if not reviews:
            raise HTTPException(status_code=404, detail="尚无教师评分裁定")
        latest = reviews[-1]
        case = get_case_store().get(state.case_id, state.case_version)
        snapshot = ScoreSnapshot.model_validate(latest["snapshot"])
        return {"revision": latest["revision"], "created_at": latest["created_at"],
                "reviewed_score": student_score_snapshot(snapshot, case).model_dump(mode="json"),
                "notice": "教师裁定为独立的教学复核结果；原规则评分与反馈保留，不属于医学审核或正式评测。"}

    return router
