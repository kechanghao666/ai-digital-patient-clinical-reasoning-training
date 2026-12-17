"""Student-facing feedback generation and retrieval routes."""
from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException

from .adapters import diagnosis_leak_terms
from .case_store import CaseStore
from .integration.runtime import IntegrationRuntime
from .integration.feedback import FeedbackUnavailable
from .integration.tools import validate_feedback_record
from .models import CaseDefinition, SealRequest, SessionState


def build_router(get_state: Callable[[str, str], SessionState],
                 get_case_store: Callable[[], CaseStore], get_runtime: Callable[[], IntegrationRuntime],
                 current_owner: Callable[..., str]) -> APIRouter:
    router = APIRouter()

    @router.post("/api/sessions/{session_id}/feedback")
    def feedback(session_id: str, request: SealRequest,
                 owner_id: str = Depends(current_owner)) -> dict:
        state = get_state(session_id, owner_id)
        if not state.sealed:
            raise HTTPException(status_code=409, detail="提交训练后才能生成反馈")
        case = get_case_store().get(state.case_id, state.case_version)
        runtime = get_runtime()
        try:
            stored = runtime.feedback_service.get_or_generate(state, case, request.request_id)
            return public_feedback(stored, state, case, runtime)
        except FeedbackUnavailable as exc:
            if exc.kind == "conflict":
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            status = 504 if exc.kind == "timeout" else 502
            raise HTTPException(status_code=status, detail=str(exc)) from exc

    @router.get("/api/sessions/{session_id}/feedback")
    def get_feedback(session_id: str, owner_id: str = Depends(current_owner)) -> dict:
        state = get_state(session_id, owner_id)
        if not state.sealed:
            raise HTTPException(status_code=409, detail="提交训练后才能查看反馈")
        runtime = get_runtime()
        stored = runtime.feedback_store.effective(session_id, owner_id)
        if stored is None:
            raise HTTPException(status_code=404, detail="反馈尚未生成")
        case = get_case_store().get(state.case_id, state.case_version)
        return public_feedback(stored, state, case, runtime)

    return router


def public_feedback(stored: dict[str, Any], state: SessionState, case: CaseDefinition,
                    runtime: IntegrationRuntime) -> dict[str, Any]:
    """Validate and redact a stored feedback record for the student view."""
    checked = validate_feedback_record(stored, state, case, runtime.knowledge)
    if isinstance(checked, str):
        raise HTTPException(status_code=409, detail="已存反馈不符合当前五环节与安全规则，请教师复核；原记录保持不变。")
    items, saved_entries = checked
    if stored["source"] in {"nexent", "spark"}:
        return {
            "source": stored["source"], "review_status": "pending_teacher_review", "review_revision": 0,
            "items": [], "teaching_basis": [], "basis_status": stored["basis_status"],
            "notice": "模型反馈草稿已生成，待教师复核后展示。原封存评分仍可查看，请将训练编号提供给教师。",
        }
    forbidden = diagnosis_leak_terms(case) | {"".join((case.hidden_diagnosis or "").casefold().split())}
    forbidden.discard("")
    basis = []
    for basis_id in dict.fromkeys(basis_id for item in items for basis_id in item["basis_ids"]):
        if saved_entries is None:
            basis.append({"basis_id": basis_id, "title": "教学依据（历史版本未留存）", "sources": [],
                          "restricted": False, "revision": None, "content_hash": None})
            continue
        entry = saved_entries[basis_id]
        title_hidden = any(term in "".join(entry.title.casefold().split()) for term in forbidden)
        sources = [source for source in entry.sources
                   if not any(term in "".join(source.casefold().split()) for term in forbidden)]
        basis.append({"basis_id": basis_id,
                      "title": "教学依据（题名含参考答案，已隐藏）" if title_hidden else entry.title,
                      "sources": sources, "restricted": title_hidden or len(sources) != len(entry.sources),
                      "revision": entry.revision, "content_hash": entry.content_hash})
    return {
        "source": stored["source"],
        "review_status": "teacher_reviewed" if stored["source"] == "teacher_review" else "local_rules",
        "basis_status": stored["basis_status"],
        "items": items,
        "teaching_basis": basis,
        "basis_provenance": "snapshot" if saved_entries is not None else "legacy_unversioned",
        "review_revision": stored.get("review_revision", 0),
        "basis_coverage": {key: value for key, value in runtime.knowledge.coverage(case.case_id, case.version).items()
                           if key in {"status", "missing_clinical_stages", "notice"}},
        "notice": "反馈基于原封存规则评分，教师评分裁定独立展示；反馈与教学依据均为未经医学审核的教学草稿。",
    }
