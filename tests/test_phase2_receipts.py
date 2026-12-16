import pytest

from scripts.phase2_compare import cosine, rerank_indices


@pytest.mark.parametrize("index,score", [(False, 1), (0.0, 1), (0, True), (0, float("nan")), (0, float("inf"))])
def test_invalid_rerank_receipts_cannot_win(index, score):
    with pytest.raises(ValueError):
        rerank_indices({"results": [{"index": index, "relevance_score": score}]}, 1)


def test_rerank_ties_keep_input_order_even_for_shuffled_receipts():
    response = {"data": [{"index": i, "relevance_score": int(i == 1)} for i in (2, 0, 1)]}
    assert rerank_indices(response, 3) == [1, 0, 2]


@pytest.mark.parametrize("bad", [[0, 0], [True, 0], [1], [float("nan"), 0], [float("inf"), 0]])
def test_invalid_embedding_cannot_win_by_sort_order(bad):
    with pytest.raises(ValueError):
        cosine([1, 0], bad)

from scripts.phase2_holdout import check_reserved, check_sheet, check_sheet_columns, model_receipt, ranking
from scripts.phase2_multifield import cases, trial


@pytest.mark.parametrize("receipt,expected_error", [
    ({"status": "completed"}, "missing_model"),
    ({"model": "other", "status": "completed"}, "model_mismatch"),
    ({"model": "expected", "status": "incomplete"}, "incomplete_response"),
    ({"model": "expected", "status": "completed"}, None),
])
def test_multifield_requires_completed_receipt_even_when_answer_matches(receipt, expected_error):
    import httpx
    message = {"type": "message", "content": [{"type": "output_text", "text": "[]"}]}
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json={**receipt, "output": [message]}))
    with httpx.Client(base_url="https://example.invalid", transport=transport) as client:
        row = trial(client, (0, "feedback", "synthetic", [], "expected", "none"))
    assert row.get("error") == expected_error
    assert row["correct"] == (expected_error is None)
    assert row["ms"] >= 0


def test_empty_cells_reject_invented_text_even_without_numbers():
    text = "血糖 | 7.7 | mmol/L\n血钾 | | mmol/L\n氧合\n饱和度 | 96 | %\n心率 | | 次/分"
    assert all(check_sheet(text, 2).values())
    assert check_sheet_columns(text, 2)
    assert check_sheet_columns(text.replace("|", "\t"), 2)
    shifted = text.replace("血钾 | | mmol/L", "血钾 | mmol/L |")
    assert all(check_sheet(shifted, 2).values())
    assert not check_sheet_columns(shifted, 2)
    assert not check_sheet_columns(text.replace("|", " "), 2)
    assert not check_sheet(text.replace("血钾", "血钾 正常"), 2)["empty"]
    assert not check_sheet(text.replace("心率", "心率 七十"), 2)["pulse"]
    assert not check_sheet(text + "血钾 4", 2)["empty"]
    reserved = "血糖|6.25||mmol/L\n心率||79|次/分\n血氧|93|98|%"
    assert all(check_reserved(reserved, 0).values())
    assert not check_reserved(reserved.replace("血糖|6.25|", "血糖||6.25|"), 0)["血糖"]
    assert not check_reserved(reserved.replace("血糖|6.25|", "血糖|6.25|正常"), 0)["血糖"]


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
