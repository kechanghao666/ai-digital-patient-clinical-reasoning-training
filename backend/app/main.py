from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .adapters import authorized_answer_or_fallback
from .assessment_conditions import model_descriptor_from_settings
from .identity import _development, identity_dependencies
from .training_conditions import TrainingConditions
from . import library_api
from .case_store import CaseStore
from .student_views import (
    project_state,
    _patient_profile,
    safe_case,
    safe_options,
    safe_event,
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
from .accounts import AccountStore, build_router as build_auth_router


ROOT = Path(__file__).resolve().parents[2]
CASE_STORE = CaseStore(ROOT / "cases", data_directory() / "teacher_cases", extended=True)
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


def _department_config():
    try:
        config = load_department_config(config_path_for_case_store(CASE_STORE))
        if not config.configured and os.getenv("APP_SYNTHETIC_PRACTICE") == "starter":
            from .department_config import DepartmentConfig
            # A virtual starter course; never create or overwrite a school's directory.
            return DepartmentConfig(frozenset({"03", "04", "05", "07", "12"}),
                                    frozenset({"03.02", "04.05", "05.03", "07.04", "12.01"}),
                                    configured=False, updated_by="starter-course")
        return config
    except DepartmentConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _department_enabled(case: CaseDefinition, config) -> bool:
    if not config.configured and config.updated_by == "starter-course" and not CASE_STORE.practice_case(case):
        return False
    department_code = case.department_code
    subspecialty_code = case.subspecialty_code
    if not department_code and not subspecialty_code:
        department_code, subspecialty_code = map_legacy_specialty(case.specialty)
    if not department_code or department_code not in config.enabled_departments:
        return False
    return not subspecialty_code or subspecialty_code in config.enabled_subspecialties


current_owner, current_teacher = identity_dependencies(lambda: ACCOUNTS)
conditions = TrainingConditions(lambda: RUNTIME, lambda: ACCOUNTS)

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
                                       conditions.freeze_assessment_conditions,
                                       conditions.find_frozen_session, practice_enabled=lambda: _practice_enabled(),
                                       get_reviews=lambda: RUNTIME.score_reviews))


def get_state(session_id: str, owner_id: str) -> SessionState:
    try:
        return REPOSITORY.get(session_id, owner_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="会话不存在或无权访问") from exc


def safe_state(state: SessionState) -> dict[str, Any]:
    return project_state(state, CASE_STORE.for_session(state))


@app.get("/health")
def health() -> dict:
    settings = RUNTIME.settings
    return {
        "status": "ok",
        "patient_adapter": settings.mode,
        "role_configuration": {role: settings.role_mode(role) for role in ("patient", "feedback")},
        "patient_protocol": "direct" if settings.mode == "spark" else settings.patient_protocol,
        "feedback_protocol": "direct" if settings.mode == "spark" else settings.feedback_protocol,
        "patient_agent": settings.agent_for("patient", settings.default_effort()),
        "feedback_agent": settings.agent_for("feedback", settings.default_effort()),
    }


def _practice_enabled():
    setting = os.getenv("APP_SYNTHETIC_PRACTICE")
    return setting == "1" or (setting == "starter" and not _department_config().configured)


def _available_cases(config):
    return CASE_STORE.list_public(
        include_unpublished=_development(), practice=_practice_enabled(),
        available=lambda case: (not RUNTIME.case_training.is_stopped(case.case_id, case.version)
                                and _department_enabled(case, config)),
    )


app.include_router(library_api.build_router(
    current_owner, lambda: RUNTIME.settings, _department_config, _available_cases,
    lambda public_id: CASE_STORE.resolve_for_student(public_id, _development(), practice=_practice_enabled()),
    lambda case: CASE_STORE.practice_case(case) and case.version == 5
    and not RUNTIME.case_training.is_stopped(case.case_id, 4),
    lambda case: CASE_STORE.has_challenge(case)
    and not RUNTIME.case_training.is_stopped(case.case_id, 6),
    variant=lambda cid, version: CASE_STORE.get(cid, version),
))


app.include_router(build_training_router(
    get_state, lambda: CASE_STORE, lambda: REPOSITORY, lambda: MACHINE, lambda: RUNTIME,
    current_owner, development=_development, practice=_practice_enabled,
    department_enabled=lambda case: _department_enabled(case, _department_config()),
    session_hint_policy=conditions.session_hint_policy, instant_reports=conditions.instant_reports, safe_case=safe_case, safe_options=safe_options,
    safe_state=safe_state, safe_event=safe_event, safe_action_response=safe_action_response,
))
app.include_router(build_voice_router(
    get_state, current_owner, lambda state: _patient_profile(CASE_STORE.for_session(state)),
))
app.include_router(build_ask_router(
    get_state, lambda: CASE_STORE, lambda: REPOSITORY, lambda: MACHINE, lambda: RUNTIME,
    current_owner, conditions.session_hint_policy, safe_event,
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
