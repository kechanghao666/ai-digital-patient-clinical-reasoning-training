"""Synthetic variants are never installed as published training content."""
from pathlib import Path

import pytest

from app.case_authoring import check_case, has_errors
from app.case_store import CaseStore
from app.models import CaseDefinition
from app.practice_pairing import find_practice_pair

ROOT = Path(__file__).parents[1]


@pytest.mark.parametrize("index", range(1, 6))
def test_pair_has_distinct_clue_and_same_training_goal(index):
    path = ROOT / "evaluation/practice_drafts" / f"CASE-10{index}.json"
    draft = CaseDefinition.model_validate_json(path.read_text(encoding="utf8"))
    source = CaseStore(ROOT / "cases").get(draft.source_case_id, draft.source_version)
    assert draft.review_status == "draft" and not draft.reviewer
    assert not has_errors(check_case(draft, require_classification=True))
    if index == 3:
        code = "complaint_duration_mismatch"
        assert any(i.code == code and i.level == "warning" for i in check_case(source))
        assert not any(i.code == code for i in check_case(draft))
        draft.chief_complaint = "突发言语含糊90分钟"
        assert not any(i.code == code for i in check_case(draft))
    assert draft.public_id != source.public_id
    assert draft.learning_goals == source.learning_goals and draft.rubric == source.rubric
    assert any(a.content != b.content for a, b in zip(draft.facts, source.facts, strict=True))
    assert any(find_practice_pair(source, r.item_id, [draft]) for r in source.rubric)
