"""Compare separately completed five-stage forms using a pre-agreed absolute tolerance."""
import argparse
import csv
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

from summarize_evaluation_forms import STAGES, STUDENT_HEADER, summarize_student

ROOT = Path(__file__).resolve().parents[1]
KEY = ["实际匿名编号", "病例ID及版本", "轨迹位置", "评分环节"]


def number(value):
    try:
        n = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("分值须为数字") from exc
    if not n.is_finite() or n < 0:
        raise ValueError("分值或容差无效")
    return n


def load(path, columns):
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != KEY + columns:
            raise ValueError(f"{path.name} 列名不符")
        for row in reader:
            if None in row or not all(v and v.strip() for v in row.values()):
                raise ValueError(f"{path.name} 第 {reader.line_num} 行缺失或错列")
            key = tuple(row[k].strip() for k in KEY)
            if key in rows:
                raise ValueError(f"重复记录，第 {reader.line_num} 行")
            rows[key] = row
    return rows


def compare(teacher, system, tolerance):
    manifest = json.loads((ROOT / "docs/review-forms-20261127/manifest.json").read_text(encoding="utf8"))
    limits = {}
    frozen = set()
    for case in manifest["cases"]:
        pair = case["case_id"], str(case["version"])
        frozen.add(pair)
        rubric = json.loads((ROOT / case["file"]).read_text(encoding="utf8"))["rubric"]
        for stage in STAGES:
            limits["@".join(pair), stage] = sum(number(str(item["weight"])) for item in rubric if item["stage"] == stage)
        # score_session appends exam_stewardship outside the per-case rubric.
        limits["@".join(pair), "检查选择"] += Decimal("1")
    a = load(teacher, ["专家独立原分", "评审人", "日期"])
    b = load(system, ["系统原分"])
    if not a or a.keys() != b.keys():
        raise ValueError("两表必须按匿名编号、版本、轨迹、环节一一对应")
    rows = []
    traces = {}
    for key, row in a.items():
        student, case, trace, stage = key
        if traces.setdefault(trace, (student, case)) != (student, case):
            raise ValueError("同一训练轨迹不能归属于多个学生或病例版本")
        x, y = number(row["专家独立原分"]), number(b[key]["系统原分"])
        if max(x, y) > limits.get((case, stage), -1):
            raise ValueError("版本、环节或分数范围错误")
        rows.append({**row, "系统原分": str(y), "事先确认容差": str(tolerance),
                     "是否一致": "是" if abs(x-y) <= tolerance else "否", "差异说明": f"绝对差 {abs(x-y)}"})
    if any({k[-1] for k in a if k[:3] == trace} != set(STAGES) for trace in {k[:3] for k in a}):
        raise ValueError("每次训练必须有完整五环节")
    summary = summarize_student(rows, frozen)
    if summary["invalid_rows"]:
        raise ValueError("存在无效评分行")
    return rows, summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("teacher", "system", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--tolerance", required=True, type=number)
    args = parser.parse_args()
    rows, summary = compare(args.teacher, args.system, args.tolerance)
    with args.output.open("x", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=STUDENT_HEADER)
        writer.writeheader()
        writer.writerows(rows)
    agreed = sum(row["是否一致"] == "是" for row in rows)
    print(json.dumps({"students": summary["complete_students"], "rows": len(rows),
                      "agreed": agreed, "agreement_percent": round(100 * agreed / len(rows), 2),
                      "at_least_3_students": summary["complete_students"] >= 3,
                      "at_least_85_percent": 100 * agreed >= 85 * len(rows)}, ensure_ascii=False))
