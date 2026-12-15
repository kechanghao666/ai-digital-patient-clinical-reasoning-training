"""Offline cross-check of the bundled case matrix and the saved Nexent feedback."""
import json
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parent
CASES = {
    "STEMI-001": (3, "心电图", 65),
    "APPY-001": (2, "腹部超声", 135),
    "STROKE-001": (2, "头颅CT平扫", 75),
    "CAP-001": (2, "胸部X线", 150),
    "DKA-001": (2, "动脉血气分析", 80),
}
ERRORS = {"diversion", "omission", "delay"}
CONTROLS = {"corrected", "routine", "timely"}


def check(ok, where):
    if not ok:
        raise ValueError(f"证据不一致 {where}")


def verify_row(row, live=False):
    case, action = row["case"], row["scenario"]
    version, exam, delay = CASES[case]
    minute = delay if action in {"delay", "timely"} else 10
    key = (case, action)
    check(row["version"] == version and row["minute"] == minute, key)
    if not live:
        rule = None
        if action == "delay":
            rule = f"r_{case.split('-')[0].lower()}_delay_fixture"
        elif action in ERRORS:
            rule = f"r_{case}_{action}"
        check(row["replay"] is True and row["expected"] == rule, key)
        check(row["observed"] == ([rule] if rule else []), key)
        if action in CONTROLS:
            return
    else:
        check(row["attempts"] == [200] and row["source"] == "nexent", key)
        check(all(row[k] is True for k in ("live", "event_bound", "deterioration")), key)
    stage = "治疗" if action == "delay" else "检查选择"
    seq = (1 if action == "omission" else 2) + int(not live)
    check(row["stage"] == stage and row["seq"] == seq, key)
    prefix = f"事件 #{seq}（模拟 {minute} 分钟）：错误环节：{stage}"
    for field in (["comment"] if live else ["feedback", "compact_template"]):
        sentence = row[field].split("。", 1)[0]
        check(prefix in sentence, (key, field))
        if action == "delay":
            check("处置未及时执行" in sentence, key)
        else:
            check("未开立" in sentence and exam in sentence, key)
            check(("肿瘤标志物" in sentence) == (action == "diversion"), key)


def main():
    for case in CASES:
        rows = json.loads((ROOT / f"{case}.json").read_text(encoding="utf-8"))
        check(len(rows) == 6 and {r["scenario"] for r in rows} == ERRORS | CONTROLS, case)
        for row in rows:
            check(row["case"] == case, case)
            verify_row(row)
    live = [json.loads(line) for line in (ROOT / "nexent.jsonl").read_text(encoding="utf-8").splitlines()]
    expected = {(case, action) for case in CASES for action in ERRORS}
    check({(r["case"], r["scenario"]) for r in live} == expected and len(live) == len(expected), "矩阵")
    for field in ("session", "event"):
        check(len({UUID(r[field]) for r in live}) == len(expected), field)
    for row in live:
        verify_row(row, live=True)
    print(f"默认病例 {len(CASES)}，错误触发及定位 {len(expected)}/{len(expected)}，"
          f"对照误触发 0/{len(CASES) * len(CONTROLS)}，Nexent 首次成功并绑定事件 {len(live)}/{len(expected)}")


if __name__ == "__main__":
    main()
