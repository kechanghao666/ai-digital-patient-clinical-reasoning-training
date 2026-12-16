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

if __package__:
    from .phase2_compare import HOST, OCR, cosine, model_receipt, ordered_rows, rerank_indices
else:
    from phase2_compare import HOST, OCR, cosine, model_receipt, ordered_rows, rerank_indices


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
    labels = ["血糖", "血钾", "氧合饱和度", "心率"]
    fields = ["glucose", "empty", "wrapped", "pulse"]
    values = [f"{5+i}.7mmol/L", "mmol/L", f"{98-i}%", f"{81+i}次/分" if i < 2 else "次/分"]
    parts = re.split("(" + "|".join(labels) + ")", flat)
    if parts[1::2] != labels:
        return dict.fromkeys(fields, False)
    return {name: actual == expected for name, actual, expected in zip(fields, parts[2::2], values, strict=True)}


def check_sheet_columns(content, i):
    """Keep the historic text score separate from explicit cell alignment."""
    rows = []
    for line in re.sub(r"氧合\s+饱和度", "氧合饱和度", content).splitlines():
        cells = re.split(r"[|\t]", line.strip(" |"))
        row = tuple(cell.strip() for cell in cells)
        if row[0] in ("血糖", "血钾", "氧合饱和度", "心率"):
            rows.append(row)
    return rows == [("血糖", f"{5+i}.7", "mmol/L"), ("血钾", "", "mmol/L"),
                    ("氧合饱和度", str(98-i), "%"), ("心率", str(81+i) if i < 2 else "", "次/分")]


def reserved_sheet(index, font):
    image = Image.new("RGB", (950, 430), "white")
    draw = ImageDraw.Draw(image)
    face = ImageFont.truetype(font, 28)
    rows = [("指标", "初测", "复测", "单位"), ("血糖", f"{6+index}.25", "", "mmol/L"),
            ("心率", "", str(79-index), "次/分"), ("血氧", str(93+index), "98", "%")]
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            x, y = 230*j, 100*i
            draw.rectangle((x, y, x+230, y+100), outline="black")
            draw.text((x+15, y+22), value, font=face, fill="black")
    if index % 2:
        image = image.filter(ImageFilter.GaussianBlur(radius=1.2))
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def check_reserved(content, i):
    # Require explicit column boundaries, including the two blank cells.
    rows = [tuple(cell.strip() for cell in line.strip().strip("|").split("|"))
            for line in content.splitlines() if line.strip()]
    expected = [("血糖", f"{6+i}.25", "", "mmol/L"), ("心率", "", str(79-i), "次/分"),
                ("血氧", str(93+i), "98", "%")]
    return {row[0]: len(rows) == 3 and rows[j] == row for j, row in enumerate(expected)}


def ranking(order, target):
    if sorted(order) != list(range(5)):
        raise ValueError("invalid candidate permutation")
    rank = order.index(target)+1
    return dict(rank=rank, recall3=int(rank <= 3), ndcg3=1/math.log2(rank+1) if rank <= 3 else 0)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--font", default="C:/Windows/Fonts/msyh.ttc")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--reserved", action="store_true")
    mode.add_argument("--blurred", action="store_true", help="New values and mildly blurred sheets")
    args = parser.parse_args()
    headers = {"Authorization": "Bearer " + os.environ["PHASE2_API_KEY"]}
    args.out.mkdir(parents=True, exist_ok=False)
    rows = []

    def run(path, payload, i, check):
        start = time.monotonic()
        row = dict(index=i, model=payload["model"], reserved=args.reserved, blurred=args.blurred or bool(args.reserved and i % 2))
        try:
            response = httpx.post(HOST+path, json=payload, headers=headers, timeout=35, trust_env=False)
            row["http"] = response.status_code
            response.raise_for_status()
            obj = response.json()
            row.update(model_receipt(obj, row["model"]))
            if row["model_echo"]:
                row.update(check(obj))
        except (httpx.HTTPError, ValueError, KeyError, AttributeError, TypeError, IndexError, ZeroDivisionError) as exc:
            row["error"] = type(exc).__name__
        row["ms"] = round(1000*(time.monotonic()-start))
        rows.append(row)
        with (args.out/"rows.jsonl").open("a", encoding="utf8") as stream:
            print(json.dumps(row), file=stream)
        return row

    for i in (range(4, 8) if args.blurred else range(4)):
        image = reserved_sheet(i, args.font) if args.reserved else checklist(i, args.font, args.blurred)
        grade = check_reserved if args.reserved else check_sheet
        prompt = ("只输出三行数据，无表头，每行按指标|初测|复测|单位，空格子不填字。" if args.reserved
                  else "请逐字转写图中的检查单文字，缺字或缺项处如实标注，不要补造。")
        for model in OCR[i%3:]+OCR[:i%3]:
            content = [dict(type="image_url", image_url=dict(url=image)),
                       dict(type="text", text=prompt)]
            run("/v2/chat/completions", dict(model=model, messages=[dict(role="user", content=content)]),
                i, lambda obj: dict(fields=grade(obj["choices"][0]["message"]["content"], i)))

    docs = ["肌钙蛋白与心肌损伤", "胸痛病史与放射部位", "主动脉夹层的鉴别",
            "肺栓塞的鉴别", "心电图与心律判断"]
    queries = ["哪些血液标志物能提示心肌受损", "疼痛向左肩扩散该怎么询问",
               "撕裂样胸背痛与主动脉疾病的鉴别", "肺动脉内血栓阻塞的可能性", "用什么检查了解心跳节律"]
    if args.reserved:
        docs = ["甲病例 v1 体温观察记录", "乙病例 v2 体温观察记录", "甲病例 v2 体温观察记录",
                "甲病例 v2 氧饱和度变化", "乙病例 v2 饮食史"]
        queries = ["甲病例第一版发热情况", "乙病例第二版发烧记录", "甲病例新版 v2 的体温",
                   "甲病例第二版血氧趋势", "乙病例第二版进食情况"]
    for i, query in enumerate(queries):
        def vectors(obj):
            data = ordered_rows(obj["data"], 6)
            q, *v = [d["embedding"] for d in data]
            def similarity(j):
                return cosine(q, v[j])
            order = sorted(range(5), key=similarity, reverse=True)
            return dict(order=order, **ranking(order, i))

        before = run("/v2/embeddings", dict(model="xop3qwen8bembedding", input=[query]+docs), i, vectors)
        if "order" not in before:
            continue
        order = before["order"]
        def rerank(obj):
            indices = rerank_indices(obj, len(order))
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
