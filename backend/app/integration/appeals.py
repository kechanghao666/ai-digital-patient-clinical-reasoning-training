"""Append-only student score appeals; teacher adjudication resolves them separately.

An appeal is a student-authored question about lost score items, optionally with
evidence event references taken from the sealed training itself. Submission is
idempotent per request id and never edits the sealed score. A pending appeal is
resolved only when the teacher saves an independent score-review revision, and
resolving records the teacher id plus that revision without rewriting the appeal.
"""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any

from ..storage import ConcurrentUpdateError, SessionRepository


class AppealStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS score_appeals (
                session_id TEXT NOT NULL, owner_id TEXT NOT NULL, appeal_id INTEGER NOT NULL,
                request_id TEXT NOT NULL, request_hash TEXT NOT NULL,
                item_ids_json TEXT NOT NULL, message TEXT NOT NULL, evidence_event_ids_json TEXT NOT NULL,
                created_at REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                resolved_by TEXT, resolved_revision INTEGER, resolved_at REAL,
                PRIMARY KEY(session_id, owner_id, appeal_id),
                UNIQUE(session_id, owner_id, request_id)
            )""")

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        return connection

    @staticmethod
    def _record(row: sqlite3.Row) -> dict[str, Any]:
        resolved = row["status"] == "resolved"
        return {
            "session_id": row["session_id"],
            "owner_id": row["owner_id"],
            "appeal_id": row["appeal_id"],
            "item_ids": json.loads(row["item_ids_json"]),
            "message": row["message"],
            "evidence_event_ids": json.loads(row["evidence_event_ids_json"]),
            "created_at": row["created_at"],
            "status": "resolved" if resolved else "pending",
            "resolved_by": row["resolved_by"],
            "resolved_revision": row["resolved_revision"],
            "resolved_at": row["resolved_at"],
        }

    def submit(self, session_id: str, owner_id: str, request_id: str, item_ids: list[str],
               message: str, evidence_event_ids: list[str]) -> dict[str, Any]:
        payload = {"item_ids": item_ids, "message": message, "evidence_event_ids": evidence_event_ids}
        request_hash = SessionRepository.hash_payload(payload)
        with closing(self._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                previous = connection.execute(
                    "SELECT * FROM score_appeals WHERE session_id=? AND owner_id=? AND request_id=?",
                    (session_id, owner_id, request_id),
                ).fetchone()
                if previous is not None:
                    if previous["request_hash"] != request_hash:
                        raise ConcurrentUpdateError("请求编号已用于其他申诉内容，请刷新后重新提交")
                    connection.commit()
                    return self._record(previous)
                if connection.execute(
                    "SELECT 1 FROM score_appeals WHERE session_id=? AND owner_id=? AND status='pending'",
                    (session_id, owner_id),
                ).fetchone():
                    raise ConcurrentUpdateError("该训练已有待处理的异议，请等待教师裁定后再提交新的异议")
                appeal_id = (connection.execute(
                    "SELECT COALESCE(MAX(appeal_id),0) FROM score_appeals WHERE session_id=? AND owner_id=?",
                    (session_id, owner_id),
                ).fetchone()[0] or 0) + 1
                connection.execute(
                    """INSERT INTO score_appeals
                       (session_id, owner_id, appeal_id, request_id, request_hash,
                        item_ids_json, message, evidence_event_ids_json, created_at, status)
                       VALUES (?,?,?,?,?,?,?,?,?, 'pending')""",
                    (session_id, owner_id, appeal_id, request_id, request_hash,
                     json.dumps(item_ids, ensure_ascii=False), message,
                     json.dumps(evidence_event_ids), time.time()),
                )
                row = connection.execute(
                    "SELECT * FROM score_appeals WHERE session_id=? AND owner_id=? AND appeal_id=?",
                    (session_id, owner_id, appeal_id),
                ).fetchone()
                connection.commit()
                return self._record(row)
            except Exception:
                connection.rollback()
                raise

    def list_for_session(self, session_id: str, owner_id: str) -> list[dict[str, Any]]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT * FROM score_appeals WHERE session_id=? AND owner_id=? ORDER BY appeal_id",
                (session_id, owner_id),
            ).fetchall()
        return [self._record(row) for row in rows]

    def pending(self, owner_ids: set[str]) -> list[dict[str, Any]]:
        if not owner_ids:
            return []
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT * FROM score_appeals WHERE status='pending' AND owner_id IN "
                "(SELECT value FROM json_each(?)) ORDER BY created_at", (json.dumps(sorted(owner_ids)),)
            ).fetchall()
        return [self._record(row) for row in rows]
