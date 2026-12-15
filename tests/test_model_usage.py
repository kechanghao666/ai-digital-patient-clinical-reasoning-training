import pytest
from scripts.model_usage import summarize


def test_partial_receipts_are_not_zero_filled_or_combined_across_currencies():
    rows = [dict(model='a', request_id=str(n), http=200, amount=cost, currency=code, tokens=0)
            for n, (cost, code) in enumerate([('0.1','CNY'), ('0.2','cny'), (1,'USD')])]
    results = summarize(rows + [dict(model='a', http=502), dict(model='b', http=200)])
    assert results['a'] == dict(calls=4, failed=1, tokens_known=0, tokens_missing=1, amount_missing=1,
                                billed_by_currency={'CNY':'0.3', 'USD':'1'})
    assert results['b']['tokens_known'] is None and not results['b']['billed_by_currency']
    for bad in [rows[0], dict(rows[0], request_id='new', amount='NaN'), dict(rows[0], request_id=None)]:
        with pytest.raises(ValueError):
            summarize(rows + [bad])
