"""Repeat the same synthetic sheets and retain only response metadata and field checks."""
import argparse
import json
import os
from pathlib import Path
import time
import sys

import httpx
from phase2_compare import HOST, OCR
from phase2_holdout import checklist, check_sheet, check_sheet_columns

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.integration.ocr import CHECKLIST_PROMPT, TABLE_PROMPT, OcrError, checklist_payload, table_text
from app.integration.selected_models import TEACHER_MODELS


def measure(index, font, model, prompt=None):
    row = dict(sheet=index, model=model)
    payload = checklist_payload(model, checklist(index, font), prompt or CHECKLIST_PROMPT)
    start = time.monotonic()
    try:
        response = httpx.post(HOST + "/v2/chat/completions",
                              json=payload,
                              headers={"Authorization": "Bearer " + os.environ["PHASE2_API_KEY"]}, timeout=30)
        row["http"] = response.status_code
        response.raise_for_status()
        data = response.json()
        row["model_match"] = data.get("model") == row["model"]
        if not isinstance(data.get("choices"), list) or len(data["choices"]) != 1:
            raise ValueError("expected one OCR draft")
        choice = data["choices"][0]
        row["finish"] = choice.get("finish_reason")
        draft = choice["message"]["content"]
        if not row["model_match"] or row["finish"] != "stop" or not isinstance(draft, str) or not draft.strip():
            row["error"] = "empty_or_invalid"
        else:
            if payload["messages"][0]["content"][1]["text"] == TABLE_PROMPT:
                draft = table_text(draft)
            row["fields"] = check_sheet(draft, index)
            row["columns"] = check_sheet_columns(draft, index)
    except (OcrError, httpx.HTTPError, KeyError, IndexError, ValueError, TypeError, AttributeError) as exc:
        row["error"] = type(exc).__name__
    row["ms"] = round(1000 * (time.monotonic() - start))
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--font", default="C:/Windows/Fonts/msyh.ttc")
    parser.add_argument("--model", choices=OCR, default=TEACHER_MODELS["OCR_MODEL"])
    parser.add_argument("--prompt")
    args = parser.parse_args()
    failed = 0
    with args.output.open("x", encoding="utf8") as out:
        for index in (0, 1, 2, 3, 3, 2, 1, 0):
            result = measure(index, args.font, args.model, args.prompt)
            print(json.dumps(result), file=out, flush=True)
            failed += not (result.get("model_match") and result.get("columns")
                           and sum(result.get("fields", {}).values()) == 4)
    print(f"fully matched {8-failed}/8")
    raise SystemExit(int(bool(failed)))
