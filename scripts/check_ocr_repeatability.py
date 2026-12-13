"""Repeat the same synthetic sheets and retain only response metadata and field checks."""
import argparse
import json
import os
from pathlib import Path
import time

import httpx
from phase2_compare import HOST, OCR
from phase2_holdout import checklist, check_sheet


def measure(index, font, model):
    row = dict(sheet=index, model=model)
    content = [{"type": "image_url", "image_url": {"url": checklist(index, font)}},
               {"type": "text", "text": "请逐字转写图中的检查单文字，缺字或缺项处如实标注，不要补造。"}]
    start = time.monotonic()
    try:
        response = httpx.post(HOST + "/v2/chat/completions",
                              json={"model": row["model"], "messages": [{"role": "user", "content": content}]},
                              headers={"Authorization": "Bearer " + os.environ["PHASE2_API_KEY"]}, timeout=30)
        row["http"] = response.status_code
        response.raise_for_status()
        data = response.json()
        row["model_match"] = data.get("model") == row["model"]
        choice = data["choices"][0]
        row["finish"] = choice.get("finish_reason")
        draft = choice["message"]["content"]
        if not isinstance(draft, str) or not draft.strip():
            row["error"] = "empty_or_invalid"
        else:
            row["fields"] = check_sheet(draft, index)
    except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError, AttributeError) as exc:
        row["error"] = type(exc).__name__
    row["ms"] = round(1000 * (time.monotonic() - start))
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--font", default="C:/Windows/Fonts/msyh.ttc")
    parser.add_argument("--model", choices=OCR, default="xophunyuanocr")
    args = parser.parse_args()
    failed = 0
    with args.output.open("x", encoding="utf8") as out:
        for index in (0, 1, 2, 3, 3, 2, 1, 0):
            result = measure(index, args.font, args.model)
            print(json.dumps(result), file=out, flush=True)
            failed += not (result.get("model_match") and sum(result.get("fields", {}).values()) == 4)
    print(f"fully matched {8-failed}/8")
    raise SystemExit(int(bool(failed)))
