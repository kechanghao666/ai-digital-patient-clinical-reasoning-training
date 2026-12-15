"""Aggregate de-identified per-request receipts. Never estimate a bill from token counts."""
import argparse
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path


def summarize(rows):
    groups = {}
    seen = set()
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError(f'row {index}: expected object')
        model = row.get('model')
        request = row.get('request_id')
        if not isinstance(model, str) or not model.strip():
            raise ValueError(f'row {index}: missing model')
        if request is not None:
            if not isinstance(request, str) or not request.strip() or request in seen:
                raise ValueError(f'row {index}: invalid or repeated request ID')
            seen.add(request)
        g = groups.setdefault(model, dict(calls=0, failed=0, tokens_known=0, tokens_missing=0,
                                          amount_missing=0, billed_by_currency={}))
        g['calls'] += 1
        status = row.get('http')
        g['failed'] += int(bool(row.get('error')) or type(status) is not int or not 200 <= status < 300)
        tokens = row.get('tokens')
        if tokens is None:
            g['tokens_missing'] += 1
        elif type(tokens) is int and tokens >= 0:
            g['tokens_known'] += tokens
        else:
            raise ValueError(f'row {index}: invalid token count')
        if row.get('amount') is None:
            g['amount_missing'] += 1
            continue
        currency = row.get('currency')
        if not request or not isinstance(currency, str) or len(currency) != 3 or not currency.isascii() or not currency.isalpha():
            raise ValueError(f'row {index}: billed amount requires request ID and currency')
        try:
            amount = Decimal(str(row['amount']))
        except InvalidOperation as exc:
            raise ValueError(f'row {index}: invalid billed amount') from exc
        if not amount.is_finite() or amount < 0 or amount > 10**12 or amount.as_tuple().exponent < -12:
            raise ValueError(f'row {index}: invalid billed amount')
        bills = g['billed_by_currency']
        code = currency.upper()
        bills[code] = str(Decimal(bills.get(code, '0')) + amount)
    for group in groups.values():
        if group['tokens_missing'] == group['calls']:
            group['tokens_known'] = None
    return groups


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path, help='JSONL or a phase2 models.json archive')
    args = parser.parse_args()
    contents = args.file.read_text(encoding='utf-8-sig')
    if args.file.suffix == '.jsonl':
        rows = (json.loads(line, parse_float=Decimal) for line in contents.splitlines() if line.strip())
    else:
        archive = json.loads(contents, parse_float=Decimal)
        rows = (row for batch in archive.values() for row in batch)
    print(json.dumps(summarize(rows), ensure_ascii=False, indent=2))
