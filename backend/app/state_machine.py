from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from . import exam_catalog
from .case_store import CaseStore
from .clinical_practice import followup
from .models import (
    ActionKind,
    ClinicalState,
    Event,
    ExamState,
    OrderInstance,
    SessionState,
    Workflow,
)
from .storage import SessionRepository


@dataclass
class ActionResult:
    state: SessionState
    event: Event
    response: dict[str, Any]


class StateMachine:
    def __init__(self, cases: CaseStore, repository: SessionRepository):
        self.cases = cases
        self.repository = repository

    def _case(self, state: SessionState):
        return self.cases.for_session(state)

    def _facts(self, state: SessionState, fact_ids: list[str]):
        case = self._case(state)
        return [fact for fact in case.facts if fact.fact_id in fact_ids]

    def _append(
        self,
        state: SessionState,
        request_id: str,
        action: ActionKind,
        payload: dict,
        response: dict,
        *,
        intent: str | None = None,
        executed: bool = True,
        fact_ids: list[str] | None = None,
        rule_id: str | None = None,
        before: dict | None = None,
    ) -> Event:
        if state.practice_revision >= 2 and response.get("ready_exam_ids") and "practice_report" not in response:
            # Snapshot only results just released; multiple orders can mature together.
            response["released_reports"] = {
                o.exam_id: o.result for o in state.orders
                if o.exam_id in response["ready_exam_ids"] and o.state == ExamState.READY and o.result
            }
        event = Event(
            request_id=request_id,
            seq=len(state.events) + 1,
            actor="student",
            action=action,
            intent=intent,
            payload=payload,
            executed=executed,
            result=response,
            sim_time=state.sim_time_minutes,
            state_before=before or {},
            state_after={
                "workflow": state.workflow.value,
                "clinical_state": state.clinical_state.value,
                "sim_time_minutes": state.sim_time_minutes,
                "state_version": state.state_version,
            },
            rule_id=rule_id,
            fact_ids_revealed=fact_ids or [],
        )
        state.events.append(event)
        state.state_version += 1
        return event

    def _check_request(self, state: SessionState, request_id: str, payload: object) -> dict | None:
        request_hash = self.repository.hash_payload(payload)
        if request_id in state.pending_request_hashes:
            if state.pending_request_hashes[request_id] != request_hash:
                raise ValueError("request_id was already used with different content")
            for event in state.events:
                if event.request_id == request_id:
                    return event.result
        state.pending_request_hashes[request_id] = request_hash
        return None

    def _advance(self, state: SessionState, minutes: int) -> list[str]:
        if minutes < 0:
            raise ValueError("minutes must not be negative")
        state.sim_time_minutes += minutes
        newly_ready: list[str] = []
        for order in state.orders:
            if order.state == ExamState.PENDING and state.sim_time_minutes >= order.return_sim_time:
                exam = next((e for e in self._case(state).exams if e.exam_id == order.exam_id), None)
                order.state = ExamState.READY
                order.result = order.sampled_result or (exam.result if exam is not None else exam_catalog.GENERIC_RESULT)
                order.sampled_result = None
                newly_ready.append(order.exam_id)
        return newly_ready

    def interview_tick(self, state, topics=1):
        # Only committed questions consume time. Use the authorised topics,
        # never model latency or the number of fragments the model returned.
        if not state.timed_interview:
            return None, {}
        weighted = state.practice_revision >= 3
        units = 2 if weighted and topics > 1 else 1
        elapsed = sum(e.result.get("interview_units", 1) for e in state.events if e.action == ActionKind.ASK)
        tick = {"interview_units": units} if weighted else {}
        if elapsed % 3 + units < 3:
            return None, tick
        ready = self._advance(state, 1)
        rule, revealed = self._apply_rules(state)
        result = {**tick, "advanced_minutes": 1, "ready_exam_ids": ready,
                  "clinical_updates": self._record_clinical_updates(state, rule, revealed)}
        transition = followup(self._case(state), state, ActionKind.WAIT, {}, rule, ready)
        if transition:
            stage, note = transition
            result["followup_stage"] = stage
            if note:
                result["clinical_updates"].append(note)
                if note not in state.clinical_updates:
                    state.clinical_updates.append(note)
        return rule, result

    def _apply_rules(self, state: SessionState, trigger: str | None = None) -> tuple[str | None, list[str]]:
        """A clock tick (None) or one confirmed action may produce one transition, in case order."""
        for rule in state.evolution_rules(self._case(state)):
            if rule.from_state != state.clinical_state:
                continue
            if trigger is not None:
                if rule.delay_anchor_exam is not None or rule.anchor_event != trigger:
                    continue
            elif rule.anchor_event.startswith("missing_exam:"):
                exam_id = rule.anchor_event.partition(":")[2]
                if state.sim_time_minutes < rule.delay_minutes or any(o.exam_id == exam_id for o in state.orders):
                    continue
                if rule.diversion_exam is not None:
                    if not any(o.ordered_sim_time < rule.delay_minutes
                               and (entry := exam_catalog.find(o.exam_id)) is not None
                               and entry.name == rule.diversion_exam for o in state.orders):
                        continue
            elif rule.delay_anchor_exam is not None:
                if not any(o.exam_id == rule.delay_anchor_exam and o.state == ExamState.READY
                           and state.sim_time_minutes >= o.return_sim_time + rule.delay_minutes for o in state.orders):
                    continue
                if any(e.action == ActionKind.EXECUTE_TREATMENT and e.executed
                       and e.payload.get("treatment_id") in rule.delay_exclusion_treatments for e in state.events):
                    continue
            else:
                continue
            if not rule.repeatable and any(event.rule_id == rule.rule_id for event in state.events):
                continue
            if any(self._event_matches_exclusion(state, event, exclusion)
                   for event in state.events for exclusion in rule.exclusions):
                continue
            state.clinical_state = rule.effect.to_state
            for fact_id in rule.effect.new_fact_ids:
                if fact_id not in state.disclosed_fact_ids:
                    state.disclosed_fact_ids.append(fact_id)
            return rule.rule_id, list(rule.effect.new_fact_ids)
        return None, []

    def _record_clinical_updates(self, state: SessionState, rule_id: str | None, fact_ids: list[str]) -> list[str]:
        if rule_id is None:
            return []
        updates = [fact.content for fact in self._facts(state, fact_ids)]
        if not updates:
            updates = [next(rule.effect.message for rule in state.evolution_rules(self._case(state)) if rule.rule_id == rule_id)]
        state.clinical_updates.extend(text for text in updates if text not in state.clinical_updates)
        return updates

    def _trigger_for(self, state: SessionState, treatment_id: str) -> str:
        treatment = next((t for t in self._case(state).treatments if t.treatment_id == treatment_id), None)
        return treatment.trigger if treatment else "treatment_executed"

    def _event_matches_exclusion(self, state: SessionState, event: Event, exclusion: str) -> bool:
        if exclusion in {event.action.value, event.rule_id}:
            return True
        if event.action == ActionKind.EXECUTE_TREATMENT and event.executed:
            return exclusion in {event.payload.get("treatment_id"),
                                 self._trigger_for(state, str(event.payload.get("treatment_id", "")))}
        return False

    def _validate_action_payload(self, action: ActionKind, payload: dict) -> dict:
        if action == ActionKind.ORDER_EXAM:
            if set(payload) != {"exam_id"} and not (set(payload) == {"exam_id", "instant"} and payload["instant"] is True):
                raise ValueError("order_exam payload must contain only exam_id")
            exam_id = payload.get("exam_id")
            if not isinstance(exam_id, str) or not exam_id:
                raise ValueError("exam_id is required")
            return dict(payload)
        if action == ActionKind.WAIT:
            if set(payload) != {"minutes"}:
                raise ValueError("wait payload must contain only minutes")
            minutes = payload.get("minutes")
            if type(minutes) is not int:
                raise ValueError("wait minutes must be an integer")
            if minutes < 0 or minutes > 240:
                raise ValueError("wait minutes must be between 0 and 240")
            return {"minutes": minutes}
        if action in {ActionKind.PLAN_TREATMENT, ActionKind.EXECUTE_TREATMENT}:
            allowed = {"treatment_id", "parameters", "confirm_execution"}
            if set(payload) - allowed:
                raise ValueError("treatment payload contains unknown fields")
            treatment_id = payload.get("treatment_id")
            if not isinstance(treatment_id, str) or not treatment_id:
                raise ValueError("treatment_id is required")
            confirm = payload.get("confirm_execution", False)
            parameters = payload.get("parameters", {})
            if not isinstance(parameters, dict):
                raise ValueError("treatment parameters must be an object")
            if "rationale" in parameters and (not isinstance(parameters["rationale"], str)
                                               or len(parameters["rationale"]) > 1200):
                raise ValueError("处置依据限1200字")
            if treatment_id == "propose":
                rationale = parameters.get("rationale")
                if not isinstance(rationale, str) or not 1 <= len(rationale.strip()) <= 1200:
                    raise ValueError("请写明自拟处置、依据及复评计划（限1200字）")
            if action == ActionKind.EXECUTE_TREATMENT and not isinstance(confirm, bool):
                raise ValueError("confirm_execution must be boolean")
            if action == ActionKind.EXECUTE_TREATMENT and not confirm:
                raise ValueError("treatment execution requires explicit confirmation")
            return {"treatment_id": treatment_id, "confirm_execution": bool(confirm), "parameters": parameters}
        if action == ActionKind.SUBMIT_DIAGNOSIS:
            if set(payload) != {"diagnosis"}:
                raise ValueError("diagnosis payload must contain only diagnosis")
            diagnosis = payload.get("diagnosis")
            if not isinstance(diagnosis, str) or not diagnosis.strip():
                raise ValueError("diagnosis is required")
            return {"diagnosis": diagnosis.strip()}
        if action == ActionKind.SUBMIT_DIFFERENTIAL:
            if set(payload) != {"candidates"}:
                raise ValueError("differential payload must contain only candidates")
            candidates = payload.get("candidates")
            if not isinstance(candidates, list):
                raise ValueError("candidates must be a list")
            for candidate in candidates:
                if not isinstance(candidate, dict) or not isinstance(candidate.get("candidate_id"), str):
                    raise ValueError("each differential candidate must have a candidate_id")
                if set(candidate) - {"candidate_id", "supporting_evidence", "opposing_evidence", "evidence_event_ids"}:
                    raise ValueError("differential candidate contains unknown fields")
                for key in ("supporting_evidence", "opposing_evidence", "evidence_event_ids"):
                    if not isinstance(candidate.get(key, []), list) or not all(
                        isinstance(value, str) for value in candidate.get(key, [])
                    ):
                        raise ValueError(f"{key} must be a list of strings")
            return {"candidates": candidates}
        if action == ActionKind.SEAL:
            if payload:
                raise ValueError("seal payload must be empty")
            return {"sealed": True}
        if action == ActionKind.UPDATE_NOTES:
            if set(payload) != {"notes"}:
                raise ValueError("notes payload must contain only notes")
            notes = payload.get("notes")
            if not isinstance(notes, str) or len(notes) > 10000:
                raise ValueError("notes must be a string up to 10000 characters")
            return {"notes": notes}
        return payload

    def _require_known_treatment(self, state: SessionState, treatment_id: object) -> None:
        if treatment_id not in {t.treatment_id for t in self._case(state).treatments}:
            raise ValueError("unsupported treatment action")

    def apply(self, state: SessionState, request_id: str, action: ActionKind, payload: dict) -> ActionResult:
        payload = self._validate_action_payload(action, payload)
        replay = self._check_request(state, request_id, {"action": action.value, "payload": payload})
        if replay is not None:
            event = next(e for e in state.events if e.request_id == request_id)
            return ActionResult(state=state, event=event, response=replay)
        if state.sealed:
            raise ValueError("session is sealed")
        before = {
            "workflow": state.workflow.value,
            "clinical_state": state.clinical_state.value,
            "sim_time_minutes": state.sim_time_minutes,
            "state_version": state.state_version,
        }
        response: dict[str, Any] = {}
        rule_id = None
        revealed_fact_ids: list[str] = []
        if action == ActionKind.ORDER_EXAM:
            exam_id = payload.get("exam_id")
            case_def = self._case(state)
            entry = exam_catalog.find(exam_id)
            exam = next((e for e in case_def.exams if e.exam_id == exam_id), None)
            if exam is None and entry is not None:
                exam = exam_catalog.case_exam_for(case_def, entry)
                if exam is not None:
                    exam_id = exam.exam_id
            if exam is not None and not exam.configured:
                exam = None
            if exam is None and entry is None:
                raise ValueError("exam is not configured")
            lead_minutes = exam.return_after_minutes if exam is not None else entry.minutes
            exam_result = exam.result if exam is not None else exam_catalog.GENERIC_RESULT
            instant = payload.get("instant", False)
            from .clinical_practice import current
            elapsed = 0
            if instant:
                if current(case_def):
                    # Compressed teaching clock: even immediate UI reports consume time.
                    elapsed = min(12, max(1, (lead_minutes + 9) // 10))
                lead_minutes = 0
            if instant or state.practice_revision >= 2:
                from .specialty_curriculum import has_course
                if exam is not None and has_course(case_def):
                    from .immersive import longitudinal_report
                    exam_result = longitudinal_report(
                        case_def.case_id, exam.standard_name,
                        state.clinical_state in {ClinicalState.DETERIORATING, ClinicalState.DETERIORATED},
                        exam_catalog.rescue_started(state)) or exam.result
                elif exam is None:
                    exam_result = exam_catalog.practice_report(
                        case_def, entry, rescued=exam_catalog.rescue_started(state), declining=state.clinical_state in {
                            ClinicalState.DETERIORATING, ClinicalState.DETERIORATED,
                        })
            # Record the canonical case exam id so rubric, rules and replay key off one identity.
            # Idempotency was already checked against the student's original request above.
            payload = {"exam_id": exam_id}
            previous = next((o for o in reversed(state.orders) if o.exam_id == exam_id
                             and o.state in {ExamState.PENDING, ExamState.READY}), None)
            if previous and not (instant and exam_catalog.can_repeat(case_def, state, previous)):
                raise ValueError("exam already ordered; use a new order only for an explicit recheck")
            order = OrderInstance(
                exam_id=exam_id,
                sampled_result=exam_result if state.practice_revision >= 2 and lead_minutes else None,
                ordered_sim_time=state.sim_time_minutes,
                sample_sim_time=state.sim_time_minutes,
                return_sim_time=state.sim_time_minutes + lead_minutes + elapsed,
            )
            if elapsed:
                if any(o.state == ExamState.PENDING and o.return_sim_time <= state.sim_time_minutes + elapsed
                       for o in state.orders):
                    raise ValueError("请先推进时间取得已有待回报项目，再使用即时模式")
                self._advance(state, elapsed)
            state.orders.append(order)
            if elapsed:
                # The specimen is taken before the clock tick, even at a deadline.
                rule_id, revealed_fact_ids = self._apply_rules(state)
            state.workflow = Workflow.EXAMS
            response = {"order_id": order.order_id, "exam_id": exam_id, "state": order.state.value}
            if lead_minutes == 0:
                order.state = ExamState.READY
                order.result = exam_result
                response["state"] = order.state.value
                response["ready_exam_ids"] = [exam_id]
                if instant or state.practice_revision >= 2:
                    response["practice_report"] = exam_result
            if not rule_id:
                rule_id, revealed_fact_ids = self._apply_rules(state, f"order_exam:{exam_id}")
            if rule_id:
                response.update(clinical_state=state.clinical_state.value,
                                clinical_updates=self._record_clinical_updates(state, rule_id, revealed_fact_ids))
        elif action == ActionKind.WAIT:
            minutes = int(payload.get("minutes", 0))
            if minutes < 0 or minutes > 240:
                raise ValueError("wait minutes must be between 0 and 240")
            ready = self._advance(state, minutes)
            rule_id, revealed_fact_ids = self._apply_rules(state)
            update_texts = self._record_clinical_updates(state, rule_id, revealed_fact_ids)
            response = {
                "advanced_minutes": minutes,
                "ready_exam_ids": ready,
                "clinical_state": state.clinical_state.value,
                "clinical_updates": update_texts,
            }
        elif action == ActionKind.PLAN_TREATMENT:
            self._require_known_treatment(state, payload.get("treatment_id"))
            state.workflow = Workflow.TREATMENT
            state.treatment_submission = payload
            response = {"planned": True, "executed": False, "treatment_id": payload.get("treatment_id")}
        elif action == ActionKind.EXECUTE_TREATMENT:
            treatment_id = payload.get("treatment_id")
            if not payload.get("confirm_execution"):
                raise ValueError("treatment execution requires explicit confirmation")
            self._require_known_treatment(state, treatment_id)
            case = self._case(state)
            if case.case_id.startswith("SP-") and case.version in (3, 4, 5, 6) and not case.source_case_id:
                if treatment_id == "reassess":
                    from .specialty_curriculum import has_course
                    if has_course(case):
                        from .immersive import reassessment_samples
                        samples = reassessment_samples(case.case_id)
                    else:
                        samples = exam_catalog.AFTER_RESCUE.get(case.case_id, {})
                    if (state.clinical_state != ClinicalState.DETERIORATING
                            or not exam_catalog.rescue_started(state)
                            or not any(o.result in samples.values() and (case.version == 3 or any(
                                e.seq > exam_catalog.latest_rescue(state) and e.result.get("order_id") == o.order_id
                                for e in state.events)) for o in state.orders)):
                        raise ValueError("请先执行补救，再复查：" + "、".join(samples))
            state.workflow = Workflow.TREATMENT
            state.treatment_submission = payload
            rule_id, revealed_fact_ids = self._apply_rules(state, self._trigger_for(state, treatment_id))
            response = {"executed": True, "treatment_id": treatment_id, "clinical_state": state.clinical_state.value,
                        "clinical_updates": self._record_clinical_updates(state, rule_id, revealed_fact_ids)}
            if state.timed_interview:
                response.update(advanced_minutes=1, ready_exam_ids=self._advance(state, 1))
                if not rule_id and treatment_id not in {"assess", "consult", "handoff", "reassess"}:
                    rule_id, revealed_fact_ids = self._apply_rules(state)
                    response["clinical_updates"] = self._record_clinical_updates(state, rule_id, revealed_fact_ids)
                    response["clinical_state"] = state.clinical_state.value
        elif action == ActionKind.SUBMIT_DIAGNOSIS:
            state.workflow = Workflow.DIAGNOSIS
            state.diagnosis_submission = payload
            response = {"submitted": True}
        elif action == ActionKind.SUBMIT_DIFFERENTIAL:
            candidate_ids = [candidate["candidate_id"] for candidate in payload["candidates"]]
            allowed = {option.candidate_id for option in self._case(state).differential_options}
            if len(candidate_ids) != len(set(candidate_ids)) or set(candidate_ids) - allowed:
                raise ValueError("differential candidates must be unique and configured for this case")
            state.workflow = Workflow.DIFFERENTIAL
            state.differential_submission = payload
            response = {"submitted": True}
        elif action == ActionKind.UPDATE_NOTES:
            state.case_notes = payload["notes"]
            response = {"submitted": True}
        elif action == ActionKind.SEAL:
            state.seal_seq = len(state.events)
            state.seal_sim_time = state.sim_time_minutes
            state.sealed = True
            state.workflow = Workflow.SUBMITTED
            response = {"sealed": True, "seal_seq": state.seal_seq}
        else:
            raise ValueError(f"unsupported action: {action.value}")
        if action in {ActionKind.WAIT, ActionKind.ORDER_EXAM, ActionKind.EXECUTE_TREATMENT}:
            transition = followup(self._case(state), state, action, payload, rule_id, response.get("ready_exam_ids", ()))
            if transition:
                response["followup_stage"], note = transition
            if transition and note:
                response.setdefault("clinical_updates", []).append(note)
                if note not in state.clinical_updates:
                    state.clinical_updates.append(note)
        if action == ActionKind.SEAL:
            from .scoring import score_session

            state.score_snapshot = score_session(state, self._case(state))
        event = self._append(
            state,
            request_id,
            action,
            payload,
            response,
            rule_id=rule_id,
            before=before,
            fact_ids=revealed_fact_ids,
        )
        self.repository.save(state, expected_version=before["state_version"])
        return ActionResult(state=state, event=event, response=response)
