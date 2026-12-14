"""Synthetic-only, no retries. Run explicitly with an unused output directory."""
import argparse
import base64
import hashlib
import io
import json
import math
import os
import time
from pathlib import Path
from statistics import median

import httpx
from PIL import Image, ImageDraw, ImageFont

HOST = "https://maas-api.cn-huabei-1.xf-yun.com"
OCR = ["xoppaddleocrv16", "xophunyuanocr", "xopdeepseekocr"]
CHAT = ["spark-x2.6-4b", "spark-x2.6-1.7b", "spark-x2.5-4b", "spark-x2.5-1.7b"]
# Last case is held out from candidate ranking.
QUESTIONS = [
    ("胸痛放射到哪里？", "左肩", "两小时前"),
    ("腹痛多久了？", "八小时", "右下腹"),
    ("是否使用抗凝药？", "没有用过抗凝药", "今天早上发病"),
    ("休息后气短如何？", "休息后好转", "体温39度"),
    ("最近有没有漏打胰岛素？", "昨天漏打一次", "口渴两天"),
]
STAGES = ["病史采集", "检查选择", "鉴别诊断", "诊断", "治疗"]


def ordered_rows(rows, count):
    if (not isinstance(rows, list) or len(rows) != count
            or any(not isinstance(row, dict) or type(row.get("index")) is not int for row in rows)
            or {row["index"] for row in rows} != set(range(count))):
        raise ValueError("invalid response indices")
    return sorted(rows, key=lambda row: row["index"])


def rerank_indices(response, count):
    rows = ordered_rows(response.get("results", response.get("data")), count)
    if any(type(row.get("relevance_score")) not in (int, float)
           or not math.isfinite(row["relevance_score"]) for row in rows):
        raise ValueError("invalid relevance score")
    return [row["index"] for row in sorted(rows, key=lambda row: -row["relevance_score"])]


def cosine(a, b):
    if not a or len(a) != len(b) or any(
        type(x) not in (int, float) or not math.isfinite(x) for vector in (a, b) for x in vector
    ):
        raise ValueError("invalid embedding")
    na, nb = math.hypot(*a), math.hypot(*b)
    if not na or not nb or not math.isfinite(max(na, nb)):
        raise ValueError("invalid embedding norm")
    return math.fsum((x / na) * (y / nb) for x, y in zip(a, b, strict=True))


def model_receipt(obj, requested):
    returned = obj.get("model")
    if not returned:
        return {"model_echo": False, "error": "missing_model"}
    if returned != requested:
        return {"model_echo": False, "error": "model_mismatch"}
    return {"model_echo": True}


def sheet(i, font):
    image = Image.new("RGB", (800, 380), "white")
    draw = ImageDraw.Draw(image)
    face = ImageFont.truetype(font, 34)
    lines = ["教学模拟检查单", f"心率    {75+i} 次/分", f"时间    10:3{i}", "血钾    ______"]
    for n, line in enumerate(lines):
        draw.text((40, 24 + n * 86), line, fill="black", font=face)
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--font", default="C:/Windows/Fonts/msyh.ttc")
    args = p.parse_args()
    key = os.environ["PHASE2_API_KEY"]
    args.out.mkdir(parents=True, exist_ok=False)
    rows = []
    client = httpx.Client(base_url=HOST, headers={"Authorization": "Bearer " + key},
                          timeout=50, trust_env=False)

    def trial(role, index, rep, payload, path, check):
        row = dict(role=role, case=index, holdout=index == 4, repeat=rep,
                   model=payload["model"], effort=payload.get("reasoning", {}).get("effort"),
                   input_hash=hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
                   correct=False)
        start = time.perf_counter()
        try:
            r = client.post(path, json=payload)
            row["http"] = r.status_code
            r.raise_for_status()
            obj = r.json()
            row.update(returned_model=obj.get("model"), tokens=(obj.get("usage") or {}).get("total_tokens"))
            row.update(check(obj))
            row.update(model_receipt(obj, row["model"]))
            if not row["model_echo"]:
                row["correct"] = False
        except (httpx.HTTPError, ValueError, TypeError, IndexError, KeyError, AttributeError, ZeroDivisionError) as exc:
            row["error"] = type(exc).__name__
        row["ms"] = round((time.perf_counter()-start)*1000)
        rows.append(row)
        with (args.out / "rows.jsonl").open("a", encoding="utf8") as f:
            print(json.dumps(row, ensure_ascii=False), file=f)

    for rep in range(2):
        for i in (0, 4):
            image = sheet(i, args.font)
            def fields(o):
                s = "".join(o["choices"][0]["message"]["content"].split())
                flags = ["心率"+str(75+i)+"次/分" in s, "时间10:3"+str(i) in s,
                         s.count("血钾") == 1 and not s.partition("血钾")[2].strip("_|")]
                return dict(correct=all(flags), fields=flags)
            for model in OCR[rep:] + OCR[:rep]:
                trial("ocr", i, rep, dict(model=model, messages=[dict(role="user", content=[
                    dict(type="image_url", image_url={"url": image}),
                    dict(type="text", text="逐行抄录检查单，空栏留空。")])]), "/v2/chat/completions", fields)
            docs = ["心肌损伤标志物肌钙蛋白", "心电图评估心律"]
            query = "查看心律的检查" if i == 0 else "检测心肌损伤标志物"
            def ranking(order):
                if sorted(order) != [0, 1]:
                    raise ValueError("invalid candidate permutation")
                rank = order.index(1 if i == 0 else 0)+1
                return dict(correct=rank == 1, rank=rank, ndcg=1/math.log2(rank+1))
            def vectors(o):
                data = ordered_rows(o["data"], 3)
                q, *v = [a["embedding"] for a in data]
                def sim(j):
                    return cosine(q, v[j])
                return ranking(sorted(range(2), key=sim, reverse=True))
            trial("embedding", i, rep, dict(model="xop3qwen8bembedding", input=[query]+docs),
                  "/v2/embeddings", vectors)
            trial("rerank", i, rep, dict(model="xop3qwen8breranker", query=query, documents=docs),
                  "/v2/rerank", lambda o: ranking(rerank_indices(o, 2)))

    for effort in ("none", "low", "high"):
        for rep in range(2):
            for i, (question, target, other) in enumerate(QUESTIONS):
                expected = "B" if (rep+i)%2 else "A"
                facts = [target, other] if expected == "A" else [other, target]
                for role in ("patient", "feedback"):
                    prompt = f"只返回能回答问题的事实编号A或B。问题：{question}。A：{facts[0]}；B：{facts[1]}"
                    if role == "feedback":
                        prompt = "只返回唯一失分环节名称，不解释。封存评分：" + "；".join(
                            stage+("0/1" if n == i else "1/1") for n, stage in enumerate(STAGES))
                    def answer(o):
                        value = "".join(c["text"] for m in o["output"] if m["type"] == "message"
                                        for c in m["content"] if c["type"] == "output_text").strip()
                        return dict(correct=o["status"] == "completed" and
                                    value == (expected if role == "patient" else STAGES[i]))
                    models = CHAT if effort == "none" else CHAT[:2]
                    k = (i+rep) % len(models)
                    for model in models[k:] + models[:k]:
                        trial(role, i, rep, dict(model=model, input=prompt, store=False,
                              reasoning={"effort": effort}), "/v1/responses", answer)
    client.close()
    keys = sorted({(r["role"], r["model"], r["effort"], r["holdout"]) for r in rows})
    summary = []
    for role, model, effort, holdout in keys:
        group = [r for r in rows if (r["role"],r["model"],r["effort"],r["holdout"]) ==
                 (role, model, effort, holdout)]
        ms = sorted(r["ms"] for r in group)
        summary.append(dict(role=role, model=model, effort=effort, holdout=holdout, n=len(ms),
                            ok=sum(r["correct"] for r in group), p50=median(ms),
                            p95=ms[math.ceil(.95*len(ms))-1]))
    (args.out/"summary.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
    print(len(rows), "attempts", sum(r["correct"] for r in rows), "correct")


if __name__ == "__main__":
    main()
