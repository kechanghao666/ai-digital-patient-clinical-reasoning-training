"""Assessment conditions fixed when a training starts, and per-request effective config.

考核快照（assessment conditions）在首次开训时一次性固定，续训沿用；只记可确认事实：
任务、病例及版本、量表指纹、提示许可、当时的模型与档位描述。不含密钥、令牌、认证头。

实际生效配置（effective config）按请求分别记录：问诊走事件内 adapter trace（已有），
反馈走 feedback trace（已有）。本模块只提供"开训时选定"的持久层与投影。
历史训练缺字段时投影为「当时未记录」，绝不由今天的环境默认值反推。
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any

from .models import CaseDefinition, SessionState


def _rubric_scoring_payload(item) -> dict[str, Any]:
    """Every rubric field that can change the rule score, plus the wording shown for it.

    ``improvement`` is free-text guidance, not a scoring rule, so editing it does not change
    the fingerprint. Everything else that scoring reads (weights, ordering constraints,
    required prior exams/atoms, diagnosis and differential rules, critical flag) is included.
    """
    return {
        "item_id": item.item_id,
        "stage": item.stage,
        "description": item.description,
        "evidence_type": item.evidence_type,
        "weight": float(item.weight),
        "critical": bool(item.critical),
        "ordering_constraint": item.ordering_constraint,
        "required_prior_exam_ids": sorted(item.required_prior_exam_ids),
        "required_atom_ids": sorted(item.required_atom_ids),
        "diagnosis": item.diagnosis.model_dump(mode="json") if item.diagnosis else None,
        "differential": item.differential.model_dump(mode="json") if item.differential else None,
    }


def rubric_fingerprint(case: CaseDefinition) -> str:
    """A stable hash of the rubric actually used for scoring.

    Covers all scoring-relevant fields, not only item ids/weights/atoms: a rule change such as
    ``ex_us.ordering_constraint`` from ``any`` to ``first_exam_before_wait`` changes the
    fingerprint. Reading the same rubric
    twice yields the same value. Facts and answers stay in the case files, never duplicated here.
    """
    payload = [_rubric_scoring_payload(item) for item in case.rubric]
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def rubric_digest(case: CaseDefinition) -> list[dict[str, Any]]:
    """Per-item verifiable summary: id, stage, wording, weight — no clinical content beyond
    the rubric wording the student already sees in their own score report."""
    return [
        {"item_id": item.item_id, "stage": item.stage,
         "description": item.description, "weight": float(item.weight)}
        for item in case.rubric
    ]


def conditions_for_new_session(state: SessionState, case: CaseDefinition,
                               assignment: dict | None, hint_policy: str,
                               model_descriptor: dict[str, Any]) -> dict[str, Any]:
    """Build the frozen assessment conditions recorded once at first start.

    ``model_descriptor`` carries only non-secret identifiers (mode, agent names); the caller
    must never include keys, tokens or auth headers.
    """
    return {
        "recorded_at": time.time(),
        "assignment_id": assignment["id"] if assignment else None,
        "assignment_title": assignment.get("title") if assignment else None,
        "case_public_id": case.public_id,
        "case_id": case.case_id,
        "case_version": case.version,
        **({"timed_interview": True} if state.timed_interview else {}),
        **({"practice_revision": state.practice_revision} if state.practice_revision else {}),
        "exam_decisions": [r.model_dump(mode="json") for r in state.exam_decisions],
        "case_title": case.title,
        "rubric_fingerprint": rubric_fingerprint(case),
        "rubric_digest": rubric_digest(case),
        "hint_policy": hint_policy,
        "assessment_mode": (assignment or {}).get("assessment_mode") or "practice",
        "model": model_descriptor,
    }


def model_descriptor_from_settings(settings) -> dict[str, Any]:
    """Selected model/agent identifiers from process settings — no secrets.

    The settings object only ever holds keys in the protected environment; these fields are
    the non-secret identity of what the operator selected when the exam started.
    """
    return {
        "mode": settings.mode,
        "patient_agent_name": settings.agent_for("patient", settings.default_effort()),
        "feedback_agent_name": settings.agent_for("feedback", settings.default_effort()),
        "patient_protocol": "direct" if settings.mode == "spark" else settings.patient_protocol,
        "feedback_protocol": "direct" if settings.mode == "spark" else settings.feedback_protocol,
        "default_effort": settings.default_effort(),
        "default_model_id": settings.requested_model_id(settings.default_effort()),
        # Explicitly not recorded: base urls, keys, tokens, any auth header.
    }


HINT_POLICY_LABELS = {
    "allowed": "允许提示（练习口径）",
    "denied": "禁止提示（正式考核口径）",
    None: "当时未记录",
}


class AssessmentConditionsStore:
    """Append-only per-session assessment conditions; one row per training, never rewritten."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("""CREATE TABLE IF NOT EXISTS assessment_conditions (
                session_id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL,
                assignment_id TEXT,
                conditions_json TEXT NOT NULL,
                created_at REAL NOT NULL
            )""")
            columns = {row["name"] for row in connection.execute(
                "PRAGMA table_info(assessment_conditions)")}
            if "assignment_id" not in columns:
                # Draft-era rows have no assignment link; they keep NULL and are never rewritten.
                connection.execute("ALTER TABLE assessment_conditions ADD COLUMN assignment_id TEXT")
            connection.execute("""CREATE INDEX IF NOT EXISTS assessment_conditions_assignment
                ON assessment_conditions(assignment_id, owner_id, created_at)""")
            connection.commit()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        return connection

    @staticmethod
    def _same_conditions(left: str, right: str) -> bool:
        """Replay equality ignores only the first-recorded timestamp.

        A retry after a lost response must be able to settle on the same frozen conditions
        instead of being rejected as a different rubric; the timestamp is metadata, not a rule.
        """
        try:
            one, two = json.loads(left), json.loads(right)
        except (TypeError, ValueError):
            return left == right
        if not isinstance(one, dict) or not isinstance(two, dict):
            return one == two
        one.pop("recorded_at", None)
        two.pop("recorded_at", None)
        return one == two

    def save(self, session_id: str, owner_id: str, conditions: dict[str, Any]) -> None:
        payload = json.dumps(conditions, ensure_ascii=False, allow_nan=False)
        assignment_id = conditions.get("assignment_id")
        with closing(self._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                existing = connection.execute(
                    "SELECT conditions_json FROM assessment_conditions WHERE session_id=?",
                    (session_id,),
                ).fetchone()
                if existing is not None:
                    # Idempotent replay: same content returns silently; different content is a bug.
                    if not self._same_conditions(existing["conditions_json"], payload):
                        raise ValueError("该训练已按不同考核条件开训，拒绝覆盖")
                    connection.commit()
                    return
                # Explicit column names: an upgraded draft-era table has assignment_id appended
                # last, so positional INSERT would put values in the wrong columns.
                connection.execute(
                    "INSERT INTO assessment_conditions "
                    "(session_id, owner_id, assignment_id, conditions_json, created_at) "
                    "VALUES (?,?,?,?,?)",
                    (session_id, owner_id, assignment_id, payload, time.time()),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def get(self, session_id: str) -> dict[str, Any] | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT conditions_json FROM assessment_conditions WHERE session_id=?",
                (session_id,),
            ).fetchone()
        return json.loads(row["conditions_json"]) if row else None

    def find_session(self, assignment_id: str | None, owner_id: str) -> tuple[str, dict] | None:
        """Latest frozen training for this assignment/student, for relinking after a crash.

        Only used to recover a start whose conditions committed but whose task link did not;
        the caller can recover the recorded case version if the session write was interrupted.
        """
        if not assignment_id:
            return None
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT session_id, conditions_json FROM assessment_conditions "
                "WHERE assignment_id=? AND owner_id=? ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (assignment_id, owner_id),
            ).fetchone()
        return (row["session_id"], json.loads(row["conditions_json"])) if row else None


def project_conditions(conditions: dict[str, Any] | None, *,
                       audience: str = "teacher", sealed: bool = True,
                       hint_denied: bool | None = None) -> dict[str, Any]:
    """Role- and stage-safe projection of the frozen conditions.

    A missing record projects explicit「当时未记录」placeholders — never inferred from the
    current process defaults, because that would fabricate what the exam actually ran with.

    A student in an unsealed formal exam does not receive the per-item rubric digest
    (descriptions, weights): that would disclose the scoring checklist before submission.
    Practice trainings and sealed reviews keep it; the teacher always sees it.
    """
    if conditions is None:
        return {
            "recorded": False,
            "assignment": {"id": None, "title": "当时未记录"},
            "case": {"public_id": None, "title": "当时未记录", "version": None},
            "rubric_fingerprint": "当时未记录",
            "rubric_digest": [],
            "rubric_digest_withheld": False,
            "rubric_digest_notice": None,
            "hint_policy": None,
            "hint_policy_label": HINT_POLICY_LABELS[None],
            "model": {"mode": "当时未记录", "patient_agent_name": "当时未记录",
                      "feedback_agent_name": "当时未记录", "patient_protocol": "当时未记录",
                      "feedback_protocol": "当时未记录"},
            "model_effective_notice": "开训时未记录所选模型与档位，无法核对本训练的模型条件。",
        }
    hint_policy = conditions.get("hint_policy")
    # The task-derived policy is authoritative for hiding: even a legacy/partial conditions row
    # that says "allowed" must not disclose the rubric while a formal exam is still open.
    effective_denied = hint_denied if hint_denied is not None else hint_policy == "denied"
    if audience == "student" and effective_denied and not sealed:
        # The student's live view reports the enforced policy, not a contradicting stored value;
        # the teacher's historical projection still shows what was recorded.
        hint_policy = "denied"
    withheld = audience == "student" and effective_denied and not sealed
    return {
        "recorded": True,
        "recorded_at": conditions.get("recorded_at"),
        "assignment": {"id": conditions.get("assignment_id"),
                       "title": conditions.get("assignment_title") or "当时未记录"},
        "case": {"public_id": conditions.get("case_public_id"),
                 "title": conditions.get("case_title"),
                 "version": conditions.get("case_version")},
        "rubric_fingerprint": conditions.get("rubric_fingerprint", "当时未记录"),
        "rubric_digest": [] if withheld else conditions.get("rubric_digest", []),
        "rubric_digest_withheld": withheld,
        "rubric_digest_notice": (
            "考核进行中：逐项给分条件与权重在提交后显示。" if withheld else None
        ),
        "hint_policy": hint_policy,
        "hint_policy_label": HINT_POLICY_LABELS.get(hint_policy, "当时未记录"),
        "model": conditions.get("model") or {},
        "model_effective_notice": None,
    }
