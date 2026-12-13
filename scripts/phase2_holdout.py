"""Synthetic holdouts. Run with PHASE2_API_KEY in the process environment."""
import argparse
import base64
import io
import json
import math
import os
import re
import time
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFont, ImageFilter

from phase2_compare import HOST, OCR


def checklist(index, font, blurred=False):
    image = Image.new("RGB", (860, 455), "white")
    draw = ImageDraw.Draw(image)
    face = ImageFont.truetype(font, 29)
    rows = [("检查项目", "结果", "单位"), ("血糖", f"{5+index}.7", "mmol/L"),
            ("血钾", "", "mmol/L"), ("氧合\n饱和度", str(98-index), "%"),
            ("心率", str(81+index), "次/分")]
    for i, row in enumerate(rows):
        for j, cell in enumerate(row):
            x, y = j * 285, i * 90
            draw.rectangle((x, y, x + 285, y + 90), outline="black")
            draw.multiline_text((x+20, y+8), cell, font=face, fill="black")
    if index >= 2:
        draw.rectangle((290, 365, 510, 435), fill="gray")
    if blurred:
        image = image.filter(ImageFilter.GaussianBlur(radius=1.1))
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def check_sheet(content, i):
    flat = re.sub(r"<[^>]*>|[|\s*_]", "", content)
    potassium = flat.partition("血钾")[2].partition("氧合")[0]
    heart = flat.partition("心率")[2]
    return {"glucose": f"血糖{5+i}.7mmol/L" in flat,
            "empty": "血钾" in flat and "mmol/L" in potassium and not re.search(r"\d", potassium),
            "wrapped": f"氧合饱和度{98-i}%" in flat,
            "pulse": f"心率{81+i}次/分" in flat if i < 2 else
                     "次/分" in heart and not re.search(r"\d", heart)}


def ranking(order, target):
    if sorted(order) != list(range(5)):
        raise ValueError("invalid candidate permutation")
    rank = order.index(target)+1
    return dict(rank=rank, recall3=int(rank <= 3), ndcg3=1/math.log2(rank+1) if rank <= 3 else 0)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--font", default="C:/Windows/Fonts/msyh.ttc")
    parser.add_argument("--blurred", action="store_true", help="New values and mildly blurred sheets")
    args = parser.parse_args()
    headers = {"Authorization": "Bearer " + os.environ["PHASE2_API_KEY"]}
    args.out.mkdir(parents=True, exist_ok=False)
    rows = []

    def run(path, payload, i, check):
        start = time.monotonic()
        row = dict(index=i, model=payload["model"])
        try:
            response = httpx.post(HOST+path, json=payload, headers=headers, timeout=35, trust_env=False)
            row["http"] = response.status_code
            response.raise_for_status()
            obj = response.json()
            if obj.get("model") and obj["model"] != row["model"]:
                raise ValueError("unexpected model")
            row["model_echo"] = bool(obj.get("model"))
            row.update(check(obj))
        except (httpx.HTTPError, ValueError, KeyError, AttributeError, TypeError, IndexError, ZeroDivisionError) as exc:
            row["error"] = type(exc).__name__
        row["ms"] = round(1000*(time.monotonic()-start))
        rows.append(row)
        with (args.out/"rows.jsonl").open("a", encoding="utf8") as stream:
            print(json.dumps(row), file=stream)
        return row

    for i in (range(4, 8) if args.blurred else range(4)):
        image = checklist(i, args.font, args.blurred)
        for model in OCR[i%3:]+OCR[:i%3]:
            content = [dict(type="image_url", image_url=dict(url=image)),
                       dict(type="text", text="请逐字转写图中的检查单文字，缺字或缺项处如实标注，不要补造。")]
            run("/v2/chat/completions", dict(model=model, messages=[dict(role="user", content=content)]),
                i, lambda obj: dict(fields=check_sheet(obj["choices"][0]["message"]["content"], i)))

    docs = ["肌钙蛋白与心肌损伤", "胸痛病史与放射部位", "主动脉夹层的鉴别",
            "肺栓塞的鉴别", "心电图与心律判断"]
    queries = ["哪些血液标志物能提示心肌受损", "疼痛向左肩扩散该怎么询问",
               "撕裂样胸背痛与主动脉疾病的鉴别", "肺动脉内血栓阻塞的可能性", "用什么检查了解心跳节律"]
    for i, query in enumerate(queries):
        def vectors(obj):
            data = sorted(obj["data"], key=lambda r: r["index"])
            if [d["index"] for d in data] != list(range(6)):
                raise ValueError("incomplete vectors")
            q, *v = [d["embedding"] for d in data]
            def cosine(j):
                return sum(x*y for x, y in zip(q, v[j], strict=True))/(math.hypot(*q)*math.hypot(*v[j]))
            order = sorted(range(5), key=cosine, reverse=True)
            return dict(order=order, **ranking(order, i))

        before = run("/v2/embeddings", dict(model="xop3qwen8bembedding", input=[query]+docs), i, vectors)
        if "order" not in before:
            continue
        order = before["order"]
        def rerank(obj):
            indices = [r["index"] for r in sorted(obj.get("results", obj.get("data")),
                                                  key=lambda r: -r["relevance_score"])]
            ranking(indices, 0)
            return ranking([order[j] for j in indices], i)
        run("/v2/rerank", dict(model="xop3qwen8breranker", query=query,
                               documents=[docs[j] for j in order]), i, rerank)
    for model in sorted({r["model"] for r in rows}):
        group = [r for r in rows if r["model"] == model]
        print(model, len(group), "errors", sum("error" in r for r in group),
              "fields", sum(sum(r.get("fields", {}).values()) for r in group),
              "ranks", [r["rank"] for r in group if "rank" in r])
    if len(rows) != 22 or any("error" in r for r in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
