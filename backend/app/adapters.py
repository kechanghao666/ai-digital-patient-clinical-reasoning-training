from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from .disclosure import MISSING_DETAILS, CLARIFY_REPLY, CLARIFY_TOPIC_REPLY, DONE_REPLY, TREATMENT_DECISION_REPLY
from .models import CaseDefinition, Fact
from .patient_voice import PAIN_CLARIFICATION, REASSURANCE, SMALL_TALK, UNCLEAR
from .patient_answers import FactFragment, render_fragments, select_answer_fragments

FALLBACK_ANSWER = "我不太确定您的问题，能否换一种方式询问？"
# Fixed, fact-free replies the backend may use when no fact is disclosed (see disclosure.py).
NON_FACT_REPLIES = frozenset({
    PAIN_CLARIFICATION,
    "您还问的另一件事，我说不准。",
    "我只知道自己哪儿不舒服，您想问我什么感受？",
    *(line for _, line in MISSING_DETAILS),
    *UNCLEAR, *REASSURANCE, *(line for _, line in SMALL_TALK),
    "您问的是他们的情况吧？这个我说不准。", "您是说什么的量？",
    "医生您好。", "好的，谢谢医生。", "这个我也不清楚，得请医生帮我看看。", "这个我没太注意，说不好。", "检查结果我不清楚，您看看报告吧。",
    "具体是什么时候发现的我说不准。",
    CLARIFY_REPLY, CLARIFY_TOPIC_REPLY, DONE_REPLY, TREATMENT_DECISION_REPLY,
})
_SENTENCE_END = ("。", "！", "？", "!", "?", "…")


def join_fact_contents(contents: list[str]) -> str:
    """Join fact sentences without producing "。，"; plain clauses keep the "，" separator."""
    text = ""
    for content in contents:
        if text and not text.endswith(_SENTENCE_END):
            text += "，"
        text += content
    return text


@dataclass(frozen=True)
class PatientTurnRequest:
    """Built only by the trusted backend; the adapter never receives student-controlled identity."""

    owner_id: str
    session_id: str
    case_id: str
    case_version: int
    request_id: str
    state_version: int
    question: str
    candidates: tuple[Fact, ...]
    reasoning_effort: str | None = None


@dataclass
class PatientSelection:
    """Which backend-authorized facts the patient agent chose to answer with.

    The student-visible utterance is rendered by the backend from these facts; free model text
    is never shown. ``source`` and ``trace`` are audit data and are not part of the public projection.
    """

    fact_ids: list[str]
    source: str
    trace: dict[str, Any] = field(default_factory=dict)


class PatientAdapter(Protocol):
    def select_facts(self, turn: PatientTurnRequest) -> PatientSelection: ...


@dataclass
class SimulatorPatientAdapter:
    """Deterministic local adapter; it is not evidence of real Nexent integration."""

    def answer(self, question: str, facts: list[str], visible_state: dict) -> str:
        if facts:
            return join_fact_contents(facts)
        return FALLBACK_ANSWER

    def select_facts(self, turn: PatientTurnRequest) -> PatientSelection:
        return PatientSelection(
            fact_ids=[fact.fact_id for fact in turn.candidates],
            source="simulator",
            trace={"real_platform": False},
        )


def render_selected_answer(
    candidates: list[Fact],
    selected_ids: list[str],
    question: str | None = None,
    already_answered_atom_ids: set[str] | None = None,
) -> tuple[list[Fact] | list[FactFragment], str]:
    """Project selected case facts to question-relevant source atoms before rendering."""
    wanted = set(selected_ids)
    selected = [fact for fact in candidates if fact.fact_id in wanted]
    if not selected:
        return [], FALLBACK_ANSWER
    if question is not None:
        fragments = select_answer_fragments(question, selected, already_answered_atom_ids)
        return (fragments, render_fragments(fragments)) if fragments else ([], FALLBACK_ANSWER)
    return selected, join_fact_contents([fact.content for fact in selected])


def _normalize(text: str) -> str:
    return "".join(text.casefold().split())


def diagnosis_leak_terms(case: CaseDefinition) -> set[str]:
    """Diagnosis words that must never appear in patient-visible text, from the case's own config."""
    terms: set[str] = {_normalize(case.hidden_diagnosis or "")}
    for rubric in case.rubric:
        if rubric.diagnosis is not None:
            terms.update(_normalize(name) for name in rubric.diagnosis.names)
            terms.update(_normalize(term) for term in rubric.diagnosis.leak_terms)
    return {term for term in terms if term}


def authorized_answer_or_fallback(
    answer: str,
    authorized_facts: list[Fact] | list[FactFragment],
    case: CaseDefinition,
) -> tuple[str, list[str], bool]:
    """Gate adapter output before persistence and before returning it to a student."""
    fallback = FALLBACK_ANSWER
    candidate = answer.strip()
    if not candidate:
        return fallback, [], True
    normalized = _normalize(candidate)
    hidden = _normalize(case.hidden_diagnosis or "")
    if hidden and hidden in normalized:
        return fallback, [], True
    if any(term in normalized for term in diagnosis_leak_terms(case)):
        return fallback, [], True
    if any(marker in normalized for marker in ("sentinel", "内部错误", "traceback", "api_key")):
        return fallback, [], True
    if not authorized_facts:
        if normalized == _normalize(fallback) or candidate in NON_FACT_REPLIES:
            return candidate, [], False
        return fallback, [], True
    expected_text = (
        render_fragments(authorized_facts)
        if isinstance(authorized_facts[0], FactFragment)
        else join_fact_contents([fact.content for fact in authorized_facts])
    )
    expected = _normalize(expected_text)
    if normalized != expected:
        return fallback, [], True
    fact_ids = list(dict.fromkeys(
        fact.fact_id
        for fact in authorized_facts
        if _normalize(fact.content) in normalized
    ))
    return candidate, fact_ids, False
