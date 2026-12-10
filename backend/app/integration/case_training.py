"""Per-version training windows for published cases.

Stopping a version blocks NEW trainings only. It never deletes or rewrites the case file,
never changes the medical review fields, and never touches sealed scores or existing
trainings. Records are idempotent across retries.

Resuming re-opens a stopped version for new trainings. The stop record is moved into the
append-only ``case_training_history`` table together with the resume record, so the audit
trail keeps every stop and resume; a later stop creates a new current record.
"""
from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any

from ..storage import ConcurrentUpdateError, SessionRepository


class TrainingNotStoppedError(ValueError):
    """Resume was requested for a version that is not currently stopped."""


class CaseTrainingStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS case_training_stops (
                case_id TEXT NOT NULL, case_version INTEGER NOT NULL,
                teacher_id TEXT NOT NULL, reason TEXT NOT NULL,
                request_id TEXT NOT NULL, request_hash TEXT NOT NULL,
                created_at REAL NOT NULL,
                PRIMARY KEY(case_id, case_version),
                UNIQUE(teacher_id, request_id)
            )""")
            connection.execute("""CREATE TABLE IF NOT EXISTS case_training_history (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id TEXT NOT NULL, case_version INTEGER NOT NULL,
                action TEXT NOT NULL CHECK(action IN ('stopped', 'resumed')),
                teacher_id TEXT NOT NULL, reason TEXT NOT NULL,
                request_id TEXT NOT NULL, request_hash TEXT NOT NULL,
                created_at REAL NOT NULL,
                UNIQUE(action, teacher_id, request_id)
            )""")

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        return connection

    @staticmethod
    def _record(row: sqlite3.Row) -> dict[str, Any]:
        return {"case_id": row["case_id"], "case_version": row["case_version"],
                "teacher_id": row["teacher_id"], "reason": row["reason"],
                "request_id": row["request_id"], "created_at": row["created_at"]}

    def get(self, case_id: str, case_version: int) -> dict[str, Any] | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT * FROM case_training_stops WHERE case_id=? AND case_version=?",
                (case_id, case_version),
            ).fetchone()
        return self._record(row) if row else None

    def is_stopped(self, case_id: str, case_version: int) -> bool:
        return self.get(case_id, case_version) is not None

    def all(self) -> dict[tuple[str, int], dict[str, Any]]:
        with closing(self._connect()) as connection:
            rows = connection.execute("SELECT * FROM case_training_stops").fetchall()
        return {(row["case_id"], row["case_version"]): self._record(row) for row in rows}

    def stop(self, case_id: str, case_version: int, teacher_id: str, reason: str,
             request_id: str) -> dict[str, Any]:
        """Stop a version once. A repeat, whether the same request or a new one, returns the
        existing record and writes nothing; the same request id cannot be reused for another
        version."""
        request_hash = SessionRepository.hash_payload({
            "case_id": case_id, "case_version": case_version,
            "teacher_id": teacher_id, "reason": reason,
        })
        with closing(self._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                previous = connection.execute(
                    "SELECT request_hash FROM case_training_stops WHERE teacher_id=? AND request_id=?",
                    (teacher_id, request_id),
                ).fetchone()
                if previous and previous["request_hash"] != request_hash:
                    raise ConcurrentUpdateError("请求编号已用于不同的停止内容，请刷新后重试")
                if not previous and connection.execute(
                    "SELECT 1 FROM case_training_history WHERE action='stopped' AND teacher_id=? AND request_id=?",
                    (teacher_id, request_id),
                ).fetchone():
                    raise ConcurrentUpdateError("请求编号已用于此前已恢复的停止操作，请使用新的请求编号")
                existing = connection.execute(
                    "SELECT * FROM case_training_stops WHERE case_id=? AND case_version=?",
                    (case_id, case_version),
                ).fetchone()
                if existing:
                    connection.commit()
                    return {**self._record(existing), "already_stopped": True}
                connection.execute(
                    "INSERT INTO case_training_stops VALUES (?,?,?,?,?,?,?)",
                    (case_id, case_version, teacher_id, reason, request_id, request_hash, time.time()),
                )
                connection.commit()
            except sqlite3.IntegrityError as exc:
                connection.rollback()
                raise ConcurrentUpdateError("请求编号已用于其他停止操作，请刷新后重试") from exc
            except BaseException:
                connection.rollback()
                raise
        record = self.get(case_id, case_version)
        assert record is not None
        return {**record, "already_stopped": False}

    def history(self, case_id: str, case_version: int) -> list[dict[str, Any]]:
        """Every past stop and resume of one version, oldest first (the current stop excluded)."""
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT * FROM case_training_history WHERE case_id=? AND case_version=? ORDER BY event_id",
                (case_id, case_version),
            ).fetchall()
        return [{**self._record(row), "action": row["action"]} for row in rows]

    def resume(self, case_id: str, case_version: int, teacher_id: str, reason: str,
               request_id: str) -> dict[str, Any]:
        """Re-open a stopped version for new trainings.

        A retry of the same request returns the original resume record and writes nothing; the
        same request id with different content is rejected. Resuming a version that is not
        stopped raises ``TrainingNotStoppedError``.
        """
        request_hash = SessionRepository.hash_payload({
            "case_id": case_id, "case_version": case_version,
            "teacher_id": teacher_id, "reason": reason, "action": "resumed",
        })
        with closing(self._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                previous = connection.execute(
                    "SELECT * FROM case_training_history WHERE action='resumed' AND teacher_id=? AND request_id=?",
                    (teacher_id, request_id),
                ).fetchone()
                if previous:
                    connection.commit()
                    if previous["request_hash"] != request_hash:
                        raise ConcurrentUpdateError("请求编号已用于不同的恢复内容，请刷新后重试")
                    return {**self._record(previous), "already_resumed": True}
                stop = connection.execute(
                    "SELECT * FROM case_training_stops WHERE case_id=? AND case_version=?",
                    (case_id, case_version),
                ).fetchone()
                if stop is None:
                    connection.commit()
                    raise TrainingNotStoppedError("该版本当前未停止新训练，无需恢复")
                connection.execute(
                    "INSERT INTO case_training_history(case_id, case_version, action, teacher_id, reason, "
                    "request_id, request_hash, created_at) VALUES (?,?,?,?,?,?,?,?)",
                    (stop["case_id"], stop["case_version"], "stopped", stop["teacher_id"], stop["reason"],
                     stop["request_id"], stop["request_hash"], stop["created_at"]),
                )
                now = time.time()
                connection.execute(
                    "INSERT INTO case_training_history(case_id, case_version, action, teacher_id, reason, "
                    "request_id, request_hash, created_at) VALUES (?,?,?,?,?,?,?,?)",
                    (case_id, case_version, "resumed", teacher_id, reason, request_id, request_hash, now),
                )
                connection.execute(
                    "DELETE FROM case_training_stops WHERE case_id=? AND case_version=?",
                    (case_id, case_version),
                )
                connection.commit()
            except sqlite3.IntegrityError as exc:
                connection.rollback()
                raise ConcurrentUpdateError("请求编号已用于其他恢复操作，请刷新后重试") from exc
            except (ConcurrentUpdateError, TrainingNotStoppedError):
                raise
            except BaseException:
                connection.rollback()
                raise
        return {"case_id": case_id, "case_version": case_version, "teacher_id": teacher_id,
                "reason": reason, "request_id": request_id, "created_at": now,
                "stopped_record": self._record(stop), "already_resumed": False}
