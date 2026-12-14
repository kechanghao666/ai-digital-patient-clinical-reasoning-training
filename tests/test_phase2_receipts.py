import pytest

from scripts.phase2_holdout import check_sheet, model_receipt, ranking
from scripts.phase2_multifield import cases


def test_empty_cells_reject_invented_text_even_without_numbers():
    text = "血糖 | 7.7 | mmol/L\n血钾 | | mmol/L\n氧合\n饱和度 | 96 | %\n心率 | | 次/分"
    assert all(check_sheet(text, 2).values())
    assert not check_sheet(text.replace("血钾", "血钾 正常"), 2)["empty"]
    assert not check_sheet(text.replace("心率", "心率 七十"), 2)["pulse"]
    assert not check_sheet(text + "血钾 4", 2)["empty"]


def test_unconfirmed_model_or_duplicate_rank_is_not_evidence():
    assert model_receipt({}, "x")["error"] == "missing_model"
    assert model_receipt({"model": "y"}, "x")["error"] == "model_mismatch"
    assert model_receipt({"model": "x"}, "x") == {"model_echo": True}
    with pytest.raises(ValueError):
        ranking([0, 0, 1, 2, 3], 0)


def test_reserved_multifield_set_contains_four_patient_and_four_feedback_cases():
    rows = list(cases(False, reserved=True))
    assert len(rows) == 8
    assert [row[0] for row in rows] == ["patient"] * 4 + ["feedback"] * 4
    assert all(expected for _, _, expected in rows)
    with pytest.raises(ValueError, match="open extraction"):
        list(cases(True, reserved=True))
