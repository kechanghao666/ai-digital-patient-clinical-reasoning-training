"""A question naming one drug routes to the fact about that drug, not a generic "用药" bystander.

O9 formal run (docs/evidence/2026-12-10-o9-o10-formal/o9-formal.json, CASE-005 / DKA-001 v2)
asked "最近有什么诱因，胰岛素有没有按时使用" three times. The medication intent's generic routing words
"用药 吃过药" also authorised f_hx ("确诊糖尿病3年，一直打胰岛素。") next to f_insulin ("三天前感冒发烧，
胰岛素自己停了两天。"). The two candidates contradict each other on insulin use; the patient model
selected both twice and an empty list once, so f_insulin scored hit/miss/hit. The backend now keeps
only facts reached without the generic words whenever such facts exist.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from app.case_store import CaseStore
from app.disclosure import _names_drug_only, _clean, classify_turn
from app.models import SessionState

ROOT = Path(__file__).parents[1]
CASES = CaseStore(ROOT / "cases")


def _ids(case_id: str, version: int, question: str) -> list[str]:
    case = CASES.get(case_id, version)
    state = SessionState(owner_id="t", case_id=case_id, case_version=version)
    facts, _ = classify_turn(state, question, case.facts)
    return [fact.fact_id for fact in facts]


@pytest.mark.parametrize("question", [
    "最近有什么诱因，胰岛素有没有按时使用",
    "胰岛素有没有按时使用？",
    "胰岛素最近有没有停过？",
])
def test_dka_insulin_adherence_routes_only_to_insulin_fact(question):
    assert _ids("DKA-001", 2, question) == ["f_insulin"]


def test_dka_generic_medication_question_still_routes_to_history():
    assert _ids("DKA-001", 2, "确诊糖尿病几年了，一直怎么用药") == ["f_hx"]
    assert "f_hx" in _ids("DKA-001", 2, "平时用什么药？")


def test_named_drug_without_specific_fact_keeps_generic_routing():
    # No DKA fact names 阿司匹林, so the generic medication routing is kept unchanged.
    assert _ids("DKA-001", 2, "吃过阿司匹林吗？") == ["f_hx"]


@pytest.mark.parametrize("query, expected", [
    ("胰岛素有没有按时使用", True),
    ("最近有什么诱因胰岛素有没有按时使用", True),
    ("平时吃什么药", False),
    ("胰岛素平时用药规律吗", False),
    ("平时用什么药", False),
])
def test_named_drug_only_detection(query, expected):
    assert _names_drug_only(_clean(query)) is expected
