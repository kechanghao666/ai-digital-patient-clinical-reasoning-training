from __future__ import annotations

import os
import sqlite3
from uuid import NAMESPACE_URL, uuid5
import re
import time
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .adapters import (
    PatientSelection,
    PatientTurnRequest,
    authorized_answer_or_fallback,
    diagnosis_leak_terms,
    render_selected_answer,
)
from .assessment_conditions import (
    conditions_for_new_session,
    model_descriptor_from_settings,
    project_conditions,
)
from . import exam_catalog
from .case_store import CaseStore
from .department_catalog import map_legacy_specialty
from .department_config import (
    DepartmentConfigError,
    config_path_for_case_store,
    load_department_config,
)
from .disclosure import classify_turn, non_fact_reply
from .history_coverage import history_coverage
from .patient_answers import FactFragment, fact_fragments
from .integration.feedback import FeedbackUnavailable
from .integration.config import data_directory
from .integration.nexent_client import NexentError
from .integration.runtime import IntegrationRuntime
from .integration.tools import validate_feedback_record
from .integration.turns import read_stats
from .turn_budget import read_budget as read_turn_budget
from .models import (
    ActionKind,
    ActionRequest,
    AppealRequest,
    AskRequest,
    CaseDefinition,
    DifferentialRequest,
    DiagnosisRequest,
    ExamState,
    ReviewStatus,
    SealRequest,
    ScoreSnapshot,
    SessionState,
    TreatmentRequest,
)
from .practice_pairing import comparison_rows, find_practice_pair
from .scoring import score_session, student_score_snapshot
from .teacher_api import build_router as build_teacher_router
from .teacher_todo_api import build_router as build_todo_router
from .teacher_feedback_api import build_router as build_feedback_review_router
from .teacher_score_api import build_router as build_score_review_router
from .teacher_dashboard_api import build_router as build_dashboard_router
from .teacher_export_api import build_router as build_export_router
from .export import ExportAudit
from .roster import build_router as build_roster_router, roster_for
from .state_machine import StateMachine
from .storage import ConcurrentUpdateError, SessionRepository
from .accounts import AccountStore, auth_mode, build_router as build_auth_router


ROOT = Path(__file__).resolve().parents[2]
CASE_STORE = CaseStore(ROOT / "cases", data_directory() / "teacher_cases")
REPOSITORY = SessionRepository(data_directory() / "app.db")
ACCOUNTS = AccountStore(data_directory() / "accounts.db")
EXPORT_AUDIT = ExportAudit(data_directory() / "accounts.db")
MACHINE = StateMachine(CASE_STORE, REPOSITORY)
RUNTIME = IntegrationRuntime()
app = FastAPI(title="AI数字病人临床思维训练", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8501", "http://127.0.0.1:8501"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _account(authorization: str | None) -> dict:
    user = ACCOUNTS.authenticate(authorization)
    if user.get("must_change_password"):
        raise HTTPException(status_code=403, detail="请先修改初始密码后再继续使用")
    return user


def current_owner(x_owner_id: str | None = Header(default=None), authorization: str | None = Header(default=None)) -> str:
    if authorization is not None or auth_mode() == "local":
        return _account(authorization)["id"]
    if not x_owner_id:
        raise HTTPException(status_code=401, detail="需要业务身份")
    if os.getenv("APP_ENV", "production").lower() == "development" and (
        x_owner_id.startswith("demo-") or x_owner_id.startswith("student-")
    ):
        return x_owner_id
    raise HTTPException(status_code=401, detail="需要经验证的业务身份；本地自填身份仅在 APP_ENV=development 时可用")


def _development() -> bool:
    return os.getenv("APP_ENV", "production").lower() == "development"


def _department_config():
    try:
        return load_department_config(config_path_for_case_store(CASE_STORE))
    except DepartmentConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _department_enabled(case: CaseDefinition, config) -> bool:
    department_code = case.department_code
    subspecialty_code = case.subspecialty_code
    if not department_code and not subspecialty_code:
        department_code, subspecialty_code = map_legacy_specialty(case.specialty)
    if not department_code or department_code not in config.enabled_departments:
        return False
    return not subspecialty_code or subspecialty_code in config.enabled_subspecialties


def current_teacher(x_owner_id: str | None = Header(default=None), authorization: str | None = Header(default=None)) -> str:
    if authorization is not None or auth_mode() == "local":
        user = _account(authorization)
        if user["role"] != "teacher":
            raise HTTPException(status_code=403, detail="需要教师角色")
        return user["id"]
    if not x_owner_id:
        raise HTTPException(status_code=401, detail="需要业务身份")
    if _development() and x_owner_id.startswith("teacher-"):
        return x_owner_id
    raise HTTPException(status_code=403, detail="需要教师角色；自填教师身份仅在本地演示模式可用")


def _hint_policy_of_task(task: dict | None) -> str:
    """Server-side hint policy for a training: formal exam ⇒ denied, always.

    The check lives here (not only in the UI) so a direct API call cannot bypass it; the
    frozen per-session record keeps the policy the training actually opened with.
    """
    mode = (task or {}).get("assessment_mode") or "practice"
    if mode == "exam":
        return "denied"
    return (task or {}).get("hint_policy") or "allowed"


def _freeze_assessment_conditions(state: SessionState, case: CaseDefinition | None,
                                  task: dict | None) -> dict:
    """Record the exam conditions once at first start; resumed trainings reuse the same row.

    Idempotent by session: an existing row is returned untouched, so a retry after a lost
    response cannot rewrite the recorded case/rubric/model.
    """
    existing = RUNTIME.assessment_conditions.get(state.session_id)
    if existing is not None:
        return existing
    if case is None:
        raise HTTPException(status_code=409, detail="训练引用的病例版本不可用，无法补记考核条件")
    conditions = conditions_for_new_session(
        state, case, task,
        hint_policy=_hint_policy_of_task(task),
        model_descriptor=model_descriptor_from_settings(RUNTIME.settings),
    )
    try:
        RUNTIME.assessment_conditions.save(state.session_id, state.owner_id, conditions)
    except ValueError:
        raise HTTPException(status_code=409, detail="该训练已按不同考核条件开训，请联系教师") from None
    return conditions


def _find_frozen_session(assignment_id: str, owner_id: str) -> tuple[str, dict] | None:
    """A start whose conditions committed but whose task link did not, for relinking."""
    return RUNTIME.assessment_conditions.find_session(assignment_id, owner_id)


app.include_router(build_auth_router(lambda: ACCOUNTS))
app.include_router(build_teacher_router(lambda: CASE_STORE, current_teacher, lambda: RUNTIME.knowledge,
                                        lambda: RUNTIME.case_training, lambda: ACCOUNTS))
app.include_router(build_feedback_review_router(lambda: REPOSITORY, lambda: CASE_STORE, lambda: RUNTIME, current_teacher,
                                               lambda: roster_for(ACCOUNTS)))
app.include_router(build_score_review_router(lambda: REPOSITORY, lambda: CASE_STORE, lambda: RUNTIME, current_teacher,
                                            lambda: roster_for(ACCOUNTS)))
app.include_router(build_todo_router(lambda: REPOSITORY, lambda: CASE_STORE, lambda: ACCOUNTS, current_teacher,
                                     lambda: roster_for(ACCOUNTS),
                                     lambda: RUNTIME.feedback_store, lambda: RUNTIME.appeals, lambda: RUNTIME.score_reviews))
app.include_router(build_dashboard_router(lambda: REPOSITORY, lambda: CASE_STORE, lambda: ACCOUNTS, current_teacher,
                                          lambda: roster_for(ACCOUNTS),
                                          lambda owner_ids, case_ids=None, date_from=None, date_to=None:
                                          read_stats(RUNTIME.settings.integration_db_path, owner_ids,
                                                     case_ids, date_from, date_to),
                                          lambda: read_turn_budget(ACCOUNTS.path), lambda: RUNTIME.score_reviews))
app.include_router(build_export_router(lambda: REPOSITORY, lambda: CASE_STORE, lambda: roster_for(ACCOUNTS),
                                       current_teacher, lambda: EXPORT_AUDIT))
app.include_router(build_roster_router(lambda: roster_for(ACCOUNTS), lambda: ACCOUNTS, lambda: REPOSITORY, lambda: CASE_STORE,
                                       current_teacher, current_owner, _development,
                                       lambda case_id, version: RUNTIME.case_training.is_stopped(case_id, version),
                                       lambda case: _department_enabled(case, _department_config()),
                                       _freeze_assessment_conditions,
                                       _find_frozen_session))


def _assignment_of_session(state: SessionState) -> dict | None:
    """The assignment a training belongs to, via the existing link table (read-only).

    Demo or legacy setups may not have created roster tables; that is not an error and must
    not block session_detail. Only an existing link is evidence of an exam task.
    """
    try:
        with ACCOUNTS.connect() as db:
            row = db.execute(
                "SELECT a.* FROM assignments a JOIN assignment_sessions s ON s.assignment_id=a.id "
                "WHERE s.session_id=? AND s.account_id=?",
                (state.session_id, state.owner_id),
            ).fetchone()
    except sqlite3.OperationalError as exc:
        if str(exc) in {"no such table: assignments", "no such table: assignment_sessions"}:
            return None
        raise
    return dict(row) if row else None


def get_state(session_id: str, owner_id: str) -> SessionState:
    try:
        return REPOSITORY.get(session_id, owner_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="会话不存在或无权访问") from exc


def _patient_profile(case: CaseDefinition) -> dict[str, Any]:
    """Age and sex already stated in the public target population; nothing hidden is derived."""
    match = re.search(r"(\d{1,3})岁(男|女)", case.target_population or "")
    return {"age": int(match.group(1)) if match else None, "sex": match.group(2) if match else None}


def safe_case(case: CaseDefinition) -> dict[str, Any]:
    return {
        "public_id": case.public_id,
        "version": case.version,
        "title": case.title,
        "specialty": case.specialty,
        "chief_complaint": case.chief_complaint,
        "review_status": case.review_status.value,
        "patient": _patient_profile(case),
    }


def safe_options(case: CaseDefinition) -> dict[str, Any]:
    """Fixed, case-configured choices for the student UI; no hidden or scoring data."""
    # The same hospital-wide catalogue for every case: the menu itself never hints at the answer.
    return {
        "exams": [
            {"exam_id": item["catalog_id"], "name": item["name"], "category": item["category"],
             "cost": item["cost"], "minutes": item["minutes"], "baseline": item["baseline"]}
            for item in exam_catalog.public_catalog(case)
        ],
        "treatments": [{"treatment_id": t.treatment_id, "name": t.name} for t in case.treatments],
        "differentials": [
            {"candidate_id": o.candidate_id, "label": o.label} for o in case.differential_options
        ],
    }


def safe_event(event, case: CaseDefinition | None = None) -> dict[str, Any]:
    result = event.result if isinstance(event.result, dict) else {}
    public_result = {
        key: value
        for key, value in result.items()
        if key in {
            "answer", "submitted", "planned", "executed", "state",
            "clinical_state", "advanced_minutes", "clinical_updates",
        }
    }
    if "ready_exam_ids" in result:
        public_result["exam_results"] = _ready_exam_results(result, case) if case else []
    if event.action == ActionKind.SUBMIT_DIAGNOSIS:
        public_result["diagnosis"] = str(event.payload.get("diagnosis", ""))
    elif event.action == ActionKind.SUBMIT_DIFFERENTIAL:
        public_result["candidates"] = _safe_differential(event.payload.get("candidates", []))
    elif event.action in {ActionKind.PLAN_TREATMENT, ActionKind.EXECUTE_TREATMENT}:
        public_result["treatment"] = _safe_treatment(event.payload)
    return {
        "event_id": event.event_id,
        "request_id": event.request_id,
        "seq": event.seq,
        "action": event.action.value,
        "intent": event.intent,
        "result": public_result,
        "sim_time": event.sim_time,
        "state_after": {
            key: value
            for key, value in event.state_after.items()
            if key in {"workflow", "clinical_state", "sim_time_minutes"}
        },
    }


def _safe_differential(candidates: Any) -> list[dict[str, Any]]:
    if not isinstance(candidates, list):
        return []
    safe = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        safe.append(
            {
                "candidate_id": str(candidate.get("candidate_id", "")),
                "supporting_evidence": [
                    str(value) for value in candidate.get("supporting_evidence", [])
                    if isinstance(value, str)
                ],
                "opposing_evidence": [
                    str(value) for value in candidate.get("opposing_evidence", [])
                    if isinstance(value, str)
                ],
                "evidence_event_ids": [
                    str(value) for value in candidate.get("evidence_event_ids", [])
                    if isinstance(value, str)
                ],
            }
        )
    return safe


def _safe_treatment(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    parameters = payload.get("parameters", {})
    return {
        "treatment_id": str(payload.get("treatment_id", "")),
        "parameters": parameters if isinstance(parameters, dict) else {},
        "confirm_execution": bool(payload.get("confirm_execution", False)),
    }


def safe_submissions(state: SessionState, case: CaseDefinition) -> dict[str, Any]:
    treatment = _safe_treatment(state.treatment_submission)
    if treatment.get("treatment_id"):
        names = {t.treatment_id: t.name for t in case.treatments}
        treatment["treatment_name"] = names.get(treatment["treatment_id"], treatment["treatment_id"])
    return {
        "diagnosis": (state.diagnosis_submission or {}).get("diagnosis"),
        "differential": _safe_differential((state.differential_submission or {}).get("candidates", [])),
        "treatment": treatment if treatment.get("treatment_id") else None,
    }


def _exam_name(case: CaseDefinition, exam_id: str) -> str:
    exam = next((e for e in case.exams if e.exam_id == exam_id), None)
    if exam is not None:
        return exam.standard_name
    entry = exam_catalog.find(exam_id)
    return entry.name if entry else "未命名检查"


def _exam_meta(case: CaseDefinition, exam_id: str) -> tuple[str, int, str | None]:
    """Category, cost and catalogue id for an order, matching the student catalogue by name or alias."""
    name = _exam_name(case, exam_id)
    entry = exam_catalog.find(exam_id) or exam_catalog.entry_for_name(name)
    return (entry.category, entry.cost, entry.catalog_id) if entry else ("其他", 100, None)


def _ready_exam_results(response: dict[str, Any], case: CaseDefinition) -> list[dict[str, Any]]:
    results = []
    for exam_id in response.get("ready_exam_ids", []):
        exam = next((e for e in case.exams if e.exam_id == exam_id), None)
        results.append({"name": _exam_name(case, exam_id),
                        "result": exam.result if exam is not None else exam_catalog.GENERIC_RESULT})
    return results


def safe_action_response(response: dict[str, Any], case: CaseDefinition) -> dict[str, Any]:
    result = {
        key: value
        for key, value in response.items()
        if key in {
            "submitted", "planned", "executed", "state", "clinical_state",
            "advanced_minutes", "clinical_updates", "sealed", "seal_seq",
        }
    }
    if "ready_exam_ids" in response:
        result["exam_results"] = _ready_exam_results(response, case)
        result["ready_exam_names"] = [_exam_name(case, exam_id) for exam_id in response["ready_exam_ids"]]
    return result


def _order_classification(case: CaseDefinition, order) -> str | None:
    if order.state == ExamState.NOT_CONFIGURED:
        return "not_provided"
    if order.state != ExamState.READY:
        return None
    if not any(exam.exam_id == order.exam_id for exam in case.exams):
        return "not_provided"
    result = (order.result or "").strip()
    if result in {"正常", "正常范围", "未见明显异常"}:
        return "normal"
    if result in {"明显升高", "明显降低"} or result.endswith(("（偏低）", "（偏高）")):
        return "abnormal"
    return "undeterminable"


def safe_state(state: SessionState) -> dict[str, Any]:
    case = CASE_STORE.get(state.case_id, state.case_version)
    metas = [_exam_meta(case, order.exam_id) for order in state.orders]
    return {
        "exam_cost_total": sum(meta[1] for meta in metas),
        "session_id": state.session_id,
        "workflow": state.workflow.value,
        "clinical_state": state.clinical_state.value,
        "sim_time_minutes": state.sim_time_minutes,
        "case_notes": state.case_notes,
        "submissions": safe_submissions(state, case),
        "disclosed_fact_count": len(state.disclosed_fact_ids),
        "clinical_updates": list(state.clinical_updates),
        "orders": [
            {
                "state": order.state.value,
                "exam_name": _exam_name(case, order.exam_id),
                "category": meta[0],
                "cost": meta[1],
                "catalog_id": meta[2],
                "ordered_sim_time": order.ordered_sim_time,
                "sample_sim_time": order.sample_sim_time,
                "return_sim_time": order.return_sim_time,
                "result": (exam_catalog.GENERIC_RESULT if order.result == exam_catalog.LEGACY_GENERIC_RESULT
                           and exam_catalog.find(order.exam_id) else order.result),
                "classification": _order_classification(case, order),
                "viewed": order.viewed,
            }
            for order, meta in zip(state.orders, metas)
        ],
        "events": [safe_event(event, case) for event in state.events],
        "sealed": state.sealed,
        "seal_seq": state.seal_seq,
        "seal_sim_time": state.seal_sim_time,
        "state_version": state.state_version,
    }


def _nexent_http_error(exc: NexentError) -> HTTPException:
    if exc.kind == "state_changed":
        return HTTPException(status_code=409, detail="训练状态已更新，请刷新后重试")
    if exc.kind == "timeout":
        return HTTPException(status_code=504, detail="患者智能体响应超时，本次提问未记录，可用原请求重试")
    if exc.kind == "conflict":
        return HTTPException(status_code=429, detail="患者智能体繁忙，本次提问未记录，请稍后重试")
    return HTTPException(status_code=502, detail="患者智能体暂不可用，本次提问未记录")


@app.get("/health")
def health() -> dict:
    settings = RUNTIME.settings
    patient_agent = (
        (settings.patient_agent_single or settings.patient_agent_name)
        if settings.patient_protocol == "single"
        else settings.patient_agent_name
    )
    return {
        "status": "ok",
        "patient_adapter": settings.mode,
        "patient_protocol": settings.patient_protocol,
        "feedback_protocol": settings.feedback_protocol,
        "patient_agent": patient_agent,
        "feedback_agent": settings.feedback_agent_name,
    }


@app.get("/api/cases")
def list_cases(_: str = Depends(current_owner)) -> list[dict]:
    config = _department_config()
    listed = CASE_STORE.list_public(
        include_unpublished=_development(),
        available=lambda case: (
            not RUNTIME.case_training.is_stopped(case.case_id, case.version)
            and _department_enabled(case, config)
        ),
    )
    for item in listed:
        try:
            item["patient"] = _patient_profile(CASE_STORE.resolve_for_student(item["public_id"], _development()))
        except KeyError:
            item["patient"] = {"age": None, "sex": None}
    return listed


@app.get("/api/department-catalog")
def student_department_catalog(_: str = Depends(current_owner)) -> dict:
    """仅返回已启用且有当前可训练病例的科室/亚专科。"""
    from .department_catalog import catalog_for_student

    config = _department_config()
    listed = CASE_STORE.list_public(
        include_unpublished=_development(),
        available=lambda case: (
            not RUNTIME.case_training.is_stopped(case.case_id, case.version)
            and _department_enabled(case, config)
        ),
    )

    has_cases: set[tuple[str | None, str | None]] = set()
    for item in listed:
        dept = item.get("department_code")
        subsp = item.get("subspecialty_code")
        if dept or subsp:
            has_cases.add((dept, subsp))

    catalog = catalog_for_student(has_cases)
    return {**catalog, "configured": config.configured}


@app.post("/api/sessions")
def create_session(case_id: str, owner_id: str = Depends(current_owner)) -> dict:
    try:
        case = CASE_STORE.resolve_for_student(case_id, include_unpublished=_development())
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="病例不存在") from exc
    if RUNTIME.case_training.is_stopped(case.case_id, case.version):
        # Resolve the newest published version first, then refuse. Do not fall back to an older
        # published version of the same public id.
        raise HTTPException(status_code=409, detail="该病例版本已停止接受新训练，请联系教师重新选版")
    if not _department_enabled(case, _department_config()):
        raise HTTPException(status_code=409, detail="该病例所属科室或亚专科未启用，暂不可开始新训练")
    state = SessionState(owner_id=owner_id, case_id=case.case_id, case_version=case.version)
    REPOSITORY.create(state)
    return {
        "session_id": state.session_id,
        "case": safe_case(case),
        "options": safe_options(case),
        "state": safe_state(state),
    }


@app.get("/api/sessions")
def list_sessions(owner_id: str = Depends(current_owner)) -> list[dict]:
    result = []
    for state in REPOSITORY.list_for_owner(owner_id):
        case = CASE_STORE.get(state.case_id, state.case_version)
        feedback = RUNTIME.feedback_store.effective(state.session_id, owner_id) if state.sealed else None
        feedback_status = (
            "none" if feedback is None
            else "pending_teacher_review" if feedback.get("source") == "nexent"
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


def _session_hint_policy(state: SessionState) -> str:
    """The hint policy this training opened with, from the frozen record.

    A training without a frozen record (library or legacy sessions) reads as allowed: practice
    is the repository's default mode, and inventing an exam policy for old data would be the
    reverse fabrication. If the record is missing but the training is linked to a formal-exam
    task, the task still governs: an interrupted conditions write must never open hints.
    """
    conditions = RUNTIME.assessment_conditions.get(state.session_id)
    if conditions is not None and (conditions.get("hint_policy") or "allowed") == "denied":
        return "denied"
    # The task governs otherwise: a formal exam is denied even if a partial/legacy conditions
    # row says allowed, and a practice task keeps its own allowed/denied choice.
    return _hint_policy_of_task(_assignment_of_session(state))


def _coverage_for_session(state: SessionState, hint_policy: str | None = None) -> dict[str, Any]:
    """History-structure coverage with hints stripped when the training denies hints.

    Withhold the checklist during the exam and expose it in the sealed review.
    """
    coverage = history_coverage(state.events)
    if state.sealed or (hint_policy or _session_hint_policy(state)) != "denied":
        return coverage
    coverage = dict(coverage)
    coverage["domains"] = []
    coverage["hpi_elements"] = []
    coverage["hint_denied"] = True
    coverage["notice"] = "正式考核口径：问诊结构提示已按开训条件在服务端关闭。"
    return coverage


@app.get("/api/sessions/{session_id}")
def session_detail(session_id: str, owner_id: str = Depends(current_owner)) -> dict:
    state = get_state(session_id, owner_id)
    case = CASE_STORE.get(state.case_id, state.case_version)
    policy = _session_hint_policy(state)
    return {"state": safe_state(state), "case": safe_case(case), "options": safe_options(case),
            "history_coverage": _coverage_for_session(state, policy),
            "reasoning_efforts": [] if policy == "denied" else RUNTIME.settings.efforts(),
            "assessment": project_conditions(RUNTIME.assessment_conditions.get(state.session_id),
                                             audience="student", sealed=state.sealed,
                                             hint_denied=policy == "denied")}


@app.get("/api/sessions/{session_id}/practice-targets")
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
    case = CASE_STORE.get(state.case_id, state.case_version)
    snapshot = state.score_snapshot or score_session(state, case)
    config = _department_config()

    def _available(other: CaseDefinition) -> bool:
        return (other.review_status == ReviewStatus.PUBLISHED
                and not RUNTIME.case_training.is_stopped(other.case_id, other.version)
                and _department_enabled(other, config))

    candidates = [CASE_STORE.resolve_for_student(c["public_id"], include_unpublished=False)
                  for c in CASE_STORE.list_public(include_unpublished=False, available=_available)]
    snapshot = student_score_snapshot(snapshot, case)
    protected = diagnosis_leak_terms(case)
    lost = [item for item in snapshot.items if item.score < item.max_score]
    lost.sort(key=lambda i: (i.max_score - i.score), reverse=True)
    targets = []
    for item in lost:  # the three biggest lost items keep the target list actionable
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


@app.post("/api/sessions/{session_id}/practice")
def start_practice(session_id: str, item_id: str, public_id: str, version: int, request: SealRequest,
                   owner_id: str = Depends(current_owner)) -> dict:
    # A lost response or a concurrent retry must return the same child training.
    child_id = str(uuid5(NAMESPACE_URL, SessionRepository.hash_payload(
        [owner_id, session_id, item_id, public_id, version, request.request_id])))
    try:
        return {"session_id": REPOSITORY.get(child_id, owner_id).session_id}
    except KeyError:
        pass
    targets = practice_targets(session_id, owner_id)["targets"]
    pair = next((t["pair"] for t in targets if t["item_id"] == item_id), None)
    if not pair or (pair["public_id"], pair["version"]) != (public_id, version):
        raise HTTPException(409, "配对目标或发布版本已改变，请刷新")
    case = CASE_STORE.resolve_for_student(public_id, include_unpublished=False)
    if case.version != version:
        raise HTTPException(409, "配对病例已有新版本，请刷新")
    state = SessionState(session_id=child_id, owner_id=owner_id, case_id=case.case_id, case_version=version,
                         practice_origin=session_id, practice_item=item_id)
    try:
        REPOSITORY.create(state)
    except sqlite3.IntegrityError:
        if REPOSITORY.get(child_id, owner_id).practice_origin != session_id:
            raise
    return {"session_id": state.session_id}


@app.get("/api/sessions/{session_id}/practice-comparison")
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
    case = CASE_STORE.get(state.case_id, state.case_version)
    other_case = CASE_STORE.get(other_state.case_id, other_state.case_version)
    if case.case_id == other_case.case_id:
        raise HTTPException(status_code=422, detail="同一病例的两次重练不构成配对对照，请选择不同病例的训练")
    if other_state.practice_origin != session_id:
        raise HTTPException(422, "请选择从本次失分目标开启的配对训练")
    snapshot = state.score_snapshot or score_session(state, case)
    other_snapshot = other_state.score_snapshot or score_session(other_state, other_case)
    reviews = RUNTIME.score_reviews.list(session_id, owner_id)
    other_reviews = RUNTIME.score_reviews.list(other, owner_id)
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


@app.post("/api/sessions/{session_id}/ask")
def ask(session_id: str, request: AskRequest, owner_id: str = Depends(current_owner)) -> dict:
    started = time.monotonic()
    # Monotonic stage stamps for this request, all in the API process on one clock. These mark when
    # this handler reached a point, not when an upstream event happened: "adapter_returned" is when
    # the patient adapter returned (after the model run and turn finalize), NOT when the model's
    # selection committed. MCP samples around commit use its own wall clock; turn_calls.at is a later audit sample.
    stage_ms: dict[str, int] = {"request_entry": 0}

    def mark(stage: str) -> None:
        stage_ms[stage] = int((time.monotonic() - started) * 1000)

    state = get_state(session_id, owner_id)
    case = CASE_STORE.get(state.case_id, state.case_version)
    visible, turn_kind = classify_turn(state, request.question, case.facts)
    mark("classified")
    before = state.model_copy(deep=True)
    try:
        result = MACHINE._check_request(state, request.request_id, {"action": "ask", "question": request.question})
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if result is not None:
        event = next(event for event in state.events if event.request_id == request.request_id)
        if event.result.get("requested_effort") != request.reasoning_effort:
            raise HTTPException(status_code=409, detail="同一问诊请求不能更换推理档")
        return {"answer": event.result.get("answer", ""), "event": safe_event(event, case),
                "timing": {"replayed": True, "answer_validated_ms": None,
                           "api_ready_ms": int((time.monotonic() - started) * 1000)}}
    if state.sealed:
        raise HTTPException(status_code=409, detail="session is sealed")
    if request.reasoning_effort is not None and (
        request.reasoning_effort not in RUNTIME.settings.efforts() or _session_hint_policy(state) == "denied"
    ):
        raise HTTPException(status_code=422, detail="当前训练不支持此推理档")
    if visible:
        if _session_hint_policy(state) == "denied":
            frozen = (RUNTIME.assessment_conditions.get(state.session_id) or {}).get("model") or {}
            if "default_model_id" in frozen and frozen != model_descriptor_from_settings(RUNTIME.settings):
                raise HTTPException(status_code=409, detail="考核模型配置已变化，请联系教师恢复开训配置")
        turn_request = PatientTurnRequest(
            reasoning_effort=request.reasoning_effort or RUNTIME.settings.default_effort(),
            owner_id=state.owner_id,
            session_id=state.session_id,
            case_id=state.case_id,
            case_version=state.case_version,
            request_id=request.request_id,
            state_version=state.state_version,
            question=request.question,
            candidates=tuple(visible),
        )
        try:
            selection = RUNTIME.patient_adapter().select_facts(turn_request)
        except NexentError as exc:
            raise _nexent_http_error(exc) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail="患者适配器暂不可用") from exc
    else:
        selection = PatientSelection(fact_ids=[], source="local_no_candidates")
    mark("adapter_returned")
    prior_answer_atoms = {
        atom_id
        for previous_event in state.events
        if previous_event.action == ActionKind.ASK
        for atom_id in previous_event.result.get("answer_atom_ids", [])
    }
    selected, rendered = render_selected_answer(
        visible, selection.fact_ids, request.question, prior_answer_atoms
    )
    if not visible:
        # Fixed, fact-free reply (greeting, diagnosis request, or an unrecorded detail).
        rendered = non_fact_reply(request.question, turn_kind) or rendered
    answer, selected_fact_ids, was_fallback = authorized_answer_or_fallback(rendered, selected, case)
    answer_validated_ms = int((time.monotonic() - started) * 1000)
    mark("validated")
    selection.trace["answer_validated_ms"] = answer_validated_ms
    was_fallback = was_fallback or (bool(visible) and not selected)
    answer_atom_ids = [
        fragment.atom_id for fragment in selected if isinstance(fragment, FactFragment)
    ] if not was_fallback else []
    learned_atoms = prior_answer_atoms | set(answer_atom_ids)
    atoms_by_fact = {
        fact.fact_id: {fragment.atom_id for fragment in fact_fragments(fact)}
        for fact in case.facts
    }
    final_fact_ids = [
        fact_id for fact_id in selected_fact_ids
        if atoms_by_fact.get(fact_id) and atoms_by_fact[fact_id].issubset(learned_atoms)
    ]
    state.disclosed_fact_ids.extend(
        fact_id for fact_id in final_fact_ids if fact_id not in state.disclosed_fact_ids
    )
    event = MACHINE._append(
        state,
        request.request_id,
        ActionKind.ASK,
        {"question": request.question, "matched_fact_ids": final_fact_ids, "fallback": was_fallback},
        {
            "answer": answer,
            "fact_ids": final_fact_ids,
            "answer_atom_ids": answer_atom_ids,
            "fallback": was_fallback,
            "turn_kind": turn_kind if answer_atom_ids or not visible else "fallback",
            "adapter": {"source": selection.source, "trace": selection.trace},
            "requested_effort": request.reasoning_effort,
            "server_stage_ms": stage_ms,
        },
        intent=request.question,
        fact_ids=final_fact_ids,
        before={
            "workflow": before.workflow.value,
            "clinical_state": before.clinical_state.value,
            "sim_time_minutes": before.sim_time_minutes,
            "state_version": before.state_version,
        },
    )
    try:
        REPOSITORY.save(state, expected_version=before.state_version)
    except ConcurrentUpdateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    mark("saved")
    return {
        "answer": answer,
        "event": safe_event(event, case),
        "disclosed_fact_count": len(final_fact_ids),
        "timing": {"replayed": False, "answer_validated_ms": answer_validated_ms,
                   "api_ready_ms": int((time.monotonic() - started) * 1000),
                   "stages": stage_ms},
    }


@app.post("/api/sessions/{session_id}/action")
def action(session_id: str, request: ActionRequest, owner_id: str = Depends(current_owner)) -> dict:
    state = get_state(session_id, owner_id)
    case = CASE_STORE.get(state.case_id, state.case_version)
    try:
        result = MACHINE.apply(state, request.request_id, request.action, request.payload)
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ConcurrentUpdateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "response": safe_action_response(result.response, case),
        "event": safe_event(result.event, case),
        "state": safe_state(state),
    }


@app.post("/api/sessions/{session_id}/differential")
def differential(session_id: str, request: DifferentialRequest, owner_id: str = Depends(current_owner)) -> dict:
    state = get_state(session_id, owner_id)
    return action(
        session_id,
        ActionRequest(
            request_id=request.request_id,
            action=ActionKind.SUBMIT_DIFFERENTIAL,
            payload={"candidates": [candidate.model_dump() for candidate in request.candidates]},
        ),
        owner_id,
    )


@app.post("/api/sessions/{session_id}/diagnosis")
def diagnosis(session_id: str, request: DiagnosisRequest, owner_id: str = Depends(current_owner)) -> dict:
    state = get_state(session_id, owner_id)
    return action(
        session_id,
        ActionRequest(
            request_id=request.request_id,
            action=ActionKind.SUBMIT_DIAGNOSIS,
            payload={"diagnosis": request.diagnosis},
        ),
        owner_id,
    )


@app.post("/api/sessions/{session_id}/treatment")
def treatment(session_id: str, request: TreatmentRequest, owner_id: str = Depends(current_owner)) -> dict:
    state = get_state(session_id, owner_id)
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


@app.post("/api/sessions/{session_id}/seal")
def seal(session_id: str, request: SealRequest, owner_id: str = Depends(current_owner)) -> dict:
    state = get_state(session_id, owner_id)
    try:
        result = MACHINE.apply(state, request.request_id, ActionKind.SEAL, {})
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ConcurrentUpdateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    case = CASE_STORE.get(state.case_id, state.case_version)
    return {
        "state": safe_state(state),
        "event": safe_event(result.event, case),
        "request_id": request.request_id,
    }


@app.post("/api/sessions/{session_id}/feedback")
def feedback(session_id: str, request: SealRequest, owner_id: str = Depends(current_owner)) -> dict:
    state = get_state(session_id, owner_id)
    if not state.sealed:
        raise HTTPException(status_code=409, detail="提交训练后才能生成反馈")
    case = CASE_STORE.get(state.case_id, state.case_version)
    try:
        return _public_feedback(RUNTIME.feedback_service.get_or_generate(state, case, request.request_id), state, case)
    except FeedbackUnavailable as exc:
        status = 504 if exc.kind == "timeout" else 502
        raise HTTPException(status_code=status, detail=str(exc)) from exc


@app.get("/api/sessions/{session_id}/feedback")
def get_feedback(session_id: str, owner_id: str = Depends(current_owner)) -> dict:
    state = get_state(session_id, owner_id)
    if not state.sealed:
        raise HTTPException(status_code=409, detail="提交训练后才能查看反馈")
    stored = RUNTIME.feedback_store.effective(session_id, owner_id)
    if stored is None:
        raise HTTPException(status_code=404, detail="反馈尚未生成")
    return _public_feedback(stored, state, CASE_STORE.get(state.case_id, state.case_version))


def _public_feedback(stored: dict[str, Any], state: SessionState, case: CaseDefinition) -> dict[str, Any]:
    checked = validate_feedback_record(stored, state, case, RUNTIME.knowledge)
    if isinstance(checked, str):
        raise HTTPException(status_code=409, detail="已存反馈不符合当前五环节与安全规则，请教师复核；原记录保持不变。")
    items, saved_entries = checked
    if stored["source"] == "nexent":
        return {
            "source": "nexent", "review_status": "pending_teacher_review", "review_revision": 0,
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
        "basis_coverage": {key: value for key, value in RUNTIME.knowledge.coverage(case.case_id, case.version).items()
                           if key in {"status", "missing_clinical_stages", "notice"}},
        "notice": "反馈基于原封存规则评分，教师评分裁定独立展示；反馈与教学依据均为未经医学审核的教学草稿。",
    }


@app.get("/api/sessions/{session_id}/score")
def score(session_id: str, owner_id: str = Depends(current_owner)) -> dict:
    state = get_state(session_id, owner_id)
    if not state.sealed:
        raise HTTPException(status_code=409, detail="提交训练后才能评分")
    case = CASE_STORE.get(state.case_id, state.case_version)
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


@app.get("/api/sessions/{session_id}/score-review")
def score_review(session_id: str, owner_id: str = Depends(current_owner)) -> dict:
    state = get_state(session_id, owner_id)
    if not state.sealed:
        raise HTTPException(status_code=409, detail="提交训练后才能查看评分裁定")
    reviews = RUNTIME.score_reviews.list(session_id, owner_id)
    if not reviews:
        raise HTTPException(status_code=404, detail="尚无教师评分裁定")
    latest = reviews[-1]
    case = CASE_STORE.get(state.case_id, state.case_version)
    snapshot = ScoreSnapshot.model_validate(latest["snapshot"])
    return {"revision": latest["revision"], "created_at": latest["created_at"],
            "reviewed_score": student_score_snapshot(snapshot, case).model_dump(mode="json"),
            "notice": "教师裁定为独立的教学复核结果；原规则评分与反馈保留，不属于医学审核或正式评测。"}


@app.post("/api/sessions/{session_id}/appeal")
def submit_appeal(session_id: str, request: AppealRequest, owner_id: str = Depends(current_owner)) -> dict:
    """A student challenges lost score items on their own sealed training.

    The appeal is append-only: it never edits the sealed score, and a teacher resolves it by
    saving an independent score-review revision. Only lost items may be appealed and the
    referenced evidence must come from this training's own events.
    """
    state = get_state(session_id, owner_id)
    if not state.sealed:
        raise HTTPException(status_code=409, detail="提交训练后才能对评分提出异议")
    case = CASE_STORE.get(state.case_id, state.case_version)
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
        appeal = RUNTIME.appeals.submit(
            session_id, owner_id, request.request_id,
            list(dict.fromkeys(request.item_ids)), request.message.strip(),
            list(dict.fromkeys(request.evidence_event_ids)),
        )
    except ConcurrentUpdateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"appeal": appeal,
            "notice": "异议已提交给教师。原封存评分保持不变，教师裁定后在本页显示结论。"}


@app.get("/api/sessions/{session_id}/appeals")
def list_appeals(session_id: str, owner_id: str = Depends(current_owner)) -> dict:
    """The student's own appeals on this training, with their resolution status."""
    state = get_state(session_id, owner_id)
    appeals = RUNTIME.appeals.list_for_session(session_id, owner_id)
    resolved = [appeal for appeal in appeals if appeal["resolved_revision"] is not None]
    if resolved:
        case = CASE_STORE.get(state.case_id, state.case_version)
        reviews = {r["revision"]: r for r in RUNTIME.score_reviews.list(session_id, owner_id)}
        for appeal in resolved:
            review = reviews[appeal["resolved_revision"]]
            snapshot = student_score_snapshot(ScoreSnapshot.model_validate(review["snapshot"]), case)
            appeal["decisions"] = [item.model_dump(include={"item_id", "score", "max_score", "reason"})
                                   for item in snapshot.items if item.item_id in appeal["item_ids"]]
    return {"appeals": appeals}


# The React front end (web/dist) is served from the same origin; registered last so every
# /api and /health route above takes precedence. Absent build output simply disables it.
def _mount_web() -> None:
    from pathlib import Path as _Path

    from fastapi.responses import JSONResponse
    from fastapi.staticfiles import StaticFiles

    class WebFiles(StaticFiles):
        """Static SPA files; unknown API paths and non-GET methods keep plain JSON 404 semantics."""

        async def __call__(self, scope, receive, send):
            path = scope.get("path", "")
            if scope["type"] == "http" and (path.startswith("/api/") or path == "/api"
                                            or scope.get("method") not in {"GET", "HEAD"}):
                await JSONResponse({"detail": "Not Found"}, status_code=404)(scope, receive, send)
                return
            await super().__call__(scope, receive, send)

    configured = os.getenv("WEB_DIST_DIR")
    dist = _Path(configured) if configured else _Path(__file__).resolve().parents[2] / "web" / "dist"
    if (dist / "index.html").is_file():
        app.mount("/", WebFiles(directory=dist, html=True), name="web")


_mount_web()
