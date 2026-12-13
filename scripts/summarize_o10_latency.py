"""汇总 O10 浏览器计时证据，输出可追溯到原轮次和原事件的分母、分位数与失败清单。

输入为 web/e2e/o10a-latency.mjs --o10-batch 生成的 o10-rows.json（也接受含 o10 的 run.json）。
同一会话重放不进入成功分母；失败后的重试单独列出；等待文字不算患者正文；
可见回答必须同时匹配 POST 事件和保存事件。
"""
from __future__ import annotations

import argparse
import hashlib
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
        data = {**data, **data["o10"]}
    if not isinstance(data.get("rows"), list):
        return None
    return data


def _batch_errors(data: dict, summary: dict, plan: dict, digest: str) -> list[str]:
    batch = plan["batches"].get(data.get("batch"))
    if not batch:
        return ["unknown_batch"]
    errors = set()
    if data.get("plan_id") != plan["plan_id"] or data.get("plan_sha256") != digest:
        errors.add("plan_mismatch")
    if data.get("thresholds") != plan["thresholds"]:
        errors.add("threshold_mismatch")
    if data.get("server_mode") != plan["required_server_mode"]:
        errors.add("real_mode_unconfirmed")
    if data.get("page_errors") or data.get("passed") is not True:
        errors.add("browser_checks_not_passed")
    if data.get("retry_of") or data.get("question_filter"):
        errors.add("diagnostic_only")
    first = [r for r in summary["rows"] if r["counted_first_attempt"]]
    expected = [(i, q["case"], q["question"], q["expected"])
                for i in range(1, batch["repetitions"] + 1) for q in batch["questions"]]
    summary["denominator"]["planned_first_attempts"] = len(expected)
    if [(r.get("repetition"), r.get("case"), r.get("question"), r.get("expected"))
            for r in first] != expected:
        errors.add("frozen_questions_mismatch")
    sessions = {}
    requests = set()
    events = set()
    for row in first:
        sid, rid = row.get("session_id"), row.get("request_id")
        event = row.get("posted_event") or {}
        eid = event.get("event_id")
        if not all(isinstance(x, str) and x.strip() for x in (sid, rid, eid)):
            errors.add("missing_identifiers")
            continue
        key = (row.get("repetition"), row.get("case"))
        if sessions.setdefault(key, sid) != sid:
            errors.add("invalid_session_group")
        if rid in requests or eid in events or event.get("replayed"):
            errors.add("duplicate_or_replayed_event")
        requests.add(rid)
        events.add(eid)
        if event.get("answer") != row.get("posted_answer") or eid not in (row.get("saved_event_ids") or []):
            errors.add("saved_event_unconfirmed")
        trace = (row.get("adapter_trace") or {}).get("trace") or {}
        if trace.get("request_id") != rid or sum(
            b.get("request_id") == rid and b.get("semantic") == "submit_fact_selection_committed"
            for b in trace.get("boundaries") or []
        ) != 1:
            errors.add("trusted_commit_unconfirmed")
    if len(set(sessions.values())) != len(sessions):
        errors.add("invalid_session_group")
    return sorted(errors)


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
            print(f"找不到 o10 rows：{path}", file=sys.stderr)
            return 2
        loaded.append((str(path), data))
    if not loaded:
        print("没有可汇总的 O10 证据", file=sys.stderr)
        return 2

    out = (args.out or (args.paths[0] if args.paths[0].is_dir() else args.paths[0].parent)).resolve()
    out.mkdir(parents=True, exist_ok=True)
    raw_plan = (ROOT / "evaluation/o10_latency_plan_20261209.json").read_bytes()
    plan = json.loads(raw_plan)
    digest = hashlib.sha256(raw_plan).hexdigest()
    thresholds = plan["thresholds"]
    reports = []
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
        summary["server_mode"] = data.get("server_mode")
        summary["plan_sha256"] = data.get("plan_sha256")
        summary["batch_errors"] = _batch_errors(data, summary, plan, digest)
        summary["observed_rows_pass"] = summary["pass"]
        summary["pass"] = summary["observed_rows_pass"] and not summary["batch_errors"]
        reports.append(summary)
    result = {
        "kind": "o10-latency-report",
        "thresholds": thresholds,
        "files": [source for source, _ in loaded],
        "reports": reports,
        "combined": None,
        "notice": "历史基线单列，不并入本轮分母；型号/推理档未出现在回执中，按未记录输出。",
    }
    (out / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                                      encoding="utf-8")
    markdown = ["# O10 学生页面计时汇总（各次运行独立统计）", ""]
    for report in reports:
        markdown.append(f"## {report.get('batch') or '未记录批次'}")
        markdown.append(f"来源：{report['source']}")
        markdown.append(f"冻结批次通过：{report['pass']}；核验问题：{', '.join(report['batch_errors']) or '无'}")
        markdown.append("")
        markdown.append(render_o10_markdown(report).split("\n", 1)[1])
    (out / "report.md").write_text("\n".join(markdown), encoding="utf-8")
    passed = all(report["pass"] for report in reports)
    print(json.dumps({
        "files": len(reports),
        "reports": [
            {"batch": report.get("batch"), "first_attempts": report["denominator"]["first_attempts"],
             "first_visible_within_5s": report["first_visible_within_5s"],
             "complete_and_saved_within_60s": report["complete_and_saved_within_60s"],
             "failures": len(report["failures"]), "retries": len(report["retries"]),
             "batch_errors": report["batch_errors"], "pass": report["pass"]}
            for report in reports
        ],
        "passed": passed,
    }, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
