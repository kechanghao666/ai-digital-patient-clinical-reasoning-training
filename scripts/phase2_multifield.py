"""Direct synthetic multi-field comparison. Only fixed synthetic prompts are used."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import time

import httpx

if __package__:
    from .phase2_compare import CHAT, HOST, model_receipt
else:
    from phase2_compare import CHAT, HOST, model_receipt

QUESTIONS = [
    ("气短在什么时候出现，休息能否缓解？", ["活动后", "好一点"]),
    ("发热最高几度，有无寒战？", ["39℃", "有"]),
    ("发热多久了，有没有兄弟姐妹？", ["三天", "未知"]),
    ("是否吸烟，痰是什么颜色？", ["未知", "黄绿色"]),
]
HISTORY = "三天前发热，最高39℃，有寒战。活动后气短，休息好一点。咳黄绿色痰。"
STAGES = ["病史采集", "检查选择", "鉴别诊断", "诊断", "治疗"]


def cases(structured, reserved=False):
    if structured and reserved:
        raise ValueError("the reserved case set currently defines only open extraction")
    history, questions = HISTORY, QUESTIONS
    scores_list = ([0, 1, 2, 2, 1], [2, 2, 0, 1, 2], [2] * 5, [1, 2, 1, 2, 0])
    if reserved:
        history = "周二晚饭后腹痛，先在脐周，后来转到右下腹。走路更疼，休息没有缓解。"
        questions = [
            ("疼痛最初在哪里，后来转到哪里？", ["脐周", "右下腹"]),
            ("星期几发作，哪顿饭后？", ["周二", "晚饭后"]),
            ("走路时疼痛如何，有没有发热？", ["更疼", "未知"]),
            ("有没有做过手术，休息后怎么样？", ["未知", "没有缓解"]),
        ]
        scores_list = ([2, 1, 2, 0, 2], [0, 2, 1, 2, 2], [2, 2, 2, 2, 1], [1, 1, 0, 2, 1])
    for question, expected in questions:
        prompt = ("只根据本例按问题顺序输出两个简短答案的JSON数组。不知道填未知，有无题填有或无。"
                  "其余直接截取原文，不补充无关信息。病例：" + history + "问题：" + question)
        if structured:
            prompt = ("从病史中选出每个问题的答案，按顺序只输出JSON字符串数组。"
                      "只能从以下短语中选原样字符串，每个问题只选一个。"
                      "选项：未知、黄绿色、活动后、三天、有、无、好一点、39℃。"
                      "未提及选未知，不能推断为无。病史：" + HISTORY + " 问题：" + question)
        yield "patient", prompt, expected
    for scores in scores_list:
        events = [(stage, score, "E" + str(17 - i * 3)) for i, (stage, score) in enumerate(zip(STAGES, scores))]
        prompt = ("各环节满分2分。按记录顺序只列未满分环节和对应事件号，输出JSON二维数组，"
                  "每行两个字符串，全满分输出空数组。记录为环节、得分、事件号。" +
                  json.dumps(events, ensure_ascii=False))
        if structured:
            prompt = ("严格过滤以下数据，只保留分数为0或1的行。删除分数，保留原顺序。"
                      '例：输入[["甲",1,"E8"],["乙",2,"E9"]]，输出[["甲","E8"]]。'
                      "没有符合条件的行输出[]。仅返回JSON，禁止解释。输入：" +
                      json.dumps(events, ensure_ascii=False))
        yield "feedback", prompt, [[stage, event] for stage, score, event in events if score < 2]


def trial(client, job):
    index, role, prompt, expected, model, effort = job
    row = dict(index=index, role=role, model=model, effort=effort, correct=False)
    start = time.monotonic()
    try:
        resp = client.post("/v1/responses", json=dict(model=model, input=prompt, store=False,
                                                     reasoning={"effort": effort}))
        row["http"] = resp.status_code
        resp.raise_for_status()
        obj = resp.json()
        row.update(model_receipt(obj, model))
        row["model_match"] = row["model_echo"]
        row["complete"] = obj.get("status") == "completed"
        if not row["model_match"]:
            return row
        if not row["complete"]:
            row["error"] = "incomplete_response"
            return row
        content = "".join(c["text"] for m in obj["output"] if m["type"] == "message"
                          for c in m["content"] if c["type"] == "output_text")
        row["synthetic_answer"] = content[:240]
        row["exact"] = json.loads(content) == expected
        row["correct"] = row["model_match"] and row["complete"] and row["exact"]
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
        row["error"] = type(exc).__name__
    finally:
        row["ms"] = round((time.monotonic() - start) * 1000)
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--structured", action="store_true")
    mode.add_argument("--reserved", action="store_true")
    parser.add_argument("--compare-efforts", action="store_true",
                        help="Compare none/low/high on the two X2.6 candidates")
    args = parser.parse_args()
    models = CHAT[:2] if args.compare_efforts else CHAT
    efforts = ["none", "low", "high"] if args.compare_efforts else ["none"]
    jobs = []
    for i, case in enumerate(cases(args.structured, args.reserved)):
        offset = i % len(efforts)
        for effort in efforts[offset:] + efforts[:offset]:
            for model in models[i % len(models):] + models[:i % len(models)]:
                jobs.append((i, *case, model, effort))
    key = os.getenv("PHASE2_API_KEY", "").strip()
    if not key:
        parser.error("PHASE2_API_KEY is required for the direct model comparison")
    headers = {"Authorization": "Bearer " + key}
    errors = 0
    with args.output.open("x", encoding="utf8") as out, httpx.Client(
            base_url=HOST, headers=headers, timeout=30, trust_env=False) as client, ThreadPoolExecutor(2) as pool:
        for result in pool.map(lambda job: trial(client, job), jobs):
            result["structured"] = args.structured
            result["reserved"] = args.reserved
            errors += int("error" in result)
            print(json.dumps(result), file=out, flush=True)
    print(json.dumps({"attempted": len(jobs), "errors": errors}))
    if errors:
        raise SystemExit(1)
