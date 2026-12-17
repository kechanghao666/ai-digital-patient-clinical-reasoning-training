"""Recompute engineering results from de-identified first attempts; no platform access."""
import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).parent
if not __debug__:
    raise SystemExit("Run without -O")


def load(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


cases = [f"CASE-{i:03d}" for i in range(1, 6)]
answers = load("answers.json")
assert list(answers) == ["review", "control", "novel", "blind", "revised", "final-sample", "last"]
for name, rows in answers.items():
    assert [r["c"] for r in rows] == [case for case in cases for _ in range(4)]
    assert all(r["http"] == 200 and r["answer"] and 0 <= r["apiMs"] <= r["ms"] for r in rows)
    times = [r["ms"] for r in rows]
    print(name, "platform", sum(r["source"] == "Nexent 选取事实" for r in rows),
          "within 5s", sum(t <= 5000 for t in times), "median/max ms", median(times), max(times))

assert [r["q"] for r in answers["blind"]] == [r["q"] for r in answers["revised"]]
for index, expected, excluded in [
    (2, "还是", "左肩"), (5, "肚脐", "右下腹"), (6, "右下腹", "肚脐"),
    (7, "更明显", "没有咳嗽"), (9, "9点半", "右手"), (15, "没有咯血", "黄绿"),
    (16, "没用过抗生素", "退烧"), (17, "胰岛素", "血糖仪"), (20, "三四斤", "头痛"),
]:
    answer = answers["revised"][index - 1]["answer"]
    assert expected in answer and excluded not in answer, index

assert [r["q"] for r in answers["final-sample"]] == [r["q"] for r in answers["last"]]
expected = ("压榨", "左肩", "没有吐", "一包", "肚脐", "右下腹", "咳嗽时更明显", "没有腹泻",
            "9点半", "右手", "哥哥", "没有吃抗凝药", "39", "黄绿", "没有血丝", "没用过抗生素",
            "一直打胰岛素", "停了两天", "HI", "三四斤")
for group in ("final-sample", "last"):
    rows = answers[group]
    misses = [i for i, (row, key) in enumerate(zip(rows, expected, strict=True), 1)
              if key not in row["answer"]]
    print(group, "missing key phrases", misses, "selection retry ms",
          [r["selection_retry_ms"] for r in rows if r["selection_retry_ms"] is not None])
    assert misses == ([1, 11] if group == "final-sample" else [])

batches = load("feedback.json")
assert len(batches) == 3
assert len({batch["summary"]["plan_sha256"] for batch in batches}) == 1
durations = []
for batch in batches:
    runs = batch["runs"]
    assert len(runs) == 15 and not any(r["retry_of"] for r in runs)
    complete = [r for r in runs if r["status"] == "complete"]
    assert len(complete) == batch["summary"]["totals"]["runs_completed"]
    for row in complete:
        assert row["source"] == "nexent"
        assert row["stages"] == ["病史采集", "检查选择", "鉴别诊断", "诊断", "治疗"]
        durations.extend(row["validated_ms"])
    for case in cases:
        triple = [r for r in runs if r["run_id"].startswith(case + "#")]
        assert len({r["run_id"] for r in triple}) == 3
        assert len({r["input_sha256"] for r in triple}) == 1
    print("five-stage feedback", len(complete), "/15", [r["failure"] for r in runs if "failure" in r])
print("timed questions", len(durations), "max validated ms", max(durations))
checks = load("checks.json")
print("simulated workflow checks", sum(len(checks[c]) for c in cases), "teacher", len(checks["teacher"]))
