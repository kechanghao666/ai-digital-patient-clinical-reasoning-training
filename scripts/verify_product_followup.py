"""Recompute archived product checks offline; failures are data, not passing samples."""
from collections import Counter
import json
from pathlib import Path
import re
from statistics import median

from eval_voice import distance

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "docs/evidence/product-followup"


def load(name):
    return json.loads((ARCHIVE / (name + ".json")).read_text(encoding="utf8"))


def check(valid, context):
    if not valid:
        raise ValueError(f"归档无法复算：{context}")


def timing():
    for name, batch in load("timing").items():
        rows = batch["rows"]
        samples = {(r["case"], r["question"]) for r in rows}
        check(len(samples) == 8 and len(rows) == batch["attempts"] == 24, name)
        for n in (1, 2, 3):
            check({(r["case"], r["question"]) for r in rows if r["repeat"] == n} == samples, name)
        times = sorted(r["first_ms"] for r in rows if "first_ms" in r)
        check(batch["median_ms"] == (median(times) if times else None), name)
        check(batch["p95_ms"] == (times[22] if len(times) == 24 else None), name)
        check(batch["max_ms"] == max(times, default=None), name)
        passed = sum(1 for r in rows if r["http"] == 200 and r.get("correct") and r.get("saved")
                     and r["visible"] == r["expected"] and r["first_ms"] <= 5000 and r["verified_ms"] <= 60000
                     and r.get("workspace_retry_ms") is None and r.get("selection_retry_ms") is None)
        check(passed == batch["ok"], name)
        print(f"问诊 {name} 首次达标 {passed}/24")


def feedback():
    data = load("feedback")
    cases = {f"CASE-{n:03}" for n in range(1, 6)}
    expected = {f"{c}#attempt-{n}" for c in cases for n in (1, 2, 3)}
    stages = {"病史采集", "检查选择", "鉴别诊断", "诊断", "治疗"}
    check(all(r["batch"] in data["summary"] for r in data["completed"]), "未登记批次")
    for name, batch in data["summary"].items():
        done = [r for r in data["completed"] if r["batch"] == name]
        check(len(done) == batch["runs_completed"] and len(batch["failures"]) == batch["runs_failed"], name)
        check(Counter(r["run"] for r in done + batch["failures"]) == Counter(expected), name)
        check(Counter(r["run"] for r in done) == Counter(r["run"] for r in batch["feedback_trace"]), name)
        for r in done:
            check(r["source"] == "nexent" and r["run"].startswith(r["case"] + "#"), name)
            check(Counter(d["stage"] for d in r["directions"]) == Counter(stages), name)
        consistent = 0
        for case in cases:
            runs = [r["directions"] for r in done if r["case"] == case]
            if len(runs) == 3 and runs[0] == runs[1] == runs[2]:
                consistent += 1
        check(consistent == batch["cases_consistent"] and (consistent == 5) == batch["consistent"], name)
        print(f"五例 {name} 完整 {len(done)}/15，方向一致 {consistent}/5")


def compound_history():
    data = load("scope")
    for version, names in [(5, ("before", "new", "live")), (6, ("first", "after", "live"))]:
        plan = ROOT / f"evaluation/history_scope_v{version}.json"
        expected = [(case, *turn) for case, turns in json.loads(plan.read_text(encoding="utf8"))
                    for turn in turns]
        for label in names:
            name = f"scope{version}-{label}"
            rows = data[name]
            for row, (case, question, required, banned) in zip(rows, expected, strict=True):
                check((row["case"], row["question"]) == (case, question), name)
                passed = (row["status"] == 200 and row["saved"]
                          and all(x in row["answer"] for x in required)
                          and not any(x in row["answer"] for x in banned))
                check(passed == row["passed"], name)
                if label == "live":
                    if row["source"] == "nexent":
                        check(row["trusted"] and row["atoms"], name)
                    else:
                        check(row["source"] == "local_no_candidates" and not row["atoms"], name)
            print(f"分句 {name} {sum(r['passed'] for r in rows)}/{len(rows)}")


def voice():
    info = load("voice-quantities")
    questions = json.loads((ROOT / "evaluation/voice_quantities.json").read_text(encoding="utf8"))
    check(info["synthetic"] and len(info["batches"]) == 2, "合成语音批次")
    for batch in info["batches"]:
        stats = batch["summary"]
        rows = batch["rows"]
        check([r["reference"] for r in rows] == questions, "语音题目")
        edits = [distance(r["reference"], re.sub(r"[\s，。？！,.?!]", "", r["text"])) for r in rows]
        check(edits == [r["edits"] for r in rows], "逐题编辑距离")
        check(sum(edits) == stats["edits"] and edits.count(0) == stats["exact"], "语音总数")
        check(len(edits) == stats["completed"] == stats["attempted"], "语音分母")
        check(sum(map(len, questions)) == stats["reference_chars"], "语音字数")
        print(f"语音 {stats['workers']} 线程 {edits.count(0)}/{len(rows)}，编辑差异 {sum(edits)}")


if __name__ == "__main__":
    timing()
    feedback()
    compound_history()
    voice()
