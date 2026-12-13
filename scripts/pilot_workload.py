"""Summarize the single-class timesheet without publishing personal identifiers."""
import argparse
import csv
import json
import math
from collections import defaultdict
from datetime import datetime
from pathlib import Path


def summarize(rows):
    totals = defaultdict(float)
    periods = defaultdict(list)
    rejected = []
    for n, row in enumerate(rows, 2):
        try:
            kind, teacher, block, activity = [row[k].strip() for k in (
                "记录类型", "教师代号", "课次代号", "工作类别")]
            start, end = [datetime.fromisoformat(row[k]) for k in ("开始时间含日期", "结束时间含日期")]
            pause = float(row["中断分钟"] or "0")
            minutes = (end - start).total_seconds() / 60 - pause
            if not all((kind, teacher, block, activity)) or not math.isfinite(pause) or pause < 0 or minutes <= 0:
                raise ValueError
            declared = row["有效人分钟"]
            if declared and not math.isclose(float(declared), minutes, abs_tol=0.01):
                raise ValueError
            timeline = periods[kind, teacher]
            if any(start < finish and end > begin for begin, finish in timeline):
                raise ValueError
            timeline.append((start, end))
            totals[kind, block, activity] += minutes
        except (KeyError, AttributeError, TypeError, ValueError):
            rejected.append(n)
    return {"excluded_csv_lines": rejected, "groups": [
        dict(record_type=k, lesson=b, activity=a, person_minutes=round(m, 2))
        for (k, b, a), m in sorted(totals.items())]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    with parser.parse_args().csv.open(encoding="utf-8-sig", newline="") as stream:
        report = summarize(csv.DictReader(stream))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(int(bool(report["excluded_csv_lines"])))
