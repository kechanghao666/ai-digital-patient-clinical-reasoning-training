"""Classes, student rosters and training assignments (local account mode).

Stored next to the accounts in accounts.db. Teachers manage only the classes they created; a
student sees assignments of the classes they belong to. Scores shown here are the original rule
scores of linked trainings, used for teaching follow-up, not formal grades.
"""
from __future__ import annotations

import re
import secrets
import time
import uuid
from datetime import date
from typing import Callable, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .accounts import AccountStore, auth_mode, normalize_username
from .models import SessionState

_CACHE: dict[str, "RosterStore"] = {}


def roster_for(accounts: AccountStore) -> "RosterStore":
    key = str(accounts.path)
    if key not in _CACHE or _CACHE[key].accounts is not accounts:
        _CACHE[key] = RosterStore(accounts)
    return _CACHE[key]


def temporary_password() -> str:
    # 16 characters without look-alike letters, easy to read out to a student once.
    alphabet = "ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789"
    return "".join(secrets.choice(alphabet) for _ in range(16))


class RosterStore:
    def __init__(self, accounts: AccountStore):
        self.accounts = accounts
        with accounts.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS classes (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, teacher_id TEXT NOT NULL REFERENCES accounts(id),
                    created_at REAL NOT NULL, archived INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS class_members (
                    class_id TEXT NOT NULL REFERENCES classes(id), account_id TEXT NOT NULL REFERENCES accounts(id),
                    added_at REAL NOT NULL, PRIMARY KEY (class_id, account_id)
                );
                CREATE TABLE IF NOT EXISTS assignments (
                    id TEXT PRIMARY KEY, class_id TEXT NOT NULL REFERENCES classes(id), case_public_id TEXT NOT NULL,
                    title TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', due_date TEXT, created_by TEXT NOT NULL,
                    created_at REAL NOT NULL, archived INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS assignment_sessions (
                    assignment_id TEXT NOT NULL REFERENCES assignments(id), account_id TEXT NOT NULL,
                    session_id TEXT NOT NULL UNIQUE, started_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS class_groups (
                    id TEXT PRIMARY KEY, class_id TEXT NOT NULL REFERENCES classes(id),
                    name TEXT NOT NULL, created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS class_group_members (
                    group_id TEXT NOT NULL REFERENCES class_groups(id), account_id TEXT NOT NULL,
                    added_at REAL NOT NULL, PRIMARY KEY (group_id, account_id)
                );
                CREATE TABLE IF NOT EXISTS task_templates (
                    id TEXT PRIMARY KEY, teacher_id TEXT NOT NULL REFERENCES accounts(id),
                    name TEXT NOT NULL, case_public_id TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL,
                    archived INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS semesters (
                    id TEXT PRIMARY KEY, teacher_id TEXT NOT NULL REFERENCES accounts(id),
                    name TEXT NOT NULL, start_date TEXT, end_date TEXT, created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS courses (
                    id TEXT PRIMARY KEY, teacher_id TEXT NOT NULL REFERENCES accounts(id),
                    semester_id TEXT REFERENCES semesters(id), name TEXT NOT NULL, created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS gradebook_snapshots (
                    id INTEGER PRIMARY KEY, class_id TEXT NOT NULL REFERENCES classes(id),
                    teacher_id TEXT NOT NULL REFERENCES accounts(id), request_id TEXT NOT NULL,
                    captured_at REAL NOT NULL, class_name TEXT NOT NULL, course_id TEXT NOT NULL,
                    course_name TEXT NOT NULL, semester_id TEXT NOT NULL, semester_name TEXT NOT NULL,
                    payload TEXT NOT NULL, UNIQUE(class_id, teacher_id, request_id)
                );
            """)
            db.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(assignments)")}
            if "group_id" not in columns:
                # Group-scoped assignments are optional; existing rows stay whole-class. Deliberately
                # no foreign key: deleting a group must not be blocked by archived history, and a
                # stale group id on an archived task only loses its display label.
                db.execute("ALTER TABLE assignments ADD COLUMN group_id TEXT")
            if "assessment_mode" not in columns:
                # Assessment vs practice is optional; legacy rows default to practice (hints
                # allowed). A formal-exam row must be written explicitly.
                db.execute("ALTER TABLE assignments ADD COLUMN assessment_mode TEXT NOT NULL DEFAULT 'practice'")
            if "hint_policy" not in columns:
                # Hint policy is server-enforced; legacy rows keep NULL and behave as allowed
                # for practice tasks (exam rows read as denied regardless of this column).
                db.execute("ALTER TABLE assignments ADD COLUMN hint_policy TEXT")
            template_columns = {row["name"] for row in db.execute("PRAGMA table_info(task_templates)")}
            if "assessment_mode" not in template_columns:
                db.execute("ALTER TABLE task_templates ADD COLUMN assessment_mode TEXT NOT NULL DEFAULT 'practice'")
            class_columns = {row["name"] for row in db.execute("PRAGMA table_info(classes)")}
            if "course_id" not in class_columns:
                # Course association is optional; legacy classes stay whole as-is. No foreign key:
                # a course can only be deleted while no class points at it, so a stale id cannot
                # be created through the API.
                db.execute("ALTER TABLE classes ADD COLUMN course_id TEXT")

    # ------------------------------------------------------------ classes
    def owned_class(self, class_id: str, teacher_id: str):
        with self.accounts.connect() as db:
            row = db.execute("SELECT * FROM classes WHERE id=? AND teacher_id=?", (class_id, teacher_id)).fetchone()
        if not row:
            raise KeyError(class_id)
        return dict(row)

    def classes(self, teacher_id: str) -> list[dict]:
        with self.accounts.connect() as db:
            rows = db.execute("""
                SELECT c.*, co.name AS course_name,
                       (SELECT COUNT(*) FROM class_members m WHERE m.class_id=c.id) AS students,
                       (SELECT COUNT(*) FROM assignments a WHERE a.class_id=c.id AND a.archived=0) AS assignments
                FROM classes c LEFT JOIN courses co ON co.id=c.course_id
                WHERE c.teacher_id=? ORDER BY c.archived, c.created_at DESC""", (teacher_id,)).fetchall()
        return [dict(row) | {"archived": bool(row["archived"])} for row in rows]

    def create_class(self, teacher_id: str, name: str) -> dict:
        class_id = "class-" + uuid.uuid4().hex[:12]
        with self.accounts.connect() as db:
            db.execute("INSERT INTO classes (id, name, teacher_id, created_at, archived) VALUES (?,?,?,?,0)",
                       (class_id, name.strip(), teacher_id, time.time()))
        return self.owned_class(class_id, teacher_id)

    def update_class(self, class_id: str, teacher_id: str, name: str | None, archived: bool | None) -> dict:
        self.owned_class(class_id, teacher_id)
        with self.accounts.connect() as db:
            if name is not None:
                db.execute("UPDATE classes SET name=? WHERE id=?", (name.strip(), class_id))
            if archived is not None:
                db.execute("UPDATE classes SET archived=? WHERE id=?", (int(archived), class_id))
        return self.owned_class(class_id, teacher_id)

    def member_ids(self, class_id: str) -> list[str]:
        with self.accounts.connect() as db:
            return [r[0] for r in db.execute("SELECT account_id FROM class_members WHERE class_id=? ORDER BY added_at",
                                             (class_id,))]

    def members(self, class_id: str) -> list[dict]:
        with self.accounts.connect() as db:
            rows = db.execute("""SELECT a.id, a.username, a.display_name, a.disabled, a.must_change_password
                FROM class_members m JOIN accounts a ON a.id=m.account_id WHERE m.class_id=? ORDER BY a.username""",
                              (class_id,)).fetchall()
        return [{"id": r["id"], "username": r["username"], "display_name": r["display_name"],
                 "disabled": bool(r["disabled"]), "must_change_password": bool(r["must_change_password"])} for r in rows]

    def teaches(self, teacher_id: str, account_id: str) -> bool:
        with self.accounts.connect() as db:
            return db.execute("""SELECT 1 FROM class_members m JOIN classes c ON c.id=m.class_id
                WHERE c.teacher_id=? AND m.account_id=?""", (teacher_id, account_id)).fetchone() is not None

    def add_students(self, class_id: str, teacher_id: str, students: list[dict]) -> list[dict]:
        """Create new students, or reuse only students already taught by this teacher."""
        self.owned_class(class_id, teacher_id)
        results = []
        for item in students:
            try:
                username = normalize_username(item["username"])
            except ValueError as exc:
                results.append({"username": item["username"], "status": "rejected", "message": str(exc)})
                continue
            display = (item.get("display_name") or username).strip()
            existing = self.accounts.find(username)
            password = None
            if existing is None:
                password = temporary_password()
                try:
                    account_id = self.accounts.create(
                        username, password, "student", display, must_change=True,
                        actor_id=teacher_id, entry="teacher_api",
                    )
                except ValueError as exc:
                    # Another request may create this username after find(). Never adopt that
                    # account or return this request's unused generated password to the caller.
                    results.append({"username": username, "status": "rejected", "message": str(exc)})
                    continue
                status = "created"
            elif existing["role"] != "student":
                results.append({"username": username, "status": "rejected", "message": "该账号不是学生账号"})
                continue
            else:
                account_id = existing["id"]
                status = "enrolled"
            with self.accounts.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                if existing is not None and not db.execute("""SELECT 1 FROM class_members m
                        JOIN classes c ON c.id=m.class_id WHERE c.teacher_id=? AND m.account_id=?""",
                        (teacher_id, account_id)).fetchone():
                    results.append({"username": username, "status": "rejected",
                                    "message": "该已有学生账号不属于当前教师，不能加入班级"})
                    continue
                inserted = db.execute("INSERT OR IGNORE INTO class_members VALUES (?,?,?)", (class_id, account_id, time.time()))
                if inserted.rowcount:
                    # Older stores may retain a group from a previous enrolment.
                    db.execute("""DELETE FROM class_group_members WHERE account_id=? AND group_id IN
                        (SELECT id FROM class_groups WHERE class_id=?)""", (account_id, class_id))
            results.append({"username": username, "display_name": display, "status": status,
                            "temporary_password": password})
        return results

    def remove_student(self, class_id: str, teacher_id: str, account_id: str) -> None:
        self.owned_class(class_id, teacher_id)
        with self.accounts.connect() as db:
            db.execute("""DELETE FROM class_group_members WHERE account_id=? AND group_id IN
                (SELECT id FROM class_groups WHERE class_id=?)""", (account_id, class_id))
            db.execute("DELETE FROM class_members WHERE class_id=? AND account_id=?", (class_id, account_id))

    # --------------------------------------------------- semesters & courses
    def semesters(self, teacher_id: str) -> list[dict]:
        with self.accounts.connect() as db:
            rows = db.execute("""SELECT s.*, (SELECT COUNT(*) FROM courses co WHERE co.semester_id=s.id) AS courses
                FROM semesters s WHERE s.teacher_id=? ORDER BY s.created_at DESC""", (teacher_id,)).fetchall()
        return [dict(row) for row in rows]

    def create_semester(self, teacher_id: str, name: str, start_date: str | None, end_date: str | None) -> dict:
        semester_id = "term-" + uuid.uuid4().hex[:12]
        with self.accounts.connect() as db:
            db.execute("INSERT INTO semesters VALUES (?,?,?,?,?,?)",
                       (semester_id, teacher_id, name.strip(), start_date, end_date, time.time()))
            return self._semester(db, semester_id, teacher_id)

    @staticmethod
    def _semester(db, semester_id: str, teacher_id: str) -> dict:
        row = db.execute("""SELECT s.*, (SELECT COUNT(*) FROM courses co WHERE co.semester_id=s.id) AS courses
            FROM semesters s WHERE s.id=? AND s.teacher_id=?""", (semester_id, teacher_id)).fetchone()
        if not row:
            raise KeyError(semester_id)
        return dict(row)

    def delete_semester(self, semester_id: str, teacher_id: str) -> None:
        with self.accounts.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._semester(db, semester_id, teacher_id)
            if db.execute("SELECT 1 FROM courses WHERE semester_id=?", (semester_id,)).fetchone():
                raise ValueError("该学期仍有课程；先删除课程或换绑后再删除学期")
            db.execute("DELETE FROM semesters WHERE id=?", (semester_id,))

    def courses(self, teacher_id: str) -> list[dict]:
        with self.accounts.connect() as db:
            rows = db.execute("""SELECT co.*, s.name AS semester_name FROM courses co
                LEFT JOIN semesters s ON s.id=co.semester_id WHERE co.teacher_id=?
                ORDER BY co.created_at DESC""", (teacher_id,)).fetchall()
            linked = db.execute("""SELECT cl.course_id, cl.id, cl.name,
                (SELECT COUNT(*) FROM class_members m WHERE m.class_id=cl.id) AS students,
                (SELECT COUNT(*) FROM assignments a WHERE a.class_id=cl.id AND a.archived=0) AS assignments
                FROM classes cl JOIN courses co ON co.id=cl.course_id
                WHERE co.teacher_id=? ORDER BY cl.created_at""", (teacher_id,)).fetchall()
        by_course: dict[str, list[dict]] = {}
        for row in linked:
            by_course.setdefault(row["course_id"], []).append(
                {"id": row["id"], "name": row["name"], "students": row["students"], "assignments": row["assignments"]})
        return [dict(row) | {"classes": by_course.get(row["id"], [])} for row in rows]

    @staticmethod
    def _course(db, course_id: str, teacher_id: str) -> dict:
        row = db.execute("""SELECT co.*, s.name AS semester_name FROM courses co
            LEFT JOIN semesters s ON s.id=co.semester_id WHERE co.id=? AND co.teacher_id=?""",
                         (course_id, teacher_id)).fetchone()
        if not row:
            raise KeyError(course_id)
        return dict(row)

    def create_course(self, teacher_id: str, name: str, semester_id: str | None) -> dict:
        course_id = "course-" + uuid.uuid4().hex[:12]
        with self.accounts.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if semester_id is not None:
                self._semester(db, semester_id, teacher_id)
            db.execute("INSERT INTO courses VALUES (?,?,?,?,?)", (course_id, teacher_id, semester_id, name.strip(), time.time()))
            return self._course(db, course_id, teacher_id)

    def delete_course(self, course_id: str, teacher_id: str) -> None:
        with self.accounts.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._course(db, course_id, teacher_id)
            if db.execute("SELECT 1 FROM classes WHERE course_id=?", (course_id,)).fetchone():
                raise ValueError("该课程仍关联班级；先解除关联后再删除课程")
            db.execute("DELETE FROM courses WHERE id=?", (course_id,))

    def set_class_course(self, class_id: str, teacher_id: str, course_id: str | None) -> None:
        """Link or unlink a class to a course; setting the same value is a no-op."""
        with self.accounts.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT course_id FROM classes WHERE id=? AND teacher_id=?", (class_id, teacher_id)).fetchone()
            if row is None:
                raise KeyError(class_id)
            if course_id is not None:
                self._course(db, course_id, teacher_id)
            if row["course_id"] != course_id:
                db.execute("UPDATE classes SET course_id=? WHERE id=?", (course_id, class_id))

    # -------------------------------------------------------------- groups
    def groups(self, class_id: str) -> list[dict]:
        with self.accounts.connect() as db:
            rows = db.execute("SELECT * FROM class_groups WHERE class_id=? ORDER BY created_at", (class_id,)).fetchall()
            members = db.execute("""SELECT m.group_id, m.account_id FROM class_group_members m
                JOIN class_groups g ON g.id=m.group_id JOIN class_members c ON c.class_id=g.class_id
                AND c.account_id=m.account_id WHERE g.class_id=? ORDER BY m.added_at""", (class_id,)).fetchall()
        by_group: dict[str, list[str]] = {}
        for row in members:
            by_group.setdefault(row["group_id"], []).append(row["account_id"])
        return [{"id": row["id"], "name": row["name"], "member_ids": by_group.get(row["id"], [])}
                for row in rows]

    def create_group(self, class_id: str, teacher_id: str, name: str) -> dict:
        self.owned_class(class_id, teacher_id)
        group_id = "group-" + uuid.uuid4().hex[:12]
        with self.accounts.connect() as db:
            db.execute("INSERT INTO class_groups VALUES (?,?,?,?)", (group_id, class_id, name.strip(), time.time()))
        return {"id": group_id, "name": name.strip(), "member_ids": []}

    def delete_group(self, class_id: str, teacher_id: str, group_id: str) -> None:
        self.owned_class(class_id, teacher_id)
        with self.accounts.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM class_groups WHERE id=? AND class_id=?", (group_id, class_id)).fetchone():
                raise KeyError(group_id)
            active = db.execute("SELECT COUNT(*) FROM assignments WHERE group_id=? AND archived=0", (group_id,)).fetchone()[0]
            if active:
                raise ValueError("该分组仍有进行中的任务；先撤回任务或换成分组后再删除")
            db.execute("DELETE FROM class_group_members WHERE group_id=?", (group_id,))
            db.execute("DELETE FROM class_groups WHERE id=?", (group_id,))

    def set_group_member(self, class_id: str, teacher_id: str, group_id: str, account_id: str, member: bool) -> None:
        """Add or remove one student in a group; a student belongs to at most one group per class."""
        self.owned_class(class_id, teacher_id)
        with self.accounts.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM class_groups WHERE id=? AND class_id=?", (group_id, class_id)).fetchone():
                raise KeyError(group_id)
            if member:
                if not db.execute("SELECT 1 FROM class_members WHERE class_id=? AND account_id=?",
                                  (class_id, account_id)).fetchone():
                    raise ValueError("该账号不是本班学生，不能加入分组")
                # One group per class: leaving the previous group is part of the same write.
                db.execute("""DELETE FROM class_group_members WHERE account_id=? AND group_id IN
                    (SELECT id FROM class_groups WHERE class_id=?)""", (account_id, class_id))
                db.execute("INSERT OR IGNORE INTO class_group_members VALUES (?,?,?)", (group_id, account_id, time.time()))
            else:
                db.execute("DELETE FROM class_group_members WHERE group_id=? AND account_id=?", (group_id, account_id))

    # ------------------------------------------------------------ templates
    def create_template(self, teacher_id: str, name: str, case_public_id: str, title: str, note: str,
                        assessment_mode: str = "practice") -> dict:
        template_id = "tpl-" + uuid.uuid4().hex[:12]
        with self.accounts.connect() as db:
            db.execute("""INSERT INTO task_templates
                (id,teacher_id,name,case_public_id,title,note,created_at,assessment_mode) VALUES (?,?,?,?,?,?,?,?)""",
                       (template_id, teacher_id, name.strip(), case_public_id, title.strip(), note.strip(), time.time(), assessment_mode))
        return self.template(template_id, teacher_id)

    def template(self, template_id: str, teacher_id: str) -> dict:
        with self.accounts.connect() as db:
            row = db.execute("SELECT * FROM task_templates WHERE id=? AND teacher_id=? AND archived=0",
                             (template_id, teacher_id)).fetchone()
        if not row:
            raise KeyError(template_id)
        return dict(row)

    def templates(self, teacher_id: str) -> list[dict]:
        with self.accounts.connect() as db:
            rows = db.execute("""SELECT * FROM task_templates WHERE teacher_id=? AND archived=0
                ORDER BY created_at DESC""", (teacher_id,)).fetchall()
        return [dict(row) for row in rows]

    def delete_template(self, template_id: str, teacher_id: str) -> None:
        self.template(template_id, teacher_id)
        with self.accounts.connect() as db:
            db.execute("UPDATE task_templates SET archived=1 WHERE id=?", (template_id,))

    # -------------------------------------------------------- assignments
    def create_assignment(self, class_id: str, teacher_id: str, case_public_id: str, title: str,
                          note: str, due_date: str | None, group_id: str | None = None,
                          assessment_mode: str = "practice", hint_policy: str | None = None) -> dict:
        self.owned_class(class_id, teacher_id)
        with self.accounts.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if group_id is not None and not db.execute(
                "SELECT 1 FROM class_groups WHERE id=? AND class_id=?", (group_id, class_id)
            ).fetchone():
                raise ValueError("分组不存在或不属于该班级")
            if db.execute("SELECT 1 FROM assignments WHERE class_id=? AND case_public_id=? AND archived=0",
                          (class_id, case_public_id)).fetchone():
                raise ValueError("该班已有此病例的进行中任务，未重复布置")
            assignment_id = self._insert_assignment(db, class_id, teacher_id, case_public_id, title,
                                                     note, due_date, group_id,
                                                     assessment_mode, hint_policy)
        return self.assignment(assignment_id)

    @staticmethod
    def _insert_assignment(db, class_id, teacher_id, case_public_id, title, note, due_date,
                           group_id=None, assessment_mode="practice", hint_policy=None):
        assignment_id = "task-" + uuid.uuid4().hex[:12]
        # Formal exams always run hint-denied; the column keeps what the teacher chose for
        # practice tasks only, and legacy NULL rows keep legacy behaviour.
        effective_hint = "denied" if assessment_mode == "exam" else (hint_policy or "allowed")
        db.execute("""INSERT INTO assignments
            (id,class_id,case_public_id,title,note,due_date,created_by,created_at,archived,group_id,
             assessment_mode,hint_policy)
            VALUES (?,?,?,?,?,?,?,?,0,?,?,?)""",
            (assignment_id, class_id, case_public_id, title.strip(), note.strip(), due_date,
             teacher_id, time.time(), group_id, assessment_mode, effective_hint))
        return assignment_id

    def distribute(self, teacher_id: str, class_ids: list[str], due_date: str | None,
                   require_case: Callable, *, template_id: str | None = None,
                   source_class_id: str | None = None, source_course_id: str | None = None,
                   target_course_id: str | None = None) -> list[dict]:
        """Validate and distribute one batch under the same write lock, including duplicate checks."""
        with self.accounts.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if source_course_id is not None:
                target_course_id = target_course_id or source_course_id
                for course_id in {source_course_id, target_course_id}:
                    self._course(db, course_id, teacher_id)
            names = {}
            for class_id in dict.fromkeys(class_ids):
                row = db.execute("SELECT name, course_id FROM classes WHERE id=? AND teacher_id=?", (class_id, teacher_id)).fetchone()
                if target_course_id and (row is None or row["course_id"] != target_course_id):
                    raise ValueError("目标班级必须已关联选定的目标课程")
                if row is None:
                    raise KeyError(class_id)
                names[class_id] = row["name"]
            if template_id is not None:
                task = db.execute("""SELECT case_public_id, COALESCE(NULLIF(title,''),name) AS title,
                    note, assessment_mode, NULL AS hint_policy, NULL AS due_date, NULL AS group_id FROM task_templates
                    WHERE id=? AND teacher_id=? AND archived=0""", (template_id, teacher_id)).fetchone()
                if task is None:
                    raise KeyError(template_id)
                tasks = [task]
            else:
                source = db.execute("SELECT course_id FROM classes WHERE id=? AND teacher_id=?",
                                    (source_class_id, teacher_id)).fetchone()
                if source_course_id and (source is None or source["course_id"] != source_course_id):
                    raise ValueError("源班级不在所选源课程中")
                if source is None:
                    raise KeyError(source_class_id)
                tasks = db.execute("SELECT * FROM assignments WHERE class_id=? AND archived=0 ORDER BY created_at DESC",
                                   (source_class_id,)).fetchall()
            results = []
            skipped = 0
            for task in tasks:
                if task["group_id"]:
                    skipped += 1
                    continue
                case = task["case_public_id"]
                if task["assessment_mode"] == "exam":
                    require_case(case, "exam")
                else:
                    require_case(case)
                for class_id in class_ids:
                    result = {"class_id": class_id, "class_name": names[class_id]}
                    if source_class_id is not None:
                        result["case_public_id"] = case
                    if db.execute("SELECT 1 FROM assignments WHERE class_id=? AND case_public_id=? AND archived=0",
                                  (class_id, case)).fetchone():
                        result.update(status="exists", message="该班已有此病例的进行中任务，未重复布置")
                    else:
                        task_id = self._insert_assignment(
                            db, class_id, teacher_id, case, task["title"], task["note"],
                            due_date or task["due_date"], None,
                            task["assessment_mode"], task["hint_policy"])
                        result.update(status="created", assignment_id=task_id)
                    results.append(result)
            if skipped:
                results.append({"status": "skipped_group_scoped", "count": skipped,
                                "message": f"{skipped} 项分组任务未复制（分组按班级独立，不能跨班复制）"})
        return results

    def assignment(self, assignment_id: str) -> dict:
        with self.accounts.connect() as db:
            row = db.execute("SELECT * FROM assignments WHERE id=?", (assignment_id,)).fetchone()
        if not row:
            raise KeyError(assignment_id)
        return dict(row) | {"archived": bool(row["archived"])}

    def class_assignments(self, class_id: str) -> list[dict]:
        with self.accounts.connect() as db:
            rows = db.execute("SELECT * FROM assignments WHERE class_id=? AND archived=0 ORDER BY created_at DESC",
                              (class_id,)).fetchall()
        return [dict(r) | {"archived": False} for r in rows]

    def archive_assignment(self, assignment_id: str, teacher_id: str) -> None:
        task = self.assignment(assignment_id)
        self.owned_class(task["class_id"], teacher_id)
        with self.accounts.connect() as db:
            db.execute("UPDATE assignments SET archived=1 WHERE id=?", (assignment_id,))

    def student_assignments(self, account_id: str) -> list[dict]:
        with self.accounts.connect() as db:
            rows = db.execute("""SELECT a.*, c.name AS class_name FROM assignments a
                JOIN classes c ON c.id=a.class_id JOIN class_members m ON m.class_id=c.id
                WHERE m.account_id=? AND a.archived=0 AND c.archived=0
                  AND (a.group_id IS NULL OR EXISTS (
                      SELECT 1 FROM class_group_members g WHERE g.group_id=a.group_id AND g.account_id=?))
                ORDER BY a.due_date IS NULL, a.due_date, a.created_at""",
                              (account_id, account_id)).fetchall()
        return [dict(r) for r in rows]

    def assignment_history(self, teacher_id: str, class_id: str | None = None) -> dict[str, dict | None]:
        """An absent link means independent practice; None means an out-of-scope task."""
        with self.accounts.connect() as db:
            rows = db.execute("""
                SELECT s.session_id, a.id AS assignment_id, a.title AS assignment_title,
                       a.archived AS assignment_archived, a.class_id, c.teacher_id,
                       m.account_id AS enrolled
                FROM assignment_sessions s JOIN assignments a ON a.id=s.assignment_id
                JOIN classes c ON c.id=a.class_id
                LEFT JOIN class_members m ON m.class_id=c.id AND m.account_id=s.account_id
                WHERE s.account_id IN (
                    SELECT cm.account_id FROM class_members cm JOIN classes cl ON cl.id=cm.class_id
                    WHERE cl.teacher_id=? AND (? IS NULL OR cl.id=?))
            """, (teacher_id, class_id, class_id)).fetchall()
        return {r["session_id"]: ({"assignment_id": r["assignment_id"], "assignment_title": r["assignment_title"],
                                   "assignment_archived": bool(r["assignment_archived"]), "class_id": r["class_id"]}
                                  if r["enrolled"] and r["teacher_id"] == teacher_id
                                  and (class_id is None or r["class_id"] == class_id) else None)
                for r in rows}

    def linked_sessions(self, assignment_id: str, account_id: str | None = None) -> list[dict]:
        query, params = "SELECT * FROM assignment_sessions WHERE assignment_id=?", [assignment_id]
        if account_id:
            query += " AND account_id=?"
            params.append(account_id)
        with self.accounts.connect() as db:
            return [dict(r) for r in db.execute(query + " ORDER BY started_at", params)]

    def link(self, assignment_id: str, account_id: str, session_id: str) -> None:
        with self.accounts.connect() as db:
            db.execute("INSERT INTO assignment_sessions VALUES (?,?,?,?)", (assignment_id, account_id, session_id, time.time()))


def _progress(states: list[SessionState], resolve=lambda s: s.score_snapshot) -> dict:
    """Status of one student's trainings for one assignment."""
    sealed = [s for s in states if s.sealed and s.score_snapshot]
    scores = [score for s in sealed if (score := resolve(s))]
    pending = next((s.session_id for s in reversed(scores) if s.status == "needs_review"), None)
    best = max((score.total_score / score.max_score for score in scores
                if score.status == "complete" and score.max_score), default=None)
    status = "completed" if sealed else "in_progress" if states else "not_started"
    current = next((s.session_id for s in reversed(states) if not s.sealed), None)
    latest = states[-1].session_id if states else None
    return {"status": status, "best_ratio": round(best, 4) if best is not None else None, "attempts": len(states),
            "open_session_id": current, "latest_session_id": latest,
            "latest_sealed_session_id": sealed[-1].session_id if sealed else None,
            "needs_review": bool(pending), **({"pending_session_id": pending} if pending else {})}


class ClassBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=60)


class ClassPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str | None = Field(default=None, min_length=1, max_length=60)
    archived: bool | None = None


class StudentRow(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    username: str = Field(min_length=1, max_length=64)
    display_name: str = Field(default="", max_length=80)


class StudentsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    students: list[StudentRow] = Field(min_length=1, max_length=300)


class AssignmentBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    case_public_id: str = Field(min_length=1, max_length=40)
    title: str = Field(default="", max_length=80)
    note: str = Field(default="", max_length=500)
    due_date: str | None = Field(default=None, max_length=10)
    group_id: str | None = Field(default=None, max_length=64)
    # 练习（默认，允许提示）或正式考核（服务端禁止提示）。旧任务不迁移，仍为练习。
    assessment_mode: Literal["practice", "exam"] = "practice"
    # 练习任务可显式禁止提示；考核任务固定禁止，提交值被忽略。
    hint_policy: Literal["allowed", "denied"] | None = None


class GroupBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=60)


class TemplateBody(BaseModel):
    assessment_mode: Literal["practice", "exam"] = "practice"
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=60)
    case_public_id: str = Field(min_length=1, max_length=40)
    title: str = Field(default="", max_length=80)
    note: str = Field(default="", max_length=500)


class TemplateAssignBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    class_ids: list[str] = Field(min_length=1, max_length=50)
    due_date: str | None = Field(default=None, max_length=10)


class CopyAssignmentsBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    target_class_ids: list[str] = Field(min_length=1, max_length=50)
    due_date: str | None = Field(default=None, max_length=10)


class SemesterBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=60)
    start_date: str | None = Field(default=None, max_length=10)
    end_date: str | None = Field(default=None, max_length=10)


class CourseBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=60)
    semester_id: str | None = Field(default=None, max_length=64)


class ClassCourseBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    course_id: str | None = Field(default=None, max_length=64)


class CourseReuseBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    target_course_id: str | None = Field(default=None, min_length=1, max_length=64)
    source_class_id: str = Field(min_length=1, max_length=64)
    target_class_ids: list[str] = Field(min_length=1, max_length=50)
    due_date: str | None = Field(default=None, max_length=10)


def build_router(get_roster: Callable[[], RosterStore], get_accounts: Callable[[], AccountStore],
                 get_repository: Callable, get_cases: Callable, current_teacher: Callable, current_owner: Callable,
                 development: Callable[[], bool],
                 is_training_stopped: Callable[[str, int], bool] | None = None,
                 is_department_enabled: Callable[[Any], bool] | None = None,
                 freeze_assessment_conditions: Callable[[SessionState, CaseDefinition | None, dict | None], dict] | None = None,
                 find_assessment_session: Callable[[str, str], tuple[str, dict] | None] | None = None,
                 practice_enabled: Callable[[], bool] = lambda: False, get_reviews=None) -> APIRouter:
    from .learning_progress import effective_score

    def resolve(state):
        return effective_score(state, get_reviews() if get_reviews else None)[0]

    router = APIRouter(prefix="/api")

    def roster() -> RosterStore:
        if auth_mode() != "local":
            raise HTTPException(409, "班级与任务需要独立账号模式（APP_AUTH_MODE=local）")
        return get_roster()

    def owned(class_id: str, teacher_id: str) -> dict:
        try:
            return roster().owned_class(class_id, teacher_id)
        except KeyError as exc:
            raise HTTPException(404, "班级不存在或不属于当前教师") from exc

    def states_for(assignment_id: str, account_id: str) -> list[SessionState]:
        states = []
        for link in roster().linked_sessions(assignment_id, account_id):
            try:
                states.append(get_repository().get(link["session_id"], account_id))
            except KeyError:
                continue
        return states

    def task_case(public_id: str, mode: str):
        return get_cases().resolve_for_student(public_id, include_unpublished=development(),
                                               practice=mode == "practice" and practice_enabled())

    def case_title(public_id: str, mode: str = "practice") -> dict:
        try:
            case = task_case(public_id, mode)
        except KeyError:
            return {"title": "病例不可用", "specialty": "", "available": False,
                    "unavailable_reason": "missing"}
        stopped = is_training_stopped is not None and is_training_stopped(case.case_id, case.version)
        department_enabled = is_department_enabled is None or is_department_enabled(case)
        return {"title": case.title, "specialty": case.specialty, "chief_complaint": case.chief_complaint,
                "case_version": case.version,
                "available": not stopped and department_enabled,
                "unavailable_reason": "stopped" if stopped else "department_disabled" if not department_enabled else None}

    # ---------------------------------------------------------------- teacher
    @router.get("/teacher/cases/{case_id}/versions/{version}/training-impact")
    def training_impact(case_id: str, version: int, teacher_id: str = Depends(current_teacher)) -> dict:
        try:
            case = get_cases().get(case_id, version)
        except KeyError as exc:
            raise HTTPException(404, "病例版本不存在") from exc
        current = case_title(case.public_id)
        result = {"current_version": current.get("case_version"), "tasks": [], "sessions": [],
                  "roster_available": auth_mode() == "local"}
        if not result["roster_available"]:
            return result
        store = roster()
        members = set()
        for cls in store.classes(teacher_id):
            members.update(store.member_ids(cls["id"]))
            if cls["archived"] or result["current_version"] != version:
                continue
            for task in store.class_assignments(cls["id"]):
                if task["case_public_id"] == case.public_id:
                    result["tasks"].append({"assignment_id": task["id"], "class_name": cls["name"],
                                            "title": task["title"] or case.title})
        # A learner may be in multiple classes. Count a pinned training only once.
        history = store.assignment_history(teacher_id)
        for member in sorted(members):
            for state in get_repository().list_for_owner(member):
                if history.get(state.session_id, {}) is None:
                    continue
                if (state.case_id, state.case_version) != (case.case_id, version):
                    continue
                score = state.score_snapshot if state.sealed else None
                result["sessions"].append({"session_id": state.session_id, "sealed": state.sealed,
                                           "total": score.total_score if score else None,
                                           "maximum": score.max_score if score else None})
        return result

    @router.get("/teacher/classes")
    def list_classes(teacher_id: str = Depends(current_teacher)) -> list[dict]:
        return roster().classes(teacher_id)

    @router.post("/teacher/classes")
    def create_class(body: ClassBody, teacher_id: str = Depends(current_teacher)) -> dict:
        return roster().create_class(teacher_id, body.name)

    @router.patch("/teacher/classes/{class_id}")
    def update_class(class_id: str, body: ClassPatch, teacher_id: str = Depends(current_teacher)) -> dict:
        owned(class_id, teacher_id)
        return roster().update_class(class_id, teacher_id, body.name, body.archived)

    @router.get("/teacher/classes/{class_id}")
    def class_detail(class_id: str, teacher_id: str = Depends(current_teacher)) -> dict:
        info = owned(class_id, teacher_id)
        store = roster()
        members = store.members(class_id)
        groups = store.groups(class_id)
        group_names = {g["id"]: g["name"] for g in groups}
        tasks = []
        # One consistent grade per attempt within this response; other
        # requests immediately see further teacher revisions.
        resolved = {}

        def class_score(state):
            key = (state.owner_id, state.session_id)
            if key not in resolved:
                resolved[key] = resolve(state)
            return resolved[key]

        for task in store.class_assignments(class_id):
            # A group-scoped assignment is counted over its group only; other classmates are not
            # part of the denominator and see nothing in their own task list.
            group_id = task.get("group_id")
            if group_id:
                audience_ids = next((set(g["member_ids"]) for g in groups if g["id"] == group_id), set())
            else:
                audience_ids = {m["id"] for m in members}
            audience = [m for m in members if m["id"] in audience_ids]
            progress = {m["id"]: _progress(states_for(task["id"], m["id"]), class_score) for m in audience}
            done = [p for p in progress.values() if p["status"] == "completed"]
            ratios = [p["best_ratio"] for p in done if p["best_ratio"] is not None]
            tasks.append({**task, "group": group_names.get(group_id) if group_id else None,
                          "case": case_title(task["case_public_id"], task["assessment_mode"]), "progress": progress,
                          "completed": len(done), "in_progress": sum(p["status"] == "in_progress" for p in progress.values()),
                          "average_ratio": round(sum(ratios) / len(ratios), 4) if ratios else None})
        history = store.assignment_history(teacher_id, class_id)
        for member in members:
            sessions = [s for s in get_repository().list_for_owner(member["id"])
                        if history.get(s.session_id, {}) is not None]
            sealed = [s for s in sessions if s.sealed and s.score_snapshot and s.score_snapshot.max_score]
            member["trainings"] = len(sessions)
            member["sealed"] = len(sealed)
            ratios = [score.total_score / score.max_score for s in sealed
                      if (score := class_score(s)) and score.status == "complete" and score.max_score]
            member["average_ratio"] = round(sum(ratios) / len(ratios), 4) if ratios else None
        return {**info, "archived": bool(info["archived"]), "course_name": course_name_of(info, teacher_id),
                "members": members, "groups": groups, "assignments": tasks}

    @router.post("/teacher/classes/{class_id}/students")
    def add_students(class_id: str, body: StudentsBody, teacher_id: str = Depends(current_teacher)) -> dict:
        owned(class_id, teacher_id)
        try:
            results = roster().add_students(class_id, teacher_id, [row.model_dump() for row in body.students])
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"results": results,
                "notice": "初始密码只显示这一次，请导出后分发；学生首次登录须修改密码。"}

    @router.delete("/teacher/classes/{class_id}/students/{account_id}")
    def remove_student(class_id: str, account_id: str, teacher_id: str = Depends(current_teacher)) -> dict:
        owned(class_id, teacher_id)
        roster().remove_student(class_id, teacher_id, account_id)
        return {"removed": True}

    def student_of(teacher_id: str, account_id: str) -> dict:
        if not roster().teaches(teacher_id, account_id):
            raise HTTPException(404, "学生不在你的班级中")
        return get_accounts().get(account_id)

    @router.post("/teacher/students/{account_id}/reset-password")
    def reset_password(account_id: str, teacher_id: str = Depends(current_teacher)) -> dict:
        student = student_of(teacher_id, account_id)
        password = temporary_password()
        get_accounts().issue_password(
            account_id, password, must_change=True, actor_id=teacher_id, entry="teacher_api",
        )
        return {"username": student["username"], "temporary_password": password,
                "notice": "新密码只显示这一次；该学生原有登录已失效，下次登录须修改密码。"}

    @router.post("/teacher/students/{account_id}/disable")
    def disable(account_id: str, teacher_id: str = Depends(current_teacher)) -> dict:
        student_of(teacher_id, account_id)
        changed = get_accounts().set_disabled(account_id, True, actor_id=teacher_id, entry="teacher_api")
        return {"disabled": True, "changed": changed}

    @router.post("/teacher/students/{account_id}/enable")
    def enable(account_id: str, teacher_id: str = Depends(current_teacher)) -> dict:
        student_of(teacher_id, account_id)
        changed = get_accounts().set_disabled(account_id, False, actor_id=teacher_id, entry="teacher_api")
        return {"disabled": False, "changed": changed}

    def validated_due_date(due_date: str | None) -> str | None:
        if not due_date:
            return None
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due_date):
            raise HTTPException(422, "截止日期格式须为 YYYY-MM-DD")
        try:
            date.fromisoformat(due_date)
        except ValueError as exc:
            raise HTTPException(422, "截止日期无效") from exc
        return due_date

    def validated_semester_dates(start_date: str | None, end_date: str | None) -> tuple[str | None, str | None]:
        start = validated_due_date(start_date)
        end = validated_due_date(end_date)
        if start and end and end < start:
            raise HTTPException(422, "学期结束日期不能早于开始日期")
        return start, end

    def course_name_of(class_row: dict, teacher_id: str) -> str | None:
        course_id = class_row.get("course_id")
        if not course_id:
            return None
        try:
            store = roster()
            with store.accounts.connect() as db:
                return store._course(db, course_id, teacher_id)["name"]
        except KeyError:
            return None

    def require_case(public_id: str, mode: str = "practice") -> dict:
        case = case_title(public_id, mode)
        if not case["available"]:
            raise HTTPException(422, "病例不存在或当前不可用于训练")
        return case

    @router.post("/teacher/classes/{class_id}/assignments")
    def create_assignment(class_id: str, body: AssignmentBody, teacher_id: str = Depends(current_teacher)) -> dict:
        owned(class_id, teacher_id)
        case = require_case(body.case_public_id, body.assessment_mode)
        due_date = validated_due_date(body.due_date)
        try:
            return roster().create_assignment(class_id, teacher_id, body.case_public_id,
                                              body.title or case["title"], body.note, due_date,
                                              body.group_id or None, body.assessment_mode,
                                              body.hint_policy)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.delete("/teacher/assignments/{assignment_id}")
    def archive_assignment(assignment_id: str, teacher_id: str = Depends(current_teacher)) -> dict:
        try:
            roster().archive_assignment(assignment_id, teacher_id)
        except KeyError as exc:
            raise HTTPException(404, "任务不存在或不属于当前教师") from exc
        return {"archived": True}

    # ---------------------------------------------------------------- groups
    @router.post("/teacher/classes/{class_id}/groups")
    def create_group(class_id: str, body: GroupBody, teacher_id: str = Depends(current_teacher)) -> dict:
        owned(class_id, teacher_id)
        return roster().create_group(class_id, teacher_id, body.name)

    @router.delete("/teacher/classes/{class_id}/groups/{group_id}")
    def delete_group(class_id: str, group_id: str, teacher_id: str = Depends(current_teacher)) -> dict:
        owned(class_id, teacher_id)
        try:
            roster().delete_group(class_id, teacher_id, group_id)
        except KeyError as exc:
            raise HTTPException(404, "分组不存在或不属于该班级") from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"deleted": True}

    @router.put("/teacher/classes/{class_id}/groups/{group_id}/students/{account_id}")
    def add_group_member(class_id: str, group_id: str, account_id: str,
                         teacher_id: str = Depends(current_teacher)) -> dict:
        owned(class_id, teacher_id)
        try:
            roster().set_group_member(class_id, teacher_id, group_id, account_id, True)
        except KeyError as exc:
            raise HTTPException(404, "分组不存在或不属于该班级") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"added": True}

    @router.delete("/teacher/classes/{class_id}/groups/{group_id}/students/{account_id}")
    def remove_group_member(class_id: str, group_id: str, account_id: str,
                            teacher_id: str = Depends(current_teacher)) -> dict:
        owned(class_id, teacher_id)
        try:
            roster().set_group_member(class_id, teacher_id, group_id, account_id, False)
        except KeyError as exc:
            raise HTTPException(404, "分组不存在或不属于该班级") from exc
        return {"removed": True}

    # ------------------------------------------------------------- templates
    @router.get("/teacher/task-templates")
    def list_templates(teacher_id: str = Depends(current_teacher)) -> list[dict]:
        return [{**template, "case": case_title(template["case_public_id"], template["assessment_mode"])}
                for template in roster().templates(teacher_id)]

    @router.post("/teacher/task-templates")
    def create_template(body: TemplateBody, teacher_id: str = Depends(current_teacher)) -> dict:
        case = require_case(body.case_public_id, body.assessment_mode)
        return {**roster().create_template(teacher_id, body.name, body.case_public_id,
                                           body.title or case["title"], body.note, body.assessment_mode),
                "case": case}

    @router.delete("/teacher/task-templates/{template_id}")
    def delete_template(template_id: str, teacher_id: str = Depends(current_teacher)) -> dict:
        try:
            roster().delete_template(template_id, teacher_id)
        except KeyError as exc:
            raise HTTPException(404, "模板不存在或不属于当前教师") from exc
        return {"deleted": True}

    @router.post("/teacher/task-templates/{template_id}/assign")
    def assign_template(template_id: str, body: TemplateAssignBody,
                        teacher_id: str = Depends(current_teacher)) -> dict:
        store = roster()
        due_date = validated_due_date(body.due_date)
        try:
            results = store.distribute(teacher_id, body.class_ids, due_date, require_case, template_id=template_id)
        except KeyError as exc:
            raise HTTPException(404, "模板或班级不存在或不属于当前教师") from exc
        return {"results": results, "notice": "按班级逐个布置；已有同病例进行中任务的班级未重复布置。"}

    @router.post("/teacher/classes/{class_id}/copy-assignments")
    def copy_assignments(class_id: str, body: CopyAssignmentsBody,
                         teacher_id: str = Depends(current_teacher)) -> dict:
        store = roster()
        due_date = validated_due_date(body.due_date)
        try:
            results = store.distribute(teacher_id, body.target_class_ids, due_date, require_case, source_class_id=class_id)
        except KeyError as exc:
            raise HTTPException(404, "班级不存在或不属于当前教师") from exc
        return {"results": results,
                "notice": "整班任务按病例复制；分组任务不跨班复制，已有同病例任务的班级跳过。"}

    # --------------------------------------------------- semesters & courses
    @router.get("/teacher/semesters")
    def list_semesters(teacher_id: str = Depends(current_teacher)) -> list[dict]:
        return roster().semesters(teacher_id)

    @router.post("/teacher/semesters")
    def create_semester(body: SemesterBody, teacher_id: str = Depends(current_teacher)) -> dict:
        start, end = validated_semester_dates(body.start_date, body.end_date)
        return roster().create_semester(teacher_id, body.name, start, end)

    @router.delete("/teacher/semesters/{semester_id}")
    def delete_semester(semester_id: str, teacher_id: str = Depends(current_teacher)) -> dict:
        try:
            roster().delete_semester(semester_id, teacher_id)
        except KeyError as exc:
            raise HTTPException(404, "学期不存在或不属于当前教师") from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"deleted": True}

    @router.get("/teacher/courses")
    def list_courses(teacher_id: str = Depends(current_teacher)) -> list[dict]:
        return roster().courses(teacher_id)

    @router.post("/teacher/courses")
    def create_course(body: CourseBody, teacher_id: str = Depends(current_teacher)) -> dict:
        try:
            return roster().create_course(teacher_id, body.name, body.semester_id or None)
        except KeyError as exc:
            raise HTTPException(404, "学期不存在或不属于当前教师") from exc

    @router.delete("/teacher/courses/{course_id}")
    def delete_course(course_id: str, teacher_id: str = Depends(current_teacher)) -> dict:
        try:
            roster().delete_course(course_id, teacher_id)
        except KeyError as exc:
            raise HTTPException(404, "课程不存在或不属于当前教师") from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"deleted": True}

    @router.put("/teacher/classes/{class_id}/course")
    def set_class_course(class_id: str, body: ClassCourseBody, teacher_id: str = Depends(current_teacher)) -> dict:
        owned(class_id, teacher_id)
        try:
            roster().set_class_course(class_id, teacher_id, body.course_id or None)
        except KeyError as exc:
            raise HTTPException(404, "课程不存在或不属于当前教师") from exc
        return {"linked": body.course_id or None}

    @router.post("/teacher/courses/{course_id}/reuse")
    def reuse_course(course_id: str, body: CourseReuseBody, teacher_id: str = Depends(current_teacher)) -> dict:
        store = roster()
        due_date = validated_due_date(body.due_date)
        try:
            results = store.distribute(teacher_id, body.target_class_ids, due_date, require_case,
                                       source_class_id=body.source_class_id, source_course_id=course_id,
                                       target_course_id=body.target_course_id)
        except KeyError as exc:
            raise HTTPException(404, "课程或班级不存在或不属于当前教师") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"results": results,
                "notice": "课程复用只复制任务设置（病例、标题、要求）；学生、分组与训练记录属于原班级，不随课程复制。"}

    # ---------------------------------------------------------------- student
    @router.get("/assignments")
    def my_assignments(owner_id: str = Depends(current_owner)) -> list[dict]:
        if auth_mode() != "local":
            return []
        result = []
        for task in roster().student_assignments(owner_id):
            result.append({**task, "case": case_title(task["case_public_id"], task["assessment_mode"]),
                           **_progress(states_for(task["id"], owner_id), resolve)})
        return result

    def _hint_policy_for(task: dict | None) -> str:
        # Server-enforced hint policy from the assignment row; legacy rows default to allowed
        # only in practice mode — a formal exam task must state its policy explicitly.
        mode = (task or {}).get("assessment_mode") or "practice"
        if mode == "exam":
            return "denied"
        return (task or {}).get("hint_policy") or "allowed"

    def _start_result(state: SessionState, resumed: bool) -> dict:
        # Kept to the historical two-field shape; the mode/policy are read from the frozen
        # conditions in session_detail, so old clients and exact-shape tests stay valid.
        return {"session_id": state.session_id, "resumed": resumed}

    @router.post("/assignments/{assignment_id}/start")
    def start_assignment(assignment_id: str, owner_id: str = Depends(current_owner)) -> dict:
        store = roster()
        task = next((t for t in store.student_assignments(owner_id) if t["id"] == assignment_id), None)
        if task is None:
            raise HTTPException(404, "任务不存在或你不在该班级")
        # Serialise starts per account+assignment in one IMMEDIATE transaction. Two simultaneous
        # requests therefore cannot each create an open training; the second sees the first link.
        with store.accounts.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            links = db.execute(
                "SELECT session_id FROM assignment_sessions WHERE assignment_id=? AND account_id=? "
                "ORDER BY started_at, rowid", (assignment_id, owner_id),
            ).fetchall()
            states: list[SessionState] = []
            for link in links:
                try:
                    states.append(get_repository().get(link["session_id"], owner_id))
                except KeyError:
                    continue
            open_state = next((state for state in reversed(states) if not state.sealed), None)
            if open_state is not None:
                db.commit()
                return _start_result(open_state, True)

            # Recovery window: conditions committed, but the task link did not. Re-link that same
            # frozen session instead of creating a second, differently configured training.
            if find_assessment_session is not None:
                frozen = find_assessment_session(assignment_id, owner_id)
                if frozen and frozen[0] not in {link["session_id"] for link in links}:
                    candidate_id, conditions = frozen
                    try:
                        recovered = get_repository().get(candidate_id, owner_id)
                    except KeyError:
                        # The snapshot committed before the session write. Restore its original version.
                        recovered = SessionState(session_id=candidate_id, owner_id=owner_id,
                                                 case_id=conditions["case_id"], case_version=conditions["case_version"],
                                                 timed_interview=conditions.get("timed_interview", False),
                                                 practice_revision=conditions.get("practice_revision", 0),
                                                 exam_decisions=conditions.get("exam_decisions", []))
                        get_repository().create(recovered)
                    db.execute("INSERT INTO assignment_sessions VALUES (?,?,?,?)",
                               (assignment_id, owner_id, recovered.session_id, time.time()))
                    if not recovered.sealed:
                        db.commit()
                        return _start_result(recovered, True)

            try:
                case = task_case(task["case_public_id"], task["assessment_mode"])
            except KeyError as exc:
                raise HTTPException(404, "病例当前不可用于训练") from exc
            if is_training_stopped is not None and is_training_stopped(case.case_id, case.version):
                # The assignment follows the newest published version; never fall back to an older
                # published version when that newest one has been stopped.
                raise HTTPException(409, "该病例版本已停止接受新训练，请联系教师重新选版")
            if is_department_enabled is not None and not is_department_enabled(case):
                raise HTTPException(409, "该病例所属科室或亚专科未启用，暂不可开始新训练")
            state = get_cases().new_session(case, owner_id)
            if freeze_assessment_conditions is not None:
                freeze_assessment_conditions(state, case, task)
            get_repository().create(state)
            db.execute("INSERT INTO assignment_sessions VALUES (?,?,?,?)",
                       (assignment_id, owner_id, state.session_id, time.time()))
            db.commit()
            return _start_result(state, False)

    @router.get("/assignments/{assignment_id}/conditions")
    def assignment_conditions(assignment_id: str, owner_id: str = Depends(current_owner)) -> dict:
        """The conditions this assignment's trainings run under, for the student's own view."""
        store = roster()
        task = next((t for t in store.student_assignments(owner_id) if t["id"] == assignment_id), None)
        if task is None:
            raise HTTPException(404, "任务不存在或你不在该班级")
        mode = task.get("assessment_mode") or "practice"
        return {
            "assignment_id": assignment_id,
            "assessment_mode": mode,
            "assessment_mode_label": "正式考核" if mode == "exam" else "练习",
            "hint_policy": _hint_policy_for(task),
        }

    return router
