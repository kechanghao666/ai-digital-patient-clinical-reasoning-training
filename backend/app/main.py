from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .adapters import authorized_answer_or_fallback
from .assessment_conditions import (
    conditions_for_new_session,
    model_descriptor_from_settings,
)
from . import exam_catalog
from .case_store import CaseStore
from .student_submissions import safe_submissions
from .student_views import (
    _patient_profile,
    safe_case,
    safe_options,
    safe_event,
    _exam_name,
    _exam_meta,
    _ready_exam_results,
    safe_action_response,
    _order_classification,
)
from .department_catalog import map_legacy_specialty
from .department_config import (
    DepartmentConfigError,
    config_path_for_case_store,
    load_department_config,
)
from .integration.config import data_directory
from .integration.runtime import IntegrationRuntime
from .integration.turns import read_stats
from .turn_budget import read_budget as read_turn_budget
from .models import (
    CaseDefinition,
    SessionState,
)
from .scoring import score_session
from .training_api import build_router as build_training_router
from .ask_api import build_router as build_ask_router
from .voice_api import build_router as build_voice_router
from .student_score_api import build_router as build_student_score_router
from .practice_api import build_router as build_practice_router
from .student_feedback_api import build_router as build_student_feedback_router
from .student_appeal_api import build_router as build_appeal_router
from .teacher_api import build_router as build_teacher_router
from .teacher_todo_api import build_router as build_todo_router
from .teacher_feedback_api import build_router as build_feedback_review_router
from .teacher_score_api import build_router as build_score_review_router
from .teacher_dashboard_api import build_router as build_dashboard_router
from .teacher_export_api import build_router as build_export_router
from .export import ExportAudit
from .roster import build_router as build_roster_router, roster_for
from .state_machine import StateMachine
from .storage import SessionRepository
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


@app.get("/health")
def health() -> dict:
    settings = RUNTIME.settings
    return {
        "status": "ok",
        "patient_adapter": settings.mode,
        "patient_protocol": settings.patient_protocol,
        "feedback_protocol": settings.feedback_protocol,
        "patient_agent": settings.effective_patient_agent,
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


app.include_router(build_training_router(
    get_state, lambda: CASE_STORE, lambda: REPOSITORY, lambda: MACHINE, lambda: RUNTIME,
    current_owner, development=_development,
    department_enabled=lambda case: _department_enabled(case, _department_config()),
    session_hint_policy=_session_hint_policy, safe_case=safe_case, safe_options=safe_options,
    safe_state=safe_state, safe_event=safe_event, safe_action_response=safe_action_response,
))
app.include_router(build_voice_router(
    get_state, current_owner, lambda state: _patient_profile(CASE_STORE.get(state.case_id, state.case_version)),
))
app.include_router(build_ask_router(
    get_state, lambda: CASE_STORE, lambda: REPOSITORY, lambda: MACHINE, lambda: RUNTIME,
    current_owner, _session_hint_policy, safe_event,
    lambda *args: authorized_answer_or_fallback(*args),
))
app.include_router(build_student_score_router(
    get_state, lambda: CASE_STORE, lambda: RUNTIME, current_owner,
    lambda state, case: score_session(state, case),
))
app.include_router(build_appeal_router(get_state, lambda: CASE_STORE, lambda: RUNTIME, current_owner))
app.include_router(build_practice_router(get_state, lambda: CASE_STORE, lambda: REPOSITORY,
                                         lambda: RUNTIME, current_owner, _department_config,
                                         _department_enabled))
app.include_router(build_student_feedback_router(get_state, lambda: CASE_STORE, lambda: RUNTIME,
                                                  current_owner))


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
