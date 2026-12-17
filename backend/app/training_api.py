from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException

from .case_store import CaseStore
from .assessment_conditions import project_conditions
from .history_coverage import history_coverage
from .integration.runtime import IntegrationRuntime
from .models import (
    ActionKind, ActionRequest, DiagnosisRequest, DifferentialRequest, SealRequest,
    SessionState, TreatmentRequest,
)
from .state_machine import StateMachine
from .storage import ConcurrentUpdateError, SessionRepository


def build_router(get_state: Callable[[str, str], SessionState],
                 get_case_store: Callable[[], CaseStore],
                 get_repository: Callable[[], SessionRepository],
                 get_machine: Callable[[], StateMachine],
                 get_runtime: Callable[[], IntegrationRuntime],
                 current_owner: Callable[..., str], *,
                 development, practice, department_enabled, session_hint_policy, instant_reports,
                 safe_case, safe_options, safe_state, safe_event, safe_action_response) -> APIRouter:
    router = APIRouter()

    @router.post("/api/sessions")
    def create_session(case_id: str, owner_id: str = Depends(current_owner), advanced: bool = False, challenge: bool = False) -> dict:
        try:
            case = get_case_store().resolve_for_student(case_id, include_unpublished=development(), practice=practice())
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="病例不存在") from exc
        if challenge:
            store = get_case_store()
            if (advanced or not (development() or practice()) or case.version != 5 or not store.practice_case(case)
                    or get_runtime().case_training.is_stopped(case.case_id, case.version)
                    or not any(store.challenge_case(c) for c in store.versions(case.case_id))):
                raise HTTPException(status_code=409, detail="该病例未开放深度情境")
            case = store.get(case.case_id, 6)
        if advanced:
            store = get_case_store()
            if (not (development() or practice()) or not store.practice_case(case) or case.version != 5
                    or not store.practice_case(store.get(case.case_id, 4))
                    or get_runtime().case_training.is_stopped(case.case_id, case.version)):
                raise HTTPException(status_code=409, detail="该病例未开放进阶练习")
            case = get_case_store().get(case.case_id, 4)
        if get_runtime().case_training.is_stopped(case.case_id, case.version):
            # Resolve the newest published version first, then refuse. Do not fall back to an older
            # published version of the same public id.
            raise HTTPException(status_code=409, detail="该病例版本已停止接受新训练，请联系教师重新选版")
        if not department_enabled(case):
            raise HTTPException(status_code=409, detail="该病例所属科室或亚专科未启用，暂不可开始新训练")
        state = get_case_store().new_session(case, owner_id)
        get_repository().create(state)
        return {
            "session_id": state.session_id,
            "case": safe_case(case),
            "options": safe_options(case, state.session_id),
            "state": safe_state(state),
        }


    @router.get("/api/learning-progress")
    def progress(owner_id: str = Depends(current_owner)) -> dict:
        from .learning_progress import learning_progress
        return learning_progress(get_repository().list_for_owner(owner_id), owner_id,
                                 get_runtime().score_reviews, instant_reports)

    @router.get("/api/sessions")
    def list_sessions(owner_id: str = Depends(current_owner)) -> list[dict]:
        result = []
        for state in get_repository().list_for_owner(owner_id):
            case = get_case_store().get(state.case_id, state.case_version)
            feedback = get_runtime().feedback_store.effective(state.session_id, owner_id) if state.sealed else None
            feedback_status = (
                "none" if feedback is None
                else "pending_teacher_review" if feedback.get("source") in {"nexent", "spark"}
                else "teacher_reviewed" if feedback.get("source") == "teacher_review"
                else "local_rules"
            )
            result.append(
                {
                    "session_id": state.session_id,
                    "case": safe_case(case),
                    "sealed": state.sealed,
                    "sim_time_minutes": state.sim_time_minutes,
                    "event_count": len(state.events),
                    "summary_id": state.session_id[:8],
                    "practice_origin": state.practice_origin, "practice_item": state.practice_item,
                    "score_status": state.score_snapshot.status if state.score_snapshot else None,
                    "feedback_status": feedback_status,
                }
            )
        return result


    def _coverage_for_session(state: SessionState, hint_policy: str | None = None) -> dict[str, Any]:
        """History-structure coverage with hints stripped when the training denies hints.

        Withhold the checklist during the exam and expose it in the sealed review.
        """
        coverage = history_coverage(state.events)
        if state.sealed or (hint_policy or session_hint_policy(state)) != "denied":
            return coverage
        coverage = dict(coverage)
        coverage["domains"] = []
        coverage["hpi_elements"] = []
        coverage["hint_denied"] = True
        coverage["notice"] = "正式考核口径：问诊结构提示已按开训条件在服务端关闭。"
        return coverage


    @router.get("/api/sessions/{session_id}")
    def session_detail(session_id: str, owner_id: str = Depends(current_owner)) -> dict:
        state = get_state(session_id, owner_id)
        case = get_case_store().get(state.case_id, state.case_version)
        policy = session_hint_policy(state)
        return {"patient_mode": get_runtime().settings.patient_mode(), "instant_reports": instant_reports(state), "state": safe_state(state), "case": safe_case(case), "options": safe_options(case, state.session_id),
                "history_coverage": _coverage_for_session(state, policy),
                "reasoning_efforts": [] if policy == "denied" else get_runtime().settings.efforts(),
                "assessment": project_conditions(get_runtime().assessment_conditions.get(state.session_id),
                                                 audience="student", sealed=state.sealed,
                                                 hint_denied=policy == "denied")}


    @router.post("/api/sessions/{session_id}/action")
    def action(session_id: str, request: ActionRequest, owner_id: str = Depends(current_owner)) -> dict:
        state = get_state(session_id, owner_id)
        case = get_case_store().get(state.case_id, state.case_version)
        try:
            if request.payload.get("instant") and not instant_reports(state):
                raise HTTPException(status_code=409, detail="本次考核按模拟时间回报")
            result = get_machine().apply(state, request.request_id, request.action, request.payload)
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except ConcurrentUpdateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {
            "response": safe_action_response(result.response, case),
            "event": safe_event(result.event, case),
            "state": safe_state(state),
        }


    @router.post("/api/sessions/{session_id}/differential")
    def differential(session_id: str, request: DifferentialRequest, owner_id: str = Depends(current_owner)) -> dict:
        return action(
            session_id,
            ActionRequest(
                request_id=request.request_id,
                action=ActionKind.SUBMIT_DIFFERENTIAL,
                payload={"candidates": [candidate.model_dump() for candidate in request.candidates]},
            ),
            owner_id,
        )


    @router.post("/api/sessions/{session_id}/diagnosis")
    def diagnosis(session_id: str, request: DiagnosisRequest, owner_id: str = Depends(current_owner)) -> dict:
        return action(
            session_id,
            ActionRequest(
                request_id=request.request_id,
                action=ActionKind.SUBMIT_DIAGNOSIS,
                payload={"diagnosis": request.diagnosis},
            ),
            owner_id,
        )


    @router.post("/api/sessions/{session_id}/treatment")
    def treatment(session_id: str, request: TreatmentRequest, owner_id: str = Depends(current_owner)) -> dict:
        return action(
            session_id,
            ActionRequest(
                request_id=request.request_id,
                action=ActionKind.EXECUTE_TREATMENT if request.confirm_execution else ActionKind.PLAN_TREATMENT,
                payload={
                    "treatment_id": request.treatment_id,
                    "parameters": request.parameters,
                    "confirm_execution": request.confirm_execution,
                },
            ),
            owner_id,
        )


    @router.post("/api/sessions/{session_id}/seal")
    def seal(session_id: str, request: SealRequest, owner_id: str = Depends(current_owner)) -> dict:
        state = get_state(session_id, owner_id)
        try:
            result = get_machine().apply(state, request.request_id, ActionKind.SEAL, {})
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except ConcurrentUpdateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        case = get_case_store().get(state.case_id, state.case_version)
        return {
            "state": safe_state(state),
            "event": safe_event(result.event, case),
            "request_id": request.request_id,
        }

    return router
