"""Link a training to its original assignment and enforce the frozen exam policy."""
from __future__ import annotations

import sqlite3
from typing import Callable

from fastapi import HTTPException

from .accounts import AccountStore
from .assessment_conditions import conditions_for_new_session, model_descriptor_from_settings
from .integration.runtime import IntegrationRuntime
from .models import CaseDefinition, SessionState


def _hint_policy_of_task(task: dict | None) -> str:
    """Server-side hint policy for a training: formal exam ⇒ denied, always.

    The check lives here (not only in the UI) so a direct API call cannot bypass it; the
    frozen per-session record keeps the policy the training actually opened with.
    """
    mode = (task or {}).get("assessment_mode") or "practice"
    if mode == "exam":
        return "denied"
    return (task or {}).get("hint_policy") or "allowed"


class TrainingConditions:
    def __init__(self, runtime: Callable[[], IntegrationRuntime], accounts: Callable[[], AccountStore]):
        self.runtime = runtime
        self.accounts = accounts

    def freeze_assessment_conditions(self, state: SessionState, case: CaseDefinition | None,
                                      task: dict | None) -> dict:
        """Record the exam conditions once at first start; resumed trainings reuse the same row.

        Idempotent by session: an existing row is returned untouched, so a retry after a lost
        response cannot rewrite the recorded case/rubric/model.
        """
        runtime = self.runtime()
        existing = runtime.assessment_conditions.get(state.session_id)
        if existing is not None:
            return existing
        if case is None:
            raise HTTPException(status_code=409, detail="训练引用的病例版本不可用，无法补记考核条件")
        conditions = conditions_for_new_session(
            state, case, task,
            hint_policy=_hint_policy_of_task(task),
            model_descriptor=model_descriptor_from_settings(runtime.settings),
        )
        try:
            runtime.assessment_conditions.save(state.session_id, state.owner_id, conditions)
        except ValueError:
            raise HTTPException(status_code=409, detail="该训练已按不同考核条件开训，请联系教师") from None
        return conditions


    def find_frozen_session(self, assignment_id: str, owner_id: str) -> tuple[str, dict] | None:
        """A start whose conditions committed but whose task link did not, for relinking."""
        return self.runtime().assessment_conditions.find_session(assignment_id, owner_id)

    def assignment_of_session(self, state: SessionState) -> dict | None:
        """The assignment a training belongs to, via the existing link table (read-only).

        Demo or legacy setups may not have created roster tables; that is not an error and must
        not block session_detail. Only an existing link is evidence of an exam task.
        """
        try:
            with self.accounts().connect() as db:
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

    def instant_reports(self, state: SessionState) -> bool:
        frozen = self.runtime().assessment_conditions.get(state.session_id) or {}
        if frozen.get("assessment_mode") == "exam":
            return False
        return (self.assignment_of_session(state) or {}).get("assessment_mode") != "exam"

    def session_hint_policy(self, state: SessionState) -> str:
        """The hint policy this training opened with, from the frozen record.

        A training without a frozen record (library or legacy sessions) reads as allowed: practice
        is the repository's default mode, and inventing an exam policy for old data would be the
        reverse fabrication. If the record is missing but the training is linked to a formal-exam
        task, the task still governs: an interrupted conditions write must never open hints.
        """
        conditions = self.runtime().assessment_conditions.get(state.session_id)
        if conditions is not None and (conditions.get("hint_policy") or "allowed") == "denied":
            return "denied"
        # The task governs otherwise: a formal exam is denied even if a partial/legacy conditions
        # row says allowed, and a practice task keeps its own allowed/denied choice.
        return _hint_policy_of_task(self.assignment_of_session(state))
