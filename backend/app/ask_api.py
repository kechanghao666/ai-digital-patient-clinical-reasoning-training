from __future__ import annotations

import logging
import time
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException

from .case_store import CaseStore
from .interview_intents import review_reason
from .clinical_practice import current, demeanor
from .patient_voice import conversational_turn, conversational_reply, spoken_fragments, split_nonclinical
from .adapters import PatientSelection, PatientTurnRequest, render_selected_answer
from .assessment_conditions import model_descriptor_from_settings
from .disclosure import non_fact_reply, resolve_question
from .integration.nexent_client import NexentError
from .integration.runtime import IntegrationRuntime
from .models import ActionKind, AskRequest, SessionState
from .patient_answers import FactFragment, atom_keys, fact_fragments, render_fragments
from .state_machine import StateMachine
from .storage import ConcurrentUpdateError, SessionRepository


def _nexent_http_error(exc: NexentError) -> HTTPException:
    if exc.kind == "state_changed":
        return HTTPException(status_code=409, detail="训练状态已更新，请刷新后重试")
    if exc.kind == "auth":
        return HTTPException(status_code=502, detail="问诊平台未授权本次调用，请联系管理员核对角色与模型配置。本次提问未记录。")
    if exc.kind == "timeout":
        return HTTPException(status_code=504, detail="患者智能体响应超时，本次提问未记录，可用原请求重试")
    if exc.kind == "conflict":
        return HTTPException(status_code=429, detail="患者智能体繁忙，本次提问未记录，请稍后重试")
    return HTTPException(status_code=502, detail="患者智能体暂不可用，本次提问未记录")


def build_router(get_state: Callable[[str, str], SessionState],
                 get_case_store: Callable[[], CaseStore],
                 get_repository: Callable[[], SessionRepository],
                 get_machine: Callable[[], StateMachine],
                 get_runtime: Callable[[], IntegrationRuntime],
                 current_owner: Callable[..., str], hint_policy, safe_event, validate_answer) -> APIRouter:
    router = APIRouter()

    @router.post("/api/sessions/{session_id}/ask")
    def ask(session_id: str, request: AskRequest, owner_id: str = Depends(current_owner)) -> dict:
        started = time.monotonic()
        # Monotonic stage stamps for this request, all in the API process on one clock. These mark when
        # this handler reached a point, not when an upstream event happened: "adapter_returned" is when
        # the patient adapter returned (after the model run and turn finalize), NOT when the model's
        # selection committed. MCP samples around commit use its own wall clock; turn_calls.at is a later audit sample.
        stage_ms: dict[str, int] = {"request_entry": 0}

        def mark(stage: str) -> None:
            stage_ms[stage] = int((time.monotonic() - started) * 1000)

        state = get_state(session_id, owner_id)
        runtime = get_runtime()
        case = get_case_store().for_session(state)
        # Only these scalar values are needed after appending. Copying the entire
        # history (including platform traces) made every question pay for all prior turns.
        before = {
            "workflow": state.workflow.value,
            "clinical_state": state.clinical_state.value,
            "sim_time_minutes": state.sim_time_minutes,
            "state_version": state.state_version,
        }
        try:
            result = get_machine()._check_request(state, request.request_id, {"action": "ask", "question": request.question})
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if result is not None:
            event = next(event for event in state.events if event.request_id == request.request_id)
            if event.result.get("requested_effort") != request.reasoning_effort:
                raise HTTPException(status_code=409, detail="同一问诊请求不能更换推理档")
            return {"answer": event.result.get("answer", ""), "event": safe_event(event, case),
                    "timing": {"replayed": True, "answer_validated_ms": None,
                               "api_ready_ms": int((time.monotonic() - started) * 1000)}}
        if state.sealed:
            raise HTTPException(status_code=409, detail="session is sealed")
        clinical, aside = split_nonclinical(request.question)
        question, visible, turn_kind = conversational_turn(case, state, resolve_question(state, clinical))
        if not clinical and aside:
            visible, turn_kind = [], "unconfigured"
        # A topic match is not evidence that the requested detail exists. Do
        # not send the platform an empty projection or credit a neighbouring atom.
        if visible and not render_selected_answer(visible, [f.fact_id for f in visible], question)[0]:
            visible, turn_kind = [], "unconfigured"
        mark("classified")
        if request.reasoning_effort is not None and (
            request.reasoning_effort not in runtime.settings.efforts() or hint_policy(state) == "denied"
        ):
            raise HTTPException(status_code=422, detail="当前训练不支持此推理档")
        if visible:
            if hint_policy(state) == "denied":
                frozen = (runtime.assessment_conditions.get(state.session_id) or {}).get("model") or {}
                if "default_model_id" in frozen and frozen != model_descriptor_from_settings(runtime.settings):
                    raise HTTPException(status_code=409, detail="考核模型配置已变化，请联系教师恢复开训配置")
            turn_request = PatientTurnRequest(
                reasoning_effort=request.reasoning_effort or runtime.settings.default_effort(),
                owner_id=state.owner_id,
                session_id=state.session_id,
                case_id=state.case_id,
                case_version=state.case_version,
                request_id=request.request_id,
                state_version=state.state_version,
                question=question,
                candidates=tuple(visible),
            )
            try:
                selection = runtime.patient_adapter().select_facts(turn_request)
            except NexentError as exc:
                logging.getLogger(__name__).warning(
                    "patient_selection_failed kind=%s upstream_http=%s transport=%s "
                    "events=%d first_ms=%s elapsed_ms=%s persisted=false",
                    exc.kind, exc.http_status, exc.transport_error_type,
                    sum(exc.event_types.values()), exc.first_event_ms, exc.elapsed_ms,
                )
                raise _nexent_http_error(exc) from exc
            except RuntimeError as exc:
                raise HTTPException(status_code=502, detail="患者适配器暂不可用") from exc
        else:
            selection = PatientSelection(fact_ids=[], source="local_no_candidates")
        mark("adapter_returned")
        for key in ("workspace_retry_ms", "selection_retry_ms"):
            if selection.trace.get(key) is not None:
                stage_ms[key] = selection.trace[key]
        prior_answer_atoms = {
            atom_id
            for previous_event in state.events
            if previous_event.action == ActionKind.ASK
            for atom_id in previous_event.result.get("answer_atom_ids", [])
        }
        selected, rendered = render_selected_answer(
            visible, selection.fact_ids, question, prior_answer_atoms
        )
        if selected and current(case):
            selected = spoken_fragments(case, selected, request.question, prior_answer_atoms)
            rendered = render_fragments(selected)
        if not visible:
            # Fixed, fact-free reply (greeting, diagnosis request, or an unrecorded detail).
            reply = conversational_reply(question, turn_kind, state)
            rendered = (aside if not clinical else reply) or non_fact_reply(question, turn_kind) or rendered
        answer, selected_fact_ids, was_fallback = validate_answer(rendered, selected, case)
        partial = bool(state.practice_revision and (
            turn_kind == "partial" or {f.fact_id for f in visible} - set(selected_fact_ids)
        ))
        if partial and selected and not was_fallback and turn_kind == "partial":
            extra, _, rejected = validate_answer("您还问的另一件事，我说不准。", [], case)
            if not rejected:
                answer += extra
        if aside and clinical and not was_fallback and selected:
            # Only a separately validated, fixed non-fact line can follow the
            # validated answer. It carries no atom and cannot change credit.
            extra, _, rejected = validate_answer(aside, [], case)
            if not rejected:
                answer += extra
        answer_validated_ms = int((time.monotonic() - started) * 1000)
        mark("validated")
        selection.trace["answer_validated_ms"] = answer_validated_ms
        was_fallback = was_fallback or (bool(visible) and not selected)
        answer_atom_ids = [
            fragment.atom_id for fragment in selected if isinstance(fragment, FactFragment)
        ] if not was_fallback else []
        learned_atoms = prior_answer_atoms | set(answer_atom_ids)
        atoms_by_fact = {
            fact.fact_id: {fragment.atom_id for fragment in fact_fragments(fact)}
            for fact in visible if fact.fact_id in selected_fact_ids
        }
        final_fact_ids = [
            fact_id for fact_id in selected_fact_ids
            if atoms_by_fact.get(fact_id) and all(
                atom_keys(key) & learned_atoms
                for key in atoms_by_fact[fact_id]
            )
        ]
        repeated = bool(answer_atom_ids) and set(answer_atom_ids) <= prior_answer_atoms
        state.disclosed_fact_ids.extend(
            fact_id for fact_id in final_fact_ids if fact_id not in state.disclosed_fact_ids
        )
        reason = review_reason(request.question, turn_kind, was_fallback, partial)
        machine = get_machine()
        rule, clock = machine.interview_tick(state, len({f.fact_id for f in visible}))
        event = machine._append(
            state,
            request.request_id,
            ActionKind.ASK,
            {"question": request.question, "matched_fact_ids": final_fact_ids, "fallback": was_fallback},
            {
                **clock,
                "answer": answer,
                **demeanor(case, state, request.question, repeated),
                "fact_ids": final_fact_ids,
                "answer_atom_ids": answer_atom_ids,
                **({"open_prompt": question.strip("？?。 ") in {"然后呢", "后来呢", "再说说", "还有呢", "还有什么症状", "接着呢"},
                    "review_question": bool(reason)}
                   if state.practice_revision else {}),
                **({"review_question": True, "review_reason": reason} if reason else {}),
                "history_status": ("已问，未取得新事实" if not answer_atom_ids else "已部分取得" if partial
                                   else "重复取得" if repeated else "已完整取得" if set(final_fact_ids) == set(selected_fact_ids)
                                   else "已部分取得"),
                "fallback": was_fallback,
                "turn_kind": turn_kind if answer_atom_ids or not visible else "fallback",
                "adapter": {"source": selection.source, "trace": selection.trace},
                "requested_effort": request.reasoning_effort,
                "server_stage_ms": stage_ms,
            },
            rule_id=rule,
            intent=request.question,
            fact_ids=final_fact_ids,
            before=before,
        )
        try:
            get_repository().save(state, expected_version=before["state_version"])
        except ConcurrentUpdateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        mark("saved")
        logging.getLogger(__name__).info(
            "patient_timing platform_ms=%s first_event_ms=%s trusted_completion_ms=%s persist_ms=%s",
            selection.trace.get("total_ms"), selection.trace.get("platform_first_event_ms"),
            selection.trace.get("trusted_completion_ms"), stage_ms["saved"] - stage_ms["validated"],
        )
        return {
            "answer": answer,
            "event": safe_event(event, case),
            "disclosed_fact_count": len(final_fact_ids),
            "timing": {"replayed": False, "answer_validated_ms": answer_validated_ms,
                       "api_ready_ms": int((time.monotonic() - started) * 1000),
                       "stages": stage_ms},
        }

    return router
