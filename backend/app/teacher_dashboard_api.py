"""Read-only class overview for teachers: overview -> per case -> per training.

Shows original rule scores only (teacher score reviews are stored separately and are not merged).
Scores are engineering rule results on unreviewed draft cases, not formal grades.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import time
from collections import defaultdict
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field

from .learning_progress import resolve_revisions
from .history_coverage import history_coverage
from .learning_analysis import practice_progress
from .integration.turns import empty_stats
from .teacher_scope import teacher_member_ids

logger = logging.getLogger(__name__)

STAGES = ("病史采集", "检查选择", "鉴别诊断", "诊断", "治疗")


class SnapshotRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_id: str = Field(min_length=1, max_length=128)
    course_id: str = Field(min_length=1, max_length=64)


def _ratio(score: float, maximum: float) -> float | None:
    return round(score / maximum, 4) if maximum else None


def build_dashboard(states, case_lookup, people, get_score_reviews: Callable | None = None) -> dict:
    trainings = []
    by_case: dict[str, dict] = {}
    for state in states:
        try:
            case = case_lookup(state)
        except KeyError:
            continue
        snapshot = state.score_snapshot
        reviews = get_score_reviews().list(state.session_id, state.owner_id) if get_score_reviews else []
        effective, valid_review = resolve_revisions(state, reviews)
        latest_review = reviews[-1] if valid_review else None
        pending = bool(effective and effective.status == "needs_review")
        coverage = history_coverage(state.events)
        person = people.get(state.owner_id) or {}
        stage_scores: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
        if snapshot:
            for item in snapshot.items:
                stage_scores[item.stage][0] += item.score
                stage_scores[item.stage][1] += item.max_score
        trainings.append({
            "session_id": state.session_id,
            "summary_id": state.session_id[:8],
            "owner_id": state.owner_id,
            "username": person.get("username", state.owner_id),
            "display_name": person.get("display_name", ""),
            "case_id": case.case_id,
            "public_id": case.public_id,
            "case_version": case.version,
            "title": case.title,
            "sealed": state.sealed,
            "question_count": coverage["question_count"],
            "history_domains": coverage["covered"],
            "history_domains_total": coverage["total"],
            "score_status": snapshot.status if snapshot else None,
            "review_pending": pending,
            "score_total": snapshot.total_score if snapshot else None,
            "score_max": snapshot.max_score if snapshot else None,
            "score_ratio": _ratio(snapshot.total_score, snapshot.max_score) if snapshot else None,
            "stage_scores": {stage: {"score": stage_scores[stage][0], "max_score": stage_scores[stage][1]}
                             for stage in STAGES if stage in stage_scores},
            "review": ({"revision": latest_review["revision"], "teacher_id": latest_review["teacher_id"],
                        "created_at": latest_review["created_at"], "total_score": latest_review["snapshot"]["total_score"],
                        "max_score": latest_review["snapshot"]["max_score"]}
                       if latest_review else None),
            "stage_ratios": {stage: _ratio(*stage_scores[stage]) for stage in STAGES if stage in stage_scores},
        })
        bucket = by_case.setdefault(case.case_id, {
            "case_id": case.case_id, "public_id": case.public_id, "title": case.title,
            "specialty": case.specialty, "trainings": 0, "sealed": 0, "needs_review": 0,
            "_ratios": [], "_stages": defaultdict(lambda: [0.0, 0.0]), "_items": {},
        })
        bucket["trainings"] += 1
        if not snapshot:
            continue
        bucket["sealed"] += 1
        bucket["needs_review"] += pending
        if snapshot.max_score:
            bucket["_ratios"].append(snapshot.total_score / snapshot.max_score)
        descriptions = {item.item_id: item.description for item in case.rubric}
        descriptions["exam_stewardship"] = "检查合理性（避免无关检查）"
        for item in snapshot.items:
            bucket["_stages"][item.stage][0] += item.score
            bucket["_stages"][item.stage][1] += item.max_score
            entry = bucket["_items"].setdefault(item.item_id, {
                "item_id": item.item_id, "stage": item.stage,
                "description": descriptions.get(item.item_id, item.item_id), "attempts": 0, "lost": 0})
            entry["attempts"] += 1
            entry["lost"] += item.score < item.max_score
    cases = []
    for bucket in by_case.values():
        ratios = bucket.pop("_ratios")
        stages = bucket.pop("_stages")
        items = bucket.pop("_items")
        missed = sorted((dict(entry, loss_rate=round(entry["lost"] / entry["attempts"], 4))
                         for entry in items.values() if entry["lost"]),
                        key=lambda entry: (-entry["loss_rate"], -entry["lost"], entry["item_id"]))
        cases.append(dict(bucket,
                          average_ratio=round(sum(ratios) / len(ratios), 4) if ratios else None,
                          stage_ratios={stage: _ratio(*stages[stage]) for stage in STAGES if stage in stages},
                          frequently_lost=missed[:5]))
    cases.sort(key=lambda case: case["public_id"])
    sealed = [t for t in trainings if t["score_ratio"] is not None]
    return {
        "overview": {
            "trainings": len(trainings),
            "students": len({t["owner_id"] for t in trainings}),
            "sealed": sum(t["sealed"] for t in trainings),
            "needs_review": sum(t["review_pending"] for t in trainings),
            "average_ratio": round(sum(t["score_ratio"] for t in sealed) / len(sealed), 4) if sealed else None,
        },
        "cases": cases,
        "trainings": trainings,
        "notice": "原规则评分，病例未经医学审核，未合并教师裁定；仅用于教学复盘，不是正式成绩。",
    }


def build_router(get_repository: Callable, get_cases: Callable, get_accounts: Callable, current_teacher: Callable,
                 get_roster: Callable | None = None, get_turn_stats: Callable | None = None,
                 get_turn_budget: Callable | None = None, get_score_reviews: Callable | None = None):
    router = APIRouter(prefix="/api/teacher")

    @router.get("/dashboard")
    def dashboard(class_id: str | None = None, teacher_id: str = Depends(current_teacher)) -> dict:
        members = set(teacher_member_ids(get_roster, teacher_id, class_id))
        history = get_roster().assignment_history(teacher_id, class_id)
        states = [state for state in get_repository().list_all() if state.owner_id in members
                  and history.get(state.session_id, {}) is not None]
        people = get_accounts().directory(state.owner_id for state in states)
        result = build_dashboard(states, get_cases().for_session, people, get_score_reviews)
        result["practice_progress"] = practice_progress(states, get_cases().for_session)
        for training in result["trainings"]:
            training.update(history.get(training["session_id"], {}))
        return result

    @router.get("/classes/{class_id}/gradebook")
    def gradebook(class_id: str, teacher_id: str = Depends(current_teacher)) -> dict:
        if get_roster is None:
            raise HTTPException(404, "班级成绩册未启用")
        member_ids = set(teacher_member_ids(get_roster, teacher_id, class_id))
        roster = get_roster()
        members = roster.members(class_id)
        people = get_accounts().directory(member_ids)
        assignments = roster.class_assignments(class_id)
        link_by_session = roster.assignment_history(teacher_id, class_id)
        rows = []
        for state in get_repository().list_all():
            link = link_by_session.get(state.session_id, {})
            if state.owner_id not in member_ids or link is None:
                continue
            try:
                case = get_cases().for_session(state)
            except KeyError:
                continue
            snapshot = state.score_snapshot
            reviews = get_score_reviews().list(state.session_id, state.owner_id) if get_score_reviews else []
            effective, valid_review = resolve_revisions(state, reviews)
            latest = reviews[-1] if valid_review else None
            stage_scores: dict[str, dict[str, float]] = {}
            item_scores = []
            if snapshot:
                for item in snapshot.items:
                    bucket = stage_scores.setdefault(item.stage, {"score": 0.0, "max_score": 0.0})
                    bucket["score"] += item.score
                    bucket["max_score"] += item.max_score
                    item_scores.append({"item_id": item.item_id, "stage": item.stage,
                                        "score": item.score, "max_score": item.max_score, "hit": item.hit})
            person = people.get(state.owner_id) or {}
            rows.append({
                "session_id": state.session_id, "summary_id": state.session_id[:8],
                "owner_id": state.owner_id, "username": person.get("username", state.owner_id),
                "display_name": person.get("display_name", ""),
                "assignment_id": link.get("assignment_id"), "assignment_title": link.get("assignment_title", ""),
                "assignment_archived": link.get("assignment_archived", False),
                "case_public_id": case.public_id, "case_version": case.version, "title": case.title,
                "sealed_at": snapshot.generated_at.isoformat() if snapshot else None,
                "sealed": state.sealed, "status": "已封存" if state.sealed else "进行中",
                "score_status": effective.status if effective else None,
                "total_score": snapshot.total_score if snapshot else None,
                "max_score": snapshot.max_score if snapshot else None,
                "ratio": _ratio(snapshot.total_score, snapshot.max_score) if snapshot else None,
                "stage_scores": stage_scores, "item_scores": item_scores,
                "review": ({"revision": latest["revision"], "teacher_id": latest["teacher_id"],
                            "created_at": latest["created_at"], "total_score": latest["snapshot"]["total_score"],
                            "max_score": latest["snapshot"]["max_score"]} if latest else None),
            })
        return {"class_id": class_id, "members": members, "assignments": assignments, "rows": rows,
                "notice": "系统原分与教师复核分开；未封存学生不按 0 分计入平均。"}

    @router.post("/classes/{class_id}/gradebook/snapshots")
    def capture(class_id: str, body: SnapshotRequest, teacher_id: str = Depends(current_teacher)) -> dict:
        teacher_member_ids(get_roster, teacher_id, class_id)
        roster = get_roster()
        with roster.accounts.connect() as db:
            # Keep membership, class and course fixed while reading the gradebook.
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("""SELECT id, course_id FROM gradebook_snapshots
                WHERE class_id=? AND teacher_id=? AND request_id=?""",
                (class_id, teacher_id, body.request_id)).fetchone()
            if existing:
                if existing["course_id"] != body.course_id:
                    raise HTTPException(409, "该请求已用于其他课程")
                return {"id": existing["id"]}
            context = db.execute("""SELECT c.name, co.name, s.id, s.name FROM classes c
                JOIN courses co ON co.id=c.course_id AND co.teacher_id=c.teacher_id
                JOIN semesters s ON s.id=co.semester_id AND s.teacher_id=c.teacher_id
                WHERE c.id=? AND c.teacher_id=? AND co.id=?""",
                (class_id, teacher_id, body.course_id)).fetchone()
            if not context:
                raise HTTPException(409, "课程已变更或未关联学期，请刷新班级信息")
            book = gradebook(class_id, teacher_id)
            rows = [row for row in book["rows"] if row["assignment_id"]]
            expected = {(r[0], r[1], r[2]) for r in db.execute("""
                SELECT s.session_id, s.account_id, a.id FROM assignment_sessions s
                JOIN assignments a ON a.id=s.assignment_id
                JOIN class_members m ON m.class_id=a.class_id AND m.account_id=s.account_id
                WHERE a.class_id=?""", (class_id,))}
            if expected != {(r["session_id"], r["owner_id"], r["assignment_id"]) for r in rows}:
                raise HTTPException(409, "任务训练或病例版本缺失，未保存快照，请核对训练记录")
            groups = {g["id"]: g for g in roster.groups(class_id)}
            started = {(r["assignment_id"], r["owner_id"]) for r in rows}
            for task in book["assignments"]:
                group = groups.get(task["group_id"])
                if task["group_id"] and not group:
                    raise HTTPException(409, "任务分组缺失，未保存快照")
                for member in book["members"]:
                    if group and member["id"] not in group["member_ids"]:
                        continue
                    if (task["id"], member["id"]) not in started:
                        rows.append({"owner_id": member["id"], "username": member["username"],
                                     "display_name": member["display_name"], "assignment_id": task["id"],
                                     "assignment_title": task["title"], "assignment_archived": False,
                                     "case_public_id": task["case_public_id"], "case_version": None,
                                     "session_id": None, "sealed": False, "status": "未开训",
                                     "total_score": None, "max_score": None, "review": None})
            if not rows:
                raise HTTPException(409, "本班暂无应训学生或任务训练记录")
            group_by_member = {uid: g["name"] for g in groups.values() for uid in g["member_ids"]}
            for row in rows:
                row["group_name"] = group_by_member.get(row["owner_id"])
            payload = json.dumps(rows, ensure_ascii=False, allow_nan=False)
            saved = db.execute("""INSERT INTO gradebook_snapshots
                (class_id,teacher_id,request_id,captured_at,class_name,course_id,course_name,
                 semester_id,semester_name,payload) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (class_id, teacher_id, body.request_id, time.time(), context[0], body.course_id,
                 context[1], context[2], context[3], payload))
            return {"id": saved.lastrowid}

    @router.get("/classes/{class_id}/gradebook/snapshots")
    def snapshots(class_id: str, teacher_id: str = Depends(current_teacher)) -> list[dict]:
        teacher_member_ids(get_roster, teacher_id, class_id)
        with get_roster().accounts.connect() as db:
            return [dict(row) for row in db.execute("""SELECT id, captured_at, class_name, course_name,
                semester_name FROM gradebook_snapshots WHERE class_id=? AND teacher_id=? ORDER BY id DESC""",
                (class_id, teacher_id))]

    @router.get("/classes/{class_id}/gradebook/snapshots/{snapshot_id}")
    def snapshot_detail(class_id: str, snapshot_id: int, teacher_id: str = Depends(current_teacher)) -> dict:
        members = set(teacher_member_ids(get_roster, teacher_id, class_id))
        with get_roster().accounts.connect() as db:
            saved = db.execute("""SELECT payload FROM gradebook_snapshots
                WHERE id=? AND class_id=? AND teacher_id=?""", (snapshot_id, class_id, teacher_id)).fetchone()
        if not saved:
            raise HTTPException(404, "未找到本班成绩快照")
        captured = json.loads(saved["payload"])
        visible = [row for row in captured if row["owner_id"] in members]
        return {"id": snapshot_id, "rows": visible, "hidden_count": len(captured) - len(visible)}

    @router.get("/classes/{class_id}/gradebook.csv", response_class=PlainTextResponse)
    def gradebook_csv(class_id: str, teacher_id: str = Depends(current_teacher)) -> PlainTextResponse:
        data = gradebook(class_id, teacher_id)
        stream = io.StringIO()
        fields = ["学生", "账号", "任务", "病例", "版本", "训练号", "状态", "系统原分", "满分", "得分率",
                  "教师复核版本", "复核总分", "复核满分", "分项明细", "任务编号", "任务已撤回"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in data["rows"]:
            review = row.get("review") or {}
            writer.writerow({
                "学生": row.get("display_name") or row.get("username"), "账号": row.get("username"),
                "任务": row.get("assignment_title", ""), "病例": row.get("case_public_id"),
                "任务编号": row["assignment_id"], "任务已撤回": row["assignment_archived"] if row["assignment_id"] else None,
                "版本": row.get("case_version"), "训练号": row["session_id"], "状态": ("已封存，待复核" if row.get("score_status") == "needs_review"
                                                       and not review else row.get("status")),
                "系统原分": row.get("total_score"), "满分": row.get("max_score"), "得分率": row.get("ratio"),
                "教师复核版本": review.get("revision"), "复核总分": review.get("total_score"),
                "复核满分": review.get("max_score"),
                "分项明细": json.dumps(row.get("item_scores", []), ensure_ascii=False, separators=(",", ":")),
            })
        return PlainTextResponse(stream.getvalue(), media_type="text/csv; charset=utf-8")

    @router.get("/observability")
    def observability(teacher_id: str = Depends(current_teacher), case_id: str | None = None,
                      date_from: str | None = None, date_to: str | None = None) -> dict:
        # Read-only, teacher-only observability over the trusted turn/call store. A teacher sees
        # only the trusted turns of the students enrolled in their own classes (the existing
        # class-ownership relationship); tool-call stats follow the same scoped turns. Optional
        # case/date filters narrow the same scoped rows — they never widen the scope. Distinguish
        # "no data yet" (store absent / no turns table) from "statistics unavailable" (corrupted
        # or incomplete store): the former is a legitimate empty state, the latter is an error.
        if get_turn_stats is None:
            raise HTTPException(404, "可观测统计未启用")
        try:
            owner_ids = _teacher_member_ids(get_roster, teacher_id)
        except Exception as exc:
            # A roster/query failure is not "no class": refuse to serve statistics and keep the
            # diagnostic server-side. Never fall back to the full library here.
            logger.warning("observability roster lookup failed for teacher=%s: %s", teacher_id, type(exc).__name__)
            raise HTTPException(503, "统计暂不可用") from exc
        case_ids = [case_id] if case_id else None
        try:
            result = get_turn_stats(owner_ids, case_ids, date_from, date_to)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except Exception as exc:
            logger.warning("observability stats failed for teacher=%s: %s", teacher_id, type(exc).__name__)
            raise HTTPException(503, "统计暂不可用") from exc
        if not result.get("ok") and result.get("reason") not in ("not_found", "not_initialized"):
            raise HTTPException(503, result.get("error", "统计暂不可用"))
        stats = result["stats"] if result.get("ok") else empty_stats()
        body: dict = {"ok": True, "stats": stats}
        if not result.get("ok"):
            body["store_note"] = result.get("error")
        budget, budget_note = _budget(get_turn_budget, stats.get("turns_today"))
        if budget is not None:
            budget["scope"] = "teacher-owned class members; independent of case/date filters"
            if case_ids is not None or date_from is not None or date_to is not None:
                from .turn_budget import budget_status

                try:
                    daily = get_turn_stats(owner_ids, None, None, None)
                    if not daily.get("ok"):
                        raise ValueError("daily statistics unavailable")
                    budget.update(budget_status(budget, daily["stats"]["turns_today"]))
                except Exception as exc:
                    logger.warning("daily budget statistics failed: %s", type(exc).__name__)
                    budget.update(budget_status(budget, None))
                    budget_note = "今日回合统计不可用，预算状态未知"
        if budget_note:
            body["budget_note"] = budget_note
        if budget is not None or get_turn_budget is not None:
            body["budget"] = budget
        return body

    return router


def _budget(get_turn_budget: Callable | None, turns_today: int | None) -> tuple[dict | None, str | None]:
    """Load the configured budget and merge today's count; failures degrade to a note, never a claim."""
    from .turn_budget import budget_status

    if get_turn_budget is None:
        return None, None
    try:
        config = get_turn_budget()
    except Exception as exc:
        logger.warning("turn budget lookup failed: %s", type(exc).__name__)
        return None, "预算配置不可用"
    if config is None:
        return None, None
    return budget_status(config, turns_today), None


def _teacher_member_ids(get_roster: Callable | None, teacher_id: str) -> list[str]:
    """The student account ids across all classes owned by ``teacher_id``.

    Returns an empty list only for a genuinely empty roster; a lookup/query failure raises so the
    caller can report "statistics unavailable" rather than silently treating it as "no data".
    """
    return teacher_member_ids(get_roster, teacher_id)
