#!/usr/bin/env python3
"""Verify the frozen review package and the blank hand-off forms.

Checks the manifest file/rubric/knowledge hashes, the three template headers and planned rows,
and (with ``--require-blank``) that the real forms still contain no review content. This does not
start or certify a review; it only proves that the material handed to reviewers matches the frozen
case versions and is fillable without a second conflicting list.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
FORMS = ROOT / "docs" / "review-forms-20261127"
QA_HEADER = ["计划行号", "病例ID", "版本", "会话匿名ID", "请求ID", "提问", "完整回答", "允许事实", "禁止事实",
             "是否一致", "失败或超时", "评审人", "理由", "日期"]
STUDENT_HEADER = ["计划学生槽位", "实际匿名编号", "病例ID及版本", "轨迹位置", "评分环节", "专家独立原分",
                  "系统原分", "事先确认容差", "是否一致", "差异说明", "评审人", "日期"]
ERROR_HEADER = ["计划场景ID", "病例ID", "版本", "路径类型", "当时可见证据", "决策输入", "时间锚点",
                "预期后果", "例外", "是否纳入错误触发分母", "实际演进", "是否触发", "反馈是否准确",
                "审核人", "结论"]
CASES = {"APPY-001": "2", "CAP-001": "2", "DKA-001": "2", "STEMI-001": "3", "STROKE-001": "2"}
STAGES = ["病史采集", "检查选择", "鉴别诊断", "诊断", "治疗"]
PATHS = ["正常对照", "漏检查", "检查后延误", "不当检查", "不当处置", "纠正或例外"]
QA_UNFILLED = {"计划行号", "病例ID", "版本"}
STUDENT_UNFILLED = {"计划学生槽位", "评分环节"}
ERROR_UNFILLED = {"计划场景ID", "病例ID", "版本", "路径类型"}


def rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return [{(key or "").strip(): (value or "").strip() for key, value in row.items()}
                for row in csv.DictReader(stream)]


def header(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return [column.strip() for column in next(csv.reader(stream), [])]


def hashes(manifest: dict) -> dict:
    checked = []
    for case in manifest.get("cases", []):
        file_path = ROOT / case["file"]
        raw = file_path.read_bytes()
        data = json.loads(raw.decode("utf-8-sig"))
        rubric_hash = hashlib.sha256(json.dumps(data["rubric"], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        checked.append({
            "case_id": case["case_id"], "version": case["version"], "file": case["file"],
            "file_sha256_ok": hashlib.sha256(raw).hexdigest() == case["file_sha256"],
            "rubric_sha256_ok": rubric_hash == case["rubric_sha256"],
        })
    knowledge = ROOT / "knowledge" / "teaching_basis" / "manifest.json"
    return {
        "cases": checked,
        "knowledge_manifest_sha256_ok": hashlib.sha256(knowledge.read_bytes()).hexdigest() == manifest.get(
            "knowledge_manifest_sha256"),
    }


def filled_cells(rows_: list[dict[str, str]], allowed: set[str]) -> list[dict[str, str]]:
    filled = []
    for index, row in enumerate(rows_, start=2):
        for column, value in row.items():
            if column not in allowed and value:
                filled.append({"row": index, "column": column})
    return filled


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-blank", action="store_true",
                        help="Exit 2 if the real review forms contain any entered review content")
    parser.add_argument("--report", help="Write the JSON report to this new path")
    args = parser.parse_args()

    problems: list[str] = []
    manifest_path = FORMS / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    manifest_check = hashes(manifest)
    for item in manifest_check["cases"]:
        if not item["file_sha256_ok"]:
            problems.append(f"{item['case_id']} v{item['version']} 文件哈希不符")
        if not item["rubric_sha256_ok"]:
            problems.append(f"{item['case_id']} v{item['version']} 量表哈希不符")
    if not manifest_check["knowledge_manifest_sha256_ok"]:
        problems.append("知识清单哈希不符")

    templates = {}
    actual = {}
    for key, name, expected_header, unfilled in (
        ("qa", "问答抽检_20轮_待填写.csv", QA_HEADER, QA_UNFILLED),
        ("student", "学生专家评分_至少3人_待填写.csv", STUDENT_HEADER, STUDENT_UNFILLED),
        ("error", "错误决策演进_待临床定义.csv", ERROR_HEADER, ERROR_UNFILLED),
    ):
        path = FORMS / name
        actual_header = header(path)
        data = rows(path)
        templates[key] = {"file": name, "rows": len(data), "header_ok": actual_header == expected_header,
                          "header": actual_header}
        if actual_header != expected_header:
            problems.append(f"{name} 表头与冻结模板不符")
        actual[key] = {"rows": data, "filled": filled_cells(data, unfilled)}

    qa = actual["qa"]["rows"]
    if len(qa) != 20:
        problems.append(f"20 轮问答表应为 20 行，实际 {len(qa)} 行")
    expected_qa = [(case, version) for case, version in CASES.items() for _ in range(4)]
    seen_qa = [(row.get("病例ID", ""), row.get("版本", "")) for row in qa]
    if sorted(seen_qa) != sorted(expected_qa):
        problems.append("20 轮问答表的病例/版本分配与冻结清单不符")

    student = actual["student"]["rows"]
    if len(student) != 15:
        problems.append(f"学生评分表应为 15 行（3 槽位×5 环节），实际 {len(student)} 行")
    expected_student = [(f"待招募-{n}", stage) for n in range(1, 4) for stage in STAGES]
    if [(row.get("计划学生槽位", ""), row.get("评分环节", "")) for row in student] != expected_student:
        problems.append("学生评分表的槽位/五环节顺序与冻结模板不符")

    error = actual["error"]["rows"]
    if len(error) != 30:
        problems.append(f"错误决策表应为 30 行（5 病例×6 路径），实际 {len(error)} 行")
    seen_error = {(row.get("病例ID", ""), row.get("版本", ""), row.get("路径类型", "")) for row in error}
    expected_error = {(case, version, path) for case, version in CASES.items() for path in PATHS}
    if seen_error != expected_error:
        problems.append("错误决策表的病例/版本/路径矩阵与冻结模板不符")

    blank = {key: {"filled_cell_count": len(value["filled"]), "filled_cells": value["filled"]}
             for key, value in actual.items()}
    if args.require_blank:
        for key, value in blank.items():
            if value["filled_cell_count"]:
                problems.append(f"{key} 真实评审表已有内容，不能当作待填空白表交接")

    report = {
        "ok": not problems,
        "forms_dir": str(FORMS.relative_to(ROOT)).replace("\\", "/"),
        "manifest": manifest_check,
        "templates": templates,
        "blank_forms": blank,
        "require_blank": args.require_blank,
        "problems": problems,
        "scope": "文件与模板一致性检查；不启动、不认证、不代替任何真人评审。",
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        path = Path(args.report)
        if path.exists():
            print(json.dumps({"ok": False, "error": f"{path} 已存在；检查报告不覆盖"}, ensure_ascii=False))
            raise SystemExit(2)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(text)
    raise SystemExit(0 if report["ok"] else 2)


if __name__ == "__main__":
    main()