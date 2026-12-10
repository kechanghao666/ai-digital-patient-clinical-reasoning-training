"""汇总 O10 浏览器计时证据，输出可追溯到原轮次和原事件的分母、分位数与失败清单。

输入为 web/e2e/o10a-latency.mjs --o10-batch 生成的 o10-rows.json（也接受含 o10 的 run.json）。
同一会话重放不进入成功分母；失败后的重试单独列出；等待文字不算患者正文；
可见回答必须同时匹配 POST 事件和保存事件。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.o9_o10_reporting import (  # noqa: E402
    render_o10_markdown,
    summarize_o10_rows,
    redact_text,
)


def _load(path: Path) -> dict[str, Any] | None:
    if path.is_dir():
        for name in ("o10-rows.json", "run.json"):
            candidate = path / name
            if candidate.exists():
                path = candidate
                break
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if "o10" in data and isinstance(data["o10"], dict):
        data = data["o10"]
    if not isinstance(data.get("rows"), list):
        return None
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path,
                        help="o10-rows.json、run.json 或包含它们的目录")
    parser.add_argument("--out", type=Path, help="输出目录；默认取第一个输入所在目录")
    args = parser.parse_args()

    loaded: list[tuple[str, dict[str, Any]]] = []
    for path in args.paths:
        data = _load(path)
        if data is None:
            print(f"跳过：找不到 o10 rows：{path}", file=sys.stderr)
            continue
        loaded.append((str(path), data))
    if not loaded:
        print("没有可汇总的 O10 证据", file=sys.stderr)
        return 2

    out = (args.out or (args.paths[0] if args.paths[0].is_dir() else args.paths[0].parent)).resolve()
    out.mkdir(parents=True, exist_ok=True)
    thresholds = loaded[0][1].get("thresholds") or {}
    batch_labels = {data.get("batch") for _, data in loaded}
    reports = []
    all_rows: list[dict[str, Any]] = []
    for source, data in loaded:
        rows = []
        for row in data.get("rows") or []:
            row = dict(row)
            row["file"] = source
            row["batch"] = data.get("batch")
            row["error"] = redact_text(row.get("error")) if row.get("error") else row.get("error")
            rows.append(row)
        summary = summarize_o10_rows(rows, thresholds, batch=data.get("batch"),
                                     historical=data.get("historical"))
        summary["source"] = source
        reports.append(summary)
        all_rows.extend(rows)

    combined = None
    if len(batch_labels) == 1:
        combined = summarize_o10_rows(all_rows, thresholds, batch=next(iter(batch_labels)),
                                      historical=None)
        combined["source"] = "combined"
    result = {
        "kind": "o10-latency-report",
        "thresholds": thresholds,
        "files": [source for source, _ in loaded],
        "reports": reports,
        "combined": combined,
        "notice": "历史基线单列，不并入本轮分母；型号/推理档未出现在回执中，按未记录输出。",
    }
    (out / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                                      encoding="utf-8")
    markdown = ["# O10 真实学生页面计时汇总", ""]
    for report in reports:
        markdown.append(f"## {report.get('batch') or '未记录批次'}")
        markdown.append(f"来源：{report['source']}")
        markdown.append("")
        markdown.append(render_o10_markdown(report).split("\n", 1)[1])
    if combined is not None:
        markdown.append("## 合并（同批次）")
        markdown.append(render_o10_markdown(combined).split("\n", 1)[1])
    else:
        markdown.append("## 合并")
        markdown.append("输入包含多个批次，未合并分母；请分别查看各批次。")
    (out / "report.md").write_text("\n".join(markdown), encoding="utf-8")
    passed = all(report["pass"] for report in reports)
    print(json.dumps({
        "files": len(reports),
        "reports": [
            {"batch": report.get("batch"), "first_attempts": report["denominator"]["first_attempts"],
             "first_visible_within_5s": report["first_visible_within_5s"],
             "complete_and_saved_within_60s": report["complete_and_saved_within_60s"],
             "failures": len(report["failures"]), "retries": len(report["retries"]),
             "pass": report["pass"]}
            for report in reports
        ],
        "passed": passed,
    }, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
