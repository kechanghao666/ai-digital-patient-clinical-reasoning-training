from __future__ import annotations

import re
from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from .case_store import CaseStore
from .integration.embedding import EmbeddingError
from .integration.feedback import FeedbackUnavailable
from .integration.knowledge import STAGES
from .integration.ocr import OcrError, validate_image_data_url
from .integration.rerank import RerankError
from .integration.runtime import IntegrationRuntime
from .integration.tools import _event_digest, validate_feedback_items, validate_feedback_record
from .models import ActionKind, CaseDefinition, SessionState
from .storage import ConcurrentUpdateError, SessionRepository
from .teacher_scope import require_teacher_student

# Cosine-similarity floor below which a teaching-basis entry is not offered as a semantic match.
_BASIS_MIN_SCORE = 0.45
# The teacher only needs a shortlist to choose from; never a full dump of the library.
_BASIS_RESULT_LIMIT = 3
# The library is an unreviewed engineering draft; every result must carry this label.
_BASIS_DRAFT_NOTICE = "草稿，未医学审核"


class GenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    owner_id: str = Field(min_length=1, max_length=200)
    request_id: str = Field(min_length=1, max_length=100)
    reasoning_effort: str


class FeedbackReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    owner_id: str = Field(min_length=1, max_length=200)
    request_id: str = Field(min_length=1, max_length=100)
    expected_revision: int = Field(ge=0, strict=True)
    reason: str = Field(min_length=1, max_length=1000)
    items: list[dict[str, Any]] = Field(min_length=5, max_length=5)
    basis_hashes: dict[str, str]


class BasisSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    session_id: str = Field(min_length=1, max_length=200)
    owner_id: str = Field(min_length=1, max_length=200)
    query: str = Field(min_length=1, max_length=200)
    # The feedback stage the teacher is currently looking at; absent means the whole-case scope.
    stage: str | None = Field(default=None, max_length=20)


class BasisRerankRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    session_id: str = Field(min_length=1, max_length=200)
    owner_id: str = Field(min_length=1, max_length=200)
    query: str = Field(min_length=1, max_length=200)
    stage: str | None = Field(default=None, max_length=20)
    # Optional fixed submission order (a permutation of the in-scope basis ids); absent means
    # the library's own candidate order. Explicit, validated, never silently reordered.
    order: list[str] | None = Field(default=None, max_length=10)


class ChecklistOcrRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)
    # Rough wire limit: a 2 MiB decoded image is ~2.7 MiB of base64 text. The strict decoded-size
    # and format checks live in validate_image_data_url; this only keeps oversized payloads out.
    image_data_url: str = Field(min_length=1, max_length=2_800_000)


_REASK_CUES = ("再问", "再次询问", "重新询问", "重新问", "补充询问", "补充问",
               "继续询问", "继续追问", "追问")
_NO_REASK = ("不需要再问", "无需再问", "不必再问", "不用再问")
_CLAUSE_SPLIT = re.compile(r"[，。；;,.!?！？\n]+")
_OBTAINED = re.compile(r"([^，。；;\s]{2,12})已(?:问得|取得)")


def _feedback_conflicts(items: list[dict[str, Any]], state: SessionState) -> list[dict[str, Any]]:
    """Feedback advice that contradicts the sealed answers, with the event that proves it.

    Scope is deliberately narrow and auditable: for an ask item whose sealed score already
    obtained part of the required information (the score's own directional follow-up names
    it as「X已取得」), a feedback clause that tells the student to ask for X again is a
    contradiction. The supporting ask events are returned so the teacher can locate the
    saved question and answer before editing. Free text is only keyword-checked; this is a
    review aid, not a semantic grader.
    """
    snapshot = state.score_snapshot
    if snapshot is None:
        return []
    seal_seq = state.seal_seq if state.seal_seq is not None else len(state.events)
    events = state.events[:seal_seq]
    conflicts: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in items:
        stage = item.get("stage")
        text = "\n".join([item.get("comment") or "", item.get("improvement") or ""])
        clauses = [clause for clause in _CLAUSE_SPLIT.split(text) if clause.strip()]
        for score in snapshot.items:
            if score.stage != stage or not score.improvement:
                continue
            match = _OBTAINED.search(score.improvement)
            if match is None:
                continue
            obtained = match.group(1)
            for clause in clauses:
                if obtained not in clause:
                    continue
                if any(negative in clause for negative in _NO_REASK):
                    continue
                if not any(cue in clause for cue in _REASK_CUES):
                    continue
                key = (str(stage), score.item_id)
                if key in seen:
                    break
                evidence = [
                    {"event_id": event.event_id, "seq": event.seq,
                     "question": str(event.payload.get("question", "")),
                     "answer": str(event.result.get("answer", ""))}
                    for event in events
                    if event.event_id in score.evidence_event_ids
                    and event.action == ActionKind.ASK
                ]
                seen.add(key)
                locations = "、".join(f"#{entry['seq']}" for entry in evidence) or "封存评分分项"
                conflicts.append({
                    "stage": stage,
                    "rubric_item_id": score.item_id,
                    "obtained": obtained,
                    "feedback_text": clause.strip(),
                    "message": f"反馈建议再次询问「{obtained}」，但封存评分与事件 {locations} 已记录该信息。",
                    "evidence": evidence,
                })
                break
    return conflicts


def _entry_summary(entry) -> dict[str, Any]:
    return {"basis_id": entry.basis_id, "title": entry.title, "stages": list(entry.stages),
            "applies_to_cases": list(entry.applies_to_cases), "sources": list(entry.sources),
            "revision": entry.revision, "text": entry.text}


def build_router(
    get_repository: Callable[[], SessionRepository], get_cases: Callable[[], CaseStore],
    get_runtime: Callable[[], IntegrationRuntime], current_teacher: Callable[..., str],
    get_roster: Callable | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/api/teacher/feedback", tags=["teacher"])

    def context(session_id: str, owner_id: str, teacher_id: str) -> tuple[SessionState, CaseDefinition]:
        require_teacher_student(get_roster, teacher_id, owner_id, session_id)
        try:
            state = get_repository().get(session_id, owner_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="训练不存在或学生账号不匹配") from exc
        if not state.sealed or state.score_snapshot is None:
            raise HTTPException(status_code=409, detail="只有已封存且含评分快照的训练可复核")
        try:
            case = get_cases().get(state.case_id, state.case_version)
        except KeyError as exc:
            raise HTTPException(status_code=409, detail="训练引用的病例版本不可用，请先恢复该版本") from exc
        return state, case

    @router.get("/{session_id}")
    def read(session_id: str, owner_id: str = Query(min_length=1, max_length=200),
             teacher_id: str = Depends(current_teacher)) -> dict[str, Any]:
        state, case = context(session_id, owner_id, teacher_id)
        runtime = get_runtime()
        original = runtime.feedback_store.get(session_id, owner_id)
        reviews = runtime.feedback_store.reviews(session_id, owner_id)
        effective = runtime.feedback_store.effective(session_id, owner_id)
        checked = validate_feedback_record(effective, state, case, runtime.knowledge) if effective else None
        original_check = validate_feedback_record(original, state, case, runtime.knowledge) if original else None
        return {
            "session_id": session_id, "owner_id": owner_id,
            "case": {"title": case.title, "public_id": case.public_id, "version": case.version},
            "score_snapshot": state.score_snapshot.model_dump(mode="json"),
            "events": [_event_digest(event, case) for event in state.events[:state.seal_seq]],
            "submissions": {"diagnosis": state.diagnosis_submission,
                            "differential": state.differential_submission,
                            "treatment": state.treatment_submission},
            "case_notes": state.case_notes,
            "original": original, "reviews": reviews,
            "reasoning_efforts": runtime.feedback_service.available_efforts(session_id),
            "current_revision": reviews[-1]["revision"] if reviews else 0,
            "validation_error": checked if isinstance(checked, str) else None,
            "original_validation_error": original_check if isinstance(original_check, str) else None,
            "editable_items": effective["items"] if effective else [],
            # Contradictions are shown against the text the teacher is about to publish and,
            # separately, against the untouched model draft so the original stays traceable.
            "evidence_conflicts": _feedback_conflicts(effective["items"], state) if effective else [],
            "original_evidence_conflicts": _feedback_conflicts(original["items"], state) if original else [],
            "basis_provenance": ("snapshot" if effective.get("basis_snapshot") is not None else "legacy_unversioned") if effective else None,
            "teaching_basis": [{"basis_id": e.basis_id, "title": e.title, "stages": e.stages,
                                "applies_to_cases": list(e.applies_to_cases), "kind": e.kind,
                                "text": e.text, "sources": e.sources,
                                "revision": e.revision, "content_hash": e.content_hash}
                               for e in runtime.knowledge.for_case(case.case_id, case.version)],
            "notice": "仅复核反馈文字及引用，不改变封存分数或待评分复核状态，也不代表医学审核。",
            "basis_coverage": runtime.knowledge.coverage(case.case_id, case.version),
        }

    @router.post("/{session_id}/generate")
    def generate(session_id: str, request: GenerateRequest, teacher_id: str = Depends(current_teacher)):
        state, case = context(session_id, request.owner_id, teacher_id)
        runtime = get_runtime()
        if request.reasoning_effort not in runtime.settings.efforts():
            raise HTTPException(status_code=422, detail="当前配置不支持此推理档")
        try:
            runtime.feedback_service.get_or_generate(state, case, request.request_id, request.reasoning_effort)
        except FeedbackUnavailable as exc:
            if exc.kind == "conflict":
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            raise HTTPException(status_code=504 if exc.kind == "timeout" else 502, detail=str(exc)) from exc
        return {"available": True}

    @router.post("/{session_id}")
    def review(session_id: str, request: FeedbackReviewRequest,
               teacher_id: str = Depends(current_teacher)) -> dict[str, Any]:
        state, case = context(session_id, request.owner_id, teacher_id)
        runtime = get_runtime()
        request_hash = SessionRepository.hash_payload({"teacher_id": teacher_id, **request.model_dump(exclude={"owner_id", "request_id"})})
        try:
            replay = runtime.feedback_store.replay_revision(session_id, request.owner_id, request.request_id, request_hash)
        except ConcurrentUpdateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if replay is not None:
            return {"revision": replay, "score_status": state.score_snapshot.status,
                    "notice": "此请求已保存，已返回原复核版本。"}
        checked = validate_feedback_items(request.items, state, case, runtime.knowledge)
        if isinstance(checked, str):
            raise HTTPException(status_code=422, detail="复核反馈未通过校验：" + checked)
        basis_snapshot = runtime.knowledge.snapshot(checked, case.case_id, case.version)
        if request.basis_hashes != {entry["basis_id"]: entry["content_hash"] for entry in basis_snapshot["entries"]}:
            raise HTTPException(status_code=409, detail="教学依据已变化或引用不完整，请重新载入并核对后提交")
        try:
            revision = runtime.feedback_store.append_review(
                session_id, request.owner_id, teacher_id, request.request_id, request.expected_revision,
                request.reason, checked, runtime.knowledge.status,
                basis_snapshot, request_hash=request_hash,
            )
        except ConcurrentUpdateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"revision": revision, "score_status": state.score_snapshot.status,
                "notice": "已保存反馈复核版本，原始反馈、轨迹和封存分数保持不变。"}

    @router.post("/basis/search")
    def search_basis(request: BasisSearchRequest, teacher_id: str = Depends(current_teacher)) -> dict[str, Any]:
        # Read-only helper: rank the teaching-basis entries that apply to the sealed training's
        # case/version and to the feedback stage the teacher picked, so the semantic shortlist can
        # never surface another specialty's material. Candidates are narrowed BEFORE any similarity
        # is computed; taking the whole library's top matches and filtering afterwards would let an
        # unrelated high score push out an applicable entry. It never writes feedback, scores or
        # training records, and it never auto-cites a result.
        if request.stage is not None and request.stage not in STAGES:
            raise HTTPException(status_code=422, detail="环节不在反馈环节范围内")
        _state, case = context(request.session_id, request.owner_id, teacher_id)
        runtime = get_runtime()
        applies = runtime.knowledge.for_case(case.case_id, case.version)
        candidates = [
            entry for entry in applies
            if entry.kind == "clinical" and (request.stage is None or request.stage in entry.stages)
        ]
        scope = {"case_id": case.case_id, "case_version": case.version, "stage": request.stage,
                 "clinical_candidates": len(candidates)}
        if not runtime.settings.embedding_enabled:
            return {"available": False, "reason": "embedding_unconfigured", "scope": scope, "results": []}
        if not candidates:
            # No specialty clinical basis applies here. Report that honestly instead of ranking the
            # whole library, and never offer the general feedback guidance as clinical evidence.
            return {"available": True, "status": runtime.knowledge.status,
                    "notice": _BASIS_DRAFT_NOTICE, "scope": scope, "results": []}
        try:
            # basis_search lives on the runtime, so each candidate's vector is embedded once and
            # reused across queries; only the query text is embedded per request.
            ranked = runtime.basis_search.search(candidates, request.query, limit=_BASIS_RESULT_LIMIT)
        except EmbeddingError as exc:
            return {"available": False, "reason": exc.reason, "scope": scope, "results": []}
        results = [
            {"basis_id": entry.basis_id, "title": entry.title, "stages": list(entry.stages),
             "applies_to_cases": list(entry.applies_to_cases), "sources": list(entry.sources),
             "revision": entry.revision, "score": round(score, 4), "text": entry.text}
            for score, entry in ranked
            if score >= _BASIS_MIN_SCORE
        ]
        return {"available": True, "status": runtime.knowledge.status,
                "notice": _BASIS_DRAFT_NOTICE, "scope": scope, "results": results}

    @router.post("/basis/rerank")
    def rerank_basis(request: BasisRerankRequest, teacher_id: str = Depends(current_teacher)) -> dict[str, Any]:
        # Read-only rerank of the already-narrowed candidates for the sealed training's case/version
        # and the teacher's stage. No embedding call is made here: the candidate list comes from the
        # scope filter alone. The documents are submitted in the given fixed order; the response
        # array order is never trusted, ranking comes from relevance_score. On any service failure
        # the original order is returned and clearly marked as "not reranked" — a failed rerank must
        # never look like a successful model output. Read-only: never writes feedback or scores.
        if request.stage is not None and request.stage not in STAGES:
            raise HTTPException(status_code=422, detail="环节不在反馈环节范围内")
        _state, case = context(request.session_id, request.owner_id, teacher_id)
        runtime = get_runtime()
        candidates = [
            entry for entry in runtime.knowledge.for_case(case.case_id, case.version)
            if entry.kind == "clinical" and (request.stage is None or request.stage in entry.stages)
        ]
        scope = {"case_id": case.case_id, "case_version": case.version, "stage": request.stage,
                 "clinical_candidates": len(candidates)}
        by_id = {entry.basis_id: entry for entry in candidates}
        if request.order is not None:
            if sorted(request.order) != sorted(by_id) or len(set(request.order)) != len(request.order):
                raise HTTPException(status_code=422, detail="order 必须是当前范围候选的一次排列")
            ordered = [by_id[basis_id] for basis_id in request.order]
        else:
            ordered = candidates
        original = [_entry_summary(entry) for entry in ordered]
        if not runtime.reranker.enabled:
            return {"available": False, "reason": "rerank_unconfigured", "reranked": False,
                    "notice": _BASIS_DRAFT_NOTICE, "status": runtime.knowledge.status,
                    "scope": scope, "results": original}
        if not ordered:
            return {"available": True, "reranked": False, "status": runtime.knowledge.status,
                    "notice": _BASIS_DRAFT_NOTICE, "scope": scope, "results": []}
        try:
            ranked = runtime.reranker.rerank(request.query, [entry.text for entry in ordered])
        except RerankError as exc:
            return {"available": False, "reason": exc.reason, "reranked": False,
                    "notice": "重排失败，显示原顺序；" + _BASIS_DRAFT_NOTICE,
                    "status": runtime.knowledge.status, "scope": scope, "results": original}
        results = [
            {**original[index], "relevance_score": round(score, 4)}
            for score, index in ranked
        ]
        return {"available": True, "reranked": True, "status": runtime.knowledge.status,
                "notice": _BASIS_DRAFT_NOTICE, "scope": scope,
                "original_order": [entry.basis_id for entry in ordered],
                "results": results}

    @router.post("/ocr/draft")
    def ocr_draft(request: ChecklistOcrRequest, _: str = Depends(current_teacher)) -> dict[str, Any]:
        # Read-only teacher helper: transcribe a (synthetic) teaching checklist image into a text
        # draft the teacher checks by hand. It never writes anything — no case fact, no score, no
        # feedback item — and on any service failure no draft is returned at all, so a stale or
        # partial transcription can never be mistaken for a fresh one.
        try:
            image = validate_image_data_url(request.image_data_url)
        except OcrError as exc:
            raise HTTPException(status_code=422, detail=exc.reason) from exc
        runtime = get_runtime()
        if not runtime.ocr.enabled:
            return {"available": False, "reason": "ocr_unconfigured"}
        try:
            draft = runtime.ocr.extract_draft(image)
        except OcrError as exc:
            return {"available": False, "reason": exc.reason}
        return {"available": True, "notice": "文字草稿，未经核对", "draft_text": draft,
                "warning": "缺失字段须人工核对，不得作为已识别值使用；仅辅助阅读，不自动写入病例或评分。"}

    return router
