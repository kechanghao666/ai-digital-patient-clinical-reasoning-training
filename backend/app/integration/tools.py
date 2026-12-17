from __future__ import annotations

import logging
import sqlite3
from typing import Any, Callable

from ..adapters import diagnosis_leak_terms
from ..case_store import CaseStore
from ..models import ActionKind, CaseDefinition, ClinicalState, Event, SessionState
from ..scoring import student_score_snapshot
from ..storage import SessionRepository
from . import turns as turn_states
from .knowledge import BasisEntry, KnowledgeStore
from .turns import Turn, TurnError, TurnStore

MAX_FAILED_CALLS = 3
FEEDBACK_STAGES = ("病史采集", "检查选择", "鉴别诊断", "诊断", "治疗")
MAX_COMMENT = 600
MAX_IMPROVEMENT = 300
FORBIDDEN_MARKERS = ("sentinel", "traceback", "api_key", "turn_token", "secret")


def sealed_transitions(state: SessionState, case: CaseDefinition) -> dict[str, list[tuple[Event, str]]]:
    """Route only recorded transitions using the rules of this session's frozen case."""
    rows: dict[str, list[tuple[Event, str]]] = {"检查选择": [], "治疗": []}
    rules = {r.rule_id: r for r in state.evolution_rules(case)}
    for event in state.events[:state.seal_seq or 0]:
        rule = rules.get(event.rule_id)
        if rule is None:
            continue
        stage = "治疗"
        if rule.anchor_event.startswith("missing_exam:"):
            required_id = rule.anchor_event.partition(":")[2]
            required = next(e.standard_name for e in case.exams if e.exam_id == required_id)
            stage, label = "检查选择", f"错误环节：检查选择，规定时间内未开立检查（{required}）"
            if rule.diversion_exam:
                label = f"错误环节：检查选择，开立了{rule.diversion_exam}，截至模拟第{rule.delay_minutes}分钟仍未开立{required}"
        elif rule.anchor_event.startswith("order_exam:"):
            stage, label = "检查选择", "开立检查"
        elif rule.delay_anchor_exam and rule.delay_exclusion_treatments:
            label = "错误环节：治疗处置未及时执行"
        elif rule.delay_anchor_exam:
            label = "检查回报后达到模拟时限"
        elif rule.anchor_event == "sim_wrong_done" and rule.effect.to_state == ClinicalState.DETERIORATING:
            label = "错误环节：治疗处置，演练中终止必要评估"
        elif rule.anchor_event == "sim_alternative_done":
            label = "演练指定的例外路径"
        elif rule.anchor_event == "sim_primary_done" and rule.from_state == ClinicalState.DETERIORATING:
            label = "已补做主要处置，保留此前演练事件"
        else:
            label = "确认执行处置"
        if rule.effect.to_state == ClinicalState.STABILIZED:
            label += "，模拟病情转为稳定"
        rows[stage].append((event, label))
    return rows


def compact_item_error(items) -> str | None:
    """Give actionable validation errors without copying any submitted data into the audit."""
    expected = {"stage", "comment", "improvement"}
    stages = "、".join(FEEDBACK_STAGES)
    if not isinstance(items, list) or len(items) != len(FEEDBACK_STAGES):
        return f"请一次提交五项列表，每个环节各一项（{stages}）"
    seen = set()
    for index, item in enumerate(items, 1):
        if not isinstance(item, dict):
            return f"第{index}项应为包含 stage、comment、improvement 的对象"
        if missing := expected.difference(item):
            return f"第{index}项缺少字段 " + "、".join(sorted(missing))
        if set(item) != expected:
            return f"第{index}项有多余字段，仅保留 stage、comment、improvement"
        stage = item["stage"]
        if not isinstance(stage, str) or stage not in FEEDBACK_STAGES:
            return f"第{index}项 stage 应为以下环节之一（{stages}）"
        if stage in seen:
            return f"第{index}项 stage 重复，每个环节只写一次（{stages}）"
        seen.add(stage)
    return None


def _fail(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": code, "message": message}


class TrustedToolService:
    """Tool logic behind the MCP server.

    Rules enforced here, never delegated to the caller:
    * identity (owner, session, case, version) is resolved from the backend turn registry via an
      opaque token; no tool accepts a session id, owner id, fact text, score or any authoritative
      state as an argument;
    * patient turns work only while the session is unsealed and unchanged since the turn began;
    * feedback turns work only for sealed sessions and can only add commentary, never scores.
    """

    def __init__(
        self,
        turns: TurnStore,
        repository: SessionRepository,
        cases: CaseStore,
        knowledge: KnowledgeStore,
    ):
        self.turns = turns
        self.repository = repository
        self.cases = cases
        self.knowledge = knowledge

    # ----------------------------------------------------------------- binding helpers
    def _bind(self, token: str, kind: str, allow: tuple[str, ...] = (turn_states.OPEN,)) -> tuple[Turn, SessionState, CaseDefinition]:
        turn = self.turns.resolve(token, kind=kind, allow=allow)
        try:
            state = self.repository.get(turn.session_id, turn.owner_id)
        except KeyError as exc:
            raise TurnError("session_missing", "session is not available", turn.turn_id) from exc
        if state.case_id != turn.case_id or state.case_version != turn.case_version:
            raise TurnError("case_mismatch", "session case no longer matches the turn", turn.turn_id)
        try:
            self.cases.reload()
        except (ValueError, OSError) as exc:
            self.turns.cancel(turn.turn_id, "case_invalid")
            raise TurnError("case_invalid", "case library is not available", turn.turn_id) from exc
        try:
            case = self.cases.for_session(state)
        except KeyError as exc:
            self.turns.cancel(turn.turn_id, "case_missing")
            raise TurnError("case_missing", "case version is not available", turn.turn_id) from exc
        if kind == turn_states.PATIENT:
            if state.sealed:
                self.turns.cancel(turn.turn_id, "session_sealed")
                raise TurnError("session_sealed", "session is sealed", turn.turn_id)
            if state.state_version != turn.state_version:
                self.turns.cancel(turn.turn_id, "state_changed")
                raise TurnError("state_changed", "session changed after this turn began", turn.turn_id)
        else:
            if not state.sealed:
                raise TurnError("not_sealed", "feedback is only available after sealing", turn.turn_id)
        return turn, state, case

    def _guard(self, token: str, kind: str, tool: str, body: Callable[[Turn, SessionState, CaseDefinition], dict[str, Any]], allow: tuple[str, ...] = (turn_states.OPEN,)) -> dict[str, Any]:
        turn_id: str | None = None
        try:
            turn, state, case = self._bind(token, kind, allow)
            turn_id = turn.turn_id
            failures = sum(1 for c in self.turns.calls(turn.turn_id) if not c["ok"])
            if failures >= MAX_FAILED_CALLS:
                self.turns.cancel(turn.turn_id, "too_many_failures")
                raise TurnError("turn_cancelled", "turn cancelled after repeated invalid calls")
            result = body(turn, state, case)
        except TurnError as exc:
            audited = turn_id or exc.turn_id
            if audited:
                self.turns.record_call(audited, tool, False, exc.code)
                if tool == "submit_fact_selection":
                    closed = exc.code in {"turn_submitted", "turn_expired", "turn_finalized", "turn_cancelled"}
                    semantic = "submit_fact_selection_not_open" if closed else "submit_fact_selection_failed"
                    self.turns.record_boundary(audited, semantic, exc.code)
            return _fail(exc.code, str(exc))
        detail = ""
        if not result.get("ok"):
            # Record the validator's de-identified reason (error category / stage), never the
            # caller payload, model payload, case text or credentials.
            detail = str(result.get("error") or "")
            message = str(result.get("message") or "")
            if message and message != detail:
                detail = f"{detail}: {message}"
        self.turns.record_call(turn.turn_id, tool, bool(result.get("ok")), detail)
        return result

    # ---------------------------------------------------------------- patient tools
    def get_turn_context(self, turn_token: str) -> dict[str, Any]:
        def body(turn: Turn, state: SessionState, case: CaseDefinition) -> dict[str, Any]:
            facts = {fact.fact_id: fact for fact in case.facts}
            candidates = [
                {"fact_id": fid, "content": facts[fid].content}
                for fid in turn.candidate_fact_ids
                if fid in facts
            ]
            return {
                "ok": True,
                "question": turn.question,
                "candidates": candidates,
                "rules": (
                    "只能从 candidates 中选择与本次提问直接相关的事实；"
                    "不得补充 candidates 之外的信息；与提问无关或不确定时提交空列表。"
                ),
            }

        return self._guard(turn_token, turn_states.PATIENT, "get_turn_context", body)

    def submit_fact_selection(self, turn_token: str, fact_ids: list[str]) -> dict[str, Any]:
        def body(turn: Turn, state: SessionState, case: CaseDefinition) -> dict[str, Any]:
            if not isinstance(fact_ids, list) or not all(isinstance(item, str) for item in fact_ids):
                self.turns.record_boundary(
                    turn.turn_id, "submit_fact_selection_rejected",
                    detail="invalid_selection: fact_ids must be a list of strings",
                )
                return _fail("invalid_selection", "fact_ids must be a list of strings")
            unique = list(dict.fromkeys(fact_ids))
            allowed = set(turn.candidate_fact_ids)
            if any(item not in allowed for item in unique):
                self.turns.record_boundary(
                    turn.turn_id, "submit_fact_selection_rejected",
                    detail="unauthorized_fact: selection contains a fact that is not a candidate for this turn",
                )
                return _fail("unauthorized_fact", "selection contains a fact that is not a candidate for this turn")
            if not self.turns.submit(turn.turn_id, {"fact_ids": unique}, observe_patient_submit=True):
                self.turns.record_boundary(
                    turn.turn_id, "submit_fact_selection_not_open",
                    detail="turn_not_open: selection was already submitted or the turn closed",
                )
                return _fail("turn_not_open", "selection was already submitted or the turn closed")
            try:
                self.turns.record_boundary(turn.turn_id, "submit_fact_selection_committed")
            except sqlite3.Error:
                # The selection is already committed. Its atomic pre-commit sample remains available.
                logging.getLogger(__name__).warning("MCP post-commit sample unavailable")
            return {
                "ok": True,
                "selected": unique,
                "note": "最终的患者回答由系统依据所选事实生成，无需也不得自行复述其他内容。",
            }

        return self._guard(turn_token, turn_states.PATIENT, "submit_fact_selection", body)

    # --------------------------------------------------------------- feedback tools
    def get_sealed_review(self, turn_token: str) -> dict[str, Any]:
        def body(turn: Turn, state: SessionState, case: CaseDefinition) -> dict[str, Any]:
            snapshot = state.score_snapshot
            if snapshot is None:
                return _fail("no_score", "sealed score snapshot is not available")
            snapshot = student_score_snapshot(snapshot, case)
            rubric = {item.item_id: item for item in case.rubric}
            seal_seq = state.seal_seq if state.seal_seq is not None else len(state.events)
            events = [_event_digest(event, case) for event in state.events[:seal_seq]]
            for event in events:
                event.pop("diagnosis", None)
            return {
                "ok": True,
                "case": {"title": case.title, "specialty": case.specialty, "learning_goals": case.learning_goals},
                "score": {
                    "status": snapshot.status,
                    "total": snapshot.total_score,
                    "max": snapshot.max_score,
                    "items": [
                        {
                            "item_id": item.item_id,
                            "stage": item.stage,
                            "description": (
                                "诊断结论" if item.stage == "诊断"
                                else rubric[item.item_id].description if item.item_id in rubric else ""
                            ),
                            "hit": item.hit,
                            "score": item.score,
                            "max_score": item.max_score,
                            "reason": item.reason,
                            "evidence_event_ids": item.evidence_event_ids,
                        }
                        for item in snapshot.items
                    ],
                },
                "submissions": {
                    "diagnosis_submitted": state.diagnosis_submission is not None,
                    "differential": (state.differential_submission or {}).get("candidates", []),
                    "treatment": (state.treatment_submission or {}).get("treatment_id"),
                },
                "events": events,
                "stage_basis": feedback_stage_basis(self.knowledge, case),
                "note": (
                    "分数由系统给定，不得修改。五环节各提交一条评语和非空改进建议，"
                    "引用本环节教学依据；有事件时引用真实event_id，未操作时说明缺失，不编造事件。"
                    "不公布隐藏参考诊断及其别名。"
                ),
            }

        return self._guard(turn_token, turn_states.FEEDBACK, "get_sealed_review", body)

    def search_teaching_basis(self, turn_token: str, query: str, stage: str | None = None) -> dict[str, Any]:
        def body(turn: Turn, state: SessionState, case: CaseDefinition) -> dict[str, Any]:
            if not isinstance(query, str) or not query.strip() or len(query) > 200:
                return _fail("invalid_query", "query must be a non-empty string of at most 200 characters")
            entries = self.knowledge.search(query, case.case_id, stage, case_version=case.version)
            stage_basis = feedback_stage_basis(self.knowledge, case, query) if stage is None else {}
            return {
                "stage_basis": stage_basis,
                "ok": True,
                "status": self.knowledge.status,
                "results": [
                    {
                        "basis_id": e.basis_id,
                        "title": e.title,
                        "text": e.text,
                        "sources": list(e.sources),
                        "stages": list(e.stages),
                        "revision": e.revision, "content_hash": e.content_hash,
                    }
                    for e in entries
                ],
            }

        return self._guard(turn_token, turn_states.FEEDBACK, "search_teaching_basis", body)

    def submit_feedback(
        self, turn_token: str, items: list[dict[str, Any]], use_stage_basis: bool = False
    ) -> dict[str, Any]:
        def body(turn: Turn, state: SessionState, case: CaseDefinition) -> dict[str, Any]:
            submission = items
            if use_stage_basis:
                snapshot = state.score_snapshot
                if snapshot is None:
                    return _fail("no_score", "sealed score snapshot is not available")
                basis = feedback_stage_basis(self.knowledge, case)
                if set(basis) != set(FEEDBACK_STAGES):
                    return _fail("basis_unavailable", "each stage requires applicable teaching basis")
                problem = compact_item_error(items)
                if problem:
                    return _fail("invalid_feedback", problem)
                transitions = sealed_transitions(state, case)
                submission = [
                    {
                        **item,
                        "basis_ids": [basis[item["stage"]]["basis_id"]],
                        "evidence_event_ids": [
                            event_id for score in snapshot.items if score.stage == item["stage"]
                            for event_id in score.evidence_event_ids
                        ] + [event.event_id for event, _ in transitions.get(item["stage"], [])],
                    }
                    for item in items
                ]
            problem = validate_feedback_items(submission, state, case, self.knowledge)
            if isinstance(problem, str):
                return _fail("invalid_feedback", problem)
            if use_stage_basis:
                # Validate the complete model text first, even when the evidence will replace it.
                enriched = [dict(item, comment=_with_transition_evidence(item, transitions))
                            for item in problem]
                problem = validate_feedback_items(enriched, state, case, self.knowledge)
                if isinstance(problem, str):
                    return _fail("invalid_feedback", problem)
            if not self.turns.submit(turn.turn_id, {"items": problem, "basis_snapshot": self.knowledge.snapshot(problem, case.case_id, case.version)}):
                return _fail("turn_not_open", "feedback was already submitted or the turn closed")
            return {"ok": True, "accepted_items": len(problem)}

        return self._guard(turn_token, turn_states.FEEDBACK, "submit_feedback", body)


def feedback_stage_basis(knowledge: KnowledgeStore, case: CaseDefinition, query: str = "临床思维 反馈 改进建议") -> dict[str, dict[str, str]]:
    candidates = {}
    for stage in FEEDBACK_STAGES:
        matches = knowledge.search(
            f"{query} {stage}", case.case_id, stage, limit=5, case_version=case.version,
        )
        entry = next((item for item in matches if item.kind == "clinical"), None) or (matches[0] if matches else None)
        if entry:
            candidates[stage] = {
                "basis_id": entry.basis_id, "title": entry.title, "excerpt": entry.text[:90],
            }
    return candidates


def _with_transition_evidence(item, transitions):
    """Make the recorded decision visible even when compact model prose omits it."""
    notices = [f"事件 #{event.seq}（模拟 {event.sim_time} 分钟）：{label}。"
               for event, label in transitions.get(item["stage"], [])
               if label.startswith("错误环节") and label not in item["comment"]]
    prefix = "".join(notices)
    combined = prefix + item["comment"]
    # Never cut a sentence mid-negation. Keep the recorded evidence and separate improvement.
    return prefix if len(combined) > MAX_COMMENT else combined


def validate_feedback_items(
    items: Any, state: SessionState, case: CaseDefinition, knowledge: KnowledgeStore
) -> list[dict[str, Any]] | str:
    """Return normalized items or a model-safe error string. Scores are never accepted."""
    if not isinstance(items, list) or len(items) != len(FEEDBACK_STAGES):
        return "items must contain exactly one entry for each of the five stages"
    seen: set[str] = set()
    seal_seq = state.seal_seq if state.seal_seq is not None else len(state.events)
    valid_events = {event.event_id for event in state.events[:seal_seq]}
    forbidden = diagnosis_leak_terms(case) | {"".join((case.hidden_diagnosis or "").casefold().split())}
    forbidden.discard("")
    normalized: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            return "each item must be an object"
        extra = set(item) - {"stage", "comment", "improvement", "evidence_event_ids", "basis_ids"}
        if extra:
            return "unknown fields are not allowed"
        stage, comment = item.get("stage"), item.get("comment")
        improvement = item.get("improvement", "")
        if not isinstance(stage, str) or stage not in FEEDBACK_STAGES or stage in seen:
            return "each of the five stages must appear exactly once"
        seen.add(stage)
        if not isinstance(comment, str) or not comment.strip() or len(comment) > MAX_COMMENT:
            return f"comment must be 1 to {MAX_COMMENT} characters"
        if not isinstance(improvement, str) or not improvement.strip() or len(improvement) > MAX_IMPROVEMENT:
            return f"improvement must be 1 to {MAX_IMPROVEMENT} characters"
        evidence = item.get("evidence_event_ids", [])
        basis = item.get("basis_ids", [])
        if not isinstance(evidence, list) or not all(isinstance(v, str) for v in evidence):
            return "evidence_event_ids must be a list of strings"
        if not isinstance(basis, list) or not basis or not all(isinstance(v, str) for v in basis):
            return "basis_ids must be a non-empty list of strings"
        if any(v not in valid_events for v in evidence):
            return "evidence_event_ids must reference events before sealing"
        if any(knowledge.get(v, case.case_id, case.version) is None for v in basis):
            return "basis_ids must reference teaching-basis entries available for this case"
        if any(stage not in knowledge.get(v, case.case_id, case.version).stages for v in basis):
            return "basis_ids must apply to the feedback stage"
        lowered = "".join((comment + " " + improvement).casefold().split())
        if any(marker in lowered for marker in FORBIDDEN_MARKERS):
            return "text contains an internal marker that is not allowed"
        if any(term in lowered for term in forbidden):
            return "text contains a diagnosis term that is not allowed"
        normalized.append(
            {
                "stage": stage,
                "comment": comment.strip(),
                "improvement": improvement.strip(),
                "evidence_event_ids": list(dict.fromkeys(evidence)),
                "basis_ids": list(dict.fromkeys(basis)),
            }
        )
    return sorted(normalized, key=lambda item: FEEDBACK_STAGES.index(item["stage"]))


def validate_feedback_record(
    stored: dict, state: SessionState, case: CaseDefinition, knowledge: KnowledgeStore,
) -> tuple[list[dict], dict[str, BasisEntry] | None] | str:
    items = validate_feedback_items(stored["items"], state, case, knowledge)
    if isinstance(items, str):
        return items
    snapshot = stored.get("basis_snapshot")
    if snapshot is None:
        return items, None
    try:
        entries = knowledge.saved_entries(snapshot, items, case.case_id, case.version)
    except (ValueError, TypeError, KeyError):
        return "stored teaching-basis snapshot failed integrity or applicability validation"
    if snapshot["status"] != stored["basis_status"]:
        return "stored teaching-basis status does not match feedback"
    return items, entries


def _event_digest(event: Event, case: CaseDefinition) -> dict[str, Any]:
    digest: dict[str, Any] = {"event_id": event.event_id, "seq": event.seq, "action": event.action.value, "sim_time": event.sim_time}
    exam_names = {exam.exam_id: exam.standard_name for exam in case.exams}
    if event.action == ActionKind.ASK:
        digest["question"] = str(event.payload.get("question", ""))
        digest["answer"] = str(event.result.get("answer", ""))
        for key in ("review_reason", "history_status", "clinical_updates"):
            if event.result.get(key):
                digest[key] = event.result[key]
        if event.result.get("demeanor"):
            digest["demeanor"] = event.result["demeanor"]
    elif event.action == ActionKind.ORDER_EXAM:
        from ..exam_catalog import find
        entry = find(event.payload.get("exam_id", ""))
        digest["exam"] = exam_names.get(str(event.payload.get("exam_id")), entry.name if entry else "未命名检查")
        if event.result.get("clinical_updates"):
            digest["clinical_updates"] = event.result["clinical_updates"]
        if event.result.get("state") == "ready":
            digest["result"] = next((exam.result for exam in case.exams if exam.exam_id == event.payload.get("exam_id")), None)
            if event.result.get("practice_report"):
                digest["result"] = event.result["practice_report"]
                digest["exam_results"] = [{"name": digest["exam"], "result": digest["result"]}]
    elif event.action == ActionKind.WAIT:
        digest["minutes"] = event.payload.get("minutes")
        digest["clinical_updates"] = event.result.get("clinical_updates", [])
    elif event.action == ActionKind.SUBMIT_DIAGNOSIS:
        digest["diagnosis"] = str(event.payload.get("diagnosis", ""))
    elif event.action == ActionKind.SUBMIT_DIFFERENTIAL:
        digest["candidates"] = event.payload.get("candidates", [])
    elif event.action in {ActionKind.PLAN_TREATMENT, ActionKind.EXECUTE_TREATMENT}:
        digest["treatment_id"] = str(event.payload.get("treatment_id", ""))
        digest["executed"] = event.executed and event.action == ActionKind.EXECUTE_TREATMENT
        name = next((t.name for t in case.treatments if t.treatment_id == digest["treatment_id"]), None)
        if name:
            digest["treatment_name"] = name
        if event.payload.get("parameters", {}).get("rationale"):
            digest["rationale"] = str(event.payload.get("parameters", {}).get("rationale", ""))[:1200]
        digest["clinical_updates"] = event.result.get("clinical_updates", [])
    if event.action == ActionKind.WAIT or (event.action in {ActionKind.ASK, ActionKind.EXECUTE_TREATMENT}
                                           and event.result.get("ready_exam_ids")):
        from ..student_views import _ready_exam_results
        digest["exam_results"] = _ready_exam_results(event.result, case)
        digest["ready_exams"] = [row["name"] for row in digest["exam_results"]]
    return digest
