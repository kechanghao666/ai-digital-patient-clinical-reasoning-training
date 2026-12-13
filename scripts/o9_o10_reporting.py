"""O9/O10 复核报告的纯计算部分：方向、分母、分位数、差异与可追溯行。

本模块不访问网络、不读取凭据、不依赖数据库；执行脚本和 pytest 共用同一套判定，
避免浏览器/接口脚本与汇总报告各算一套口径。
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any, Iterable
from urllib.parse import urlsplit

STAGES = ("病史采集", "检查选择", "鉴别诊断", "诊断", "治疗")
FIRST_VISIBLE_MS = 5000
COMPLETE_MS = 60000
UNRECORDED_MODEL = "未记录（当前回执不含型号或推理档字段）"

_WAITING_PATTERNS = (
    re.compile(r"^(?:患者)?(?:正在|请稍候|请稍等|稍等|等待)"),
    re.compile(r"^(?:正在)?(?:组织|生成|思考|处理)(?:回答|回复|中)?[.…。]*$"),
    re.compile(r"^[.…·]{3,}$"),
)
_SECRET_PATTERNS = (
    re.compile(r"(?i)authorization\s*[:=]\s*(?:bearer\s+)?[^\s,;]+"),
    re.compile(r"(?i)\bbearer\s+[a-z0-9._~+/=-]+"),
    re.compile(r"(?i)(?:api[_-]?key|token|secret)\s*[:=]\s*[^\s,;]+"),
)


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_canonical(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def redact_text(text: Any, limit: int = 300) -> str:
    value = "" if text is None else str(text)
    for pattern in _SECRET_PATTERNS:
        value = pattern.sub("<redacted>", value)
    return value[:limit]


def base_url_origin(value: str) -> str:
    """Report only scheme://host:port; never userinfo, query or fragment."""
    try:
        parts = urlsplit(value)
    except ValueError:
        return "未记录"
    if not parts.scheme or not parts.hostname:
        return "未记录"
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme}://{parts.hostname}{port}"


def is_waiting_text(text: Any) -> bool:
    """Whether a DOM/接口文本只是等待提示，不能算作患者正文。"""
    value = "" if text is None else str(text).strip()
    if not value:
        return True
    return any(pattern.search(value) for pattern in _WAITING_PATTERNS)


def score_direction(score: float | int | None, max_score: float | int | None) -> str:
    score = float(score or 0)
    maximum = float(max_score or 0)
    if maximum <= 0:
        return "miss"
    if score >= maximum:
        return "hit"
    if score > 0:
        return "partial"
    return "miss"


def direction_from_item(item: dict[str, Any]) -> str:
    return score_direction(item.get("score"), item.get("max_score"))


def _feedback_items(run: dict[str, Any]) -> list[dict[str, Any]]:
    feedback = run.get("feedback") or {}
    teacher = feedback.get("teacher") or {}
    original = teacher.get("original") or {}
    if isinstance(original.get("items"), list):
        return original["items"]
    if isinstance(teacher.get("editable_items"), list):
        return teacher["editable_items"]
    student = feedback.get("student") or {}
    return student.get("items") or []


def feedback_directions(run: dict[str, Any]) -> list[dict[str, Any]]:
    """Per stage: missed score items and the actual improvement text (if readable)."""
    score_items = run.get("score_items") or []
    items = _feedback_items(run)
    directions: list[dict[str, Any]] = []
    for stage in STAGES:
        missed = [item.get("item_id") for item in score_items
                  if item.get("stage") == stage and direction_from_item(item) != "hit"]
        stage_items = [item for item in items if item.get("stage") == stage]
        directions.append({
            "stage": stage,
            "missed_item_ids": missed,
            "direction": "补缺" if missed else "保持",
            "feedback_available": bool(stage_items),
            "improvement": "；".join(str(item.get("improvement", "")) for item in stage_items),
            "comment": " ".join(str(item.get("comment", "")) for item in stage_items),
            "evidence_event_ids": list(dict.fromkeys(
                event_id for item in stage_items for event_id in (item.get("evidence_event_ids") or [])
            )),
        })
    return directions


def _case_runs(case: dict[str, Any], runs_per_case: int) -> tuple[list[dict], list[dict]]:
    runs = case.get("runs") or []
    first_attempts: list[dict] = []
    retries: list[dict] = []
    for position, run in enumerate(runs, start=1):
        retry_of = run.get("retry_of")
        attempt_index = run.get("attempt_index")
        if attempt_index is None:
            attempt_index = position
        if retry_of:
            retries.append(run)
        elif 1 <= int(attempt_index) <= runs_per_case:
            first_attempts.append(run)
        else:
            retries.append(run)
    first_attempts.sort(key=lambda run: int(run.get("attempt_index") or 0))
    return first_attempts, retries


def summarize_o9_case(case: dict[str, Any], runs_per_case: int = 3,
                      require_feedback_source: str = "nexent") -> dict[str, Any]:
    first_attempts, retries = _case_runs(case, runs_per_case)
    completed = [run for run in first_attempts if run.get("status") == "complete"]
    failed = [run for run in first_attempts if run.get("status") != "complete"]
    all_items: list[str] = []
    for run in completed:
        for item in run.get("score_items") or []:
            item_id = str(item.get("item_id"))
            if item_id not in all_items:
                all_items.append(item_id)

    item_rows: list[dict[str, Any]] = []
    for item_id in all_items:
        values: dict[str, Any] = {}
        directions: list[str] = []
        stage = None
        for run in completed:
            found = next((item for item in run.get("score_items") or []
                          if item.get("item_id") == item_id), None)
            if found is None:
                values[str(run.get("run_id"))] = {"missing": True}
                directions.append("missing")
                continue
            stage = stage or found.get("stage")
            value = {
                "score": found.get("score"),
                "max_score": found.get("max_score"),
                "direction": direction_from_item(found),
                "evidence_event_ids": found.get("evidence_event_ids") or [],
                "evidence_seqs": found.get("evidence_seqs") or [],
                "session_id": run.get("session_id"),
                "run_index": run.get("attempt_index"),
            }
            values[str(run.get("run_id"))] = value
            directions.append(value["direction"])
        consistent = len(completed) == runs_per_case and len(set(directions)) == 1
        item_rows.append({
            "item_id": item_id,
            "stage": stage,
            "runs": values,
            "directions": directions,
            "consistent": consistent,
            "differences": [
                {"run_id": run_id, **value}
                for run_id, value in values.items()
                if len(set(directions)) > 1
            ],
        })

    feedback_runs = []
    for run in completed:
        feedback_runs.append({
            "run_id": run.get("run_id"),
            "session_id": run.get("session_id"),
            "source": ((run.get("feedback") or {}).get("student") or {}).get("source"),
            "review_status": ((run.get("feedback") or {}).get("student") or {}).get("review_status"),
            "directions": feedback_directions(run),
        })
    feedback_source_ok = bool(feedback_runs) and all(
        row["source"] == require_feedback_source for row in feedback_runs
    )
    feedback_content_ok = bool(feedback_runs) and all(
        all(direction["feedback_available"] for direction in run["directions"])
        for run in feedback_runs
    )

    if len(completed) != runs_per_case:
        status = "incomplete"
    elif not all(row["consistent"] for row in item_rows):
        status = "inconsistent"
    elif not feedback_source_ok:
        status = "feedback_source_mismatch"
    elif not feedback_content_ok:
        status = "feedback_content_missing"
    else:
        status = "consistent"

    return {
        "public_id": case.get("public_id"),
        "case_id": case.get("case_id"),
        "case_version_plan": case.get("case_version"),
        "case_versions_seen": sorted({
            run.get("case_version") for run in first_attempts if run.get("case_version") is not None
        }),
        "runs_required": runs_per_case,
        "completed_runs": len(completed),
        "failed_runs": len(failed),
        "retries": [
            {"run_id": run.get("run_id"), "attempt_index": run.get("attempt_index"),
             "retry_of": run.get("retry_of"), "status": run.get("status"),
             "session_id": run.get("session_id"), "failure": run.get("failure")}
            for run in retries
        ],
        "items": item_rows,
        "feedback_runs": feedback_runs,
        "feedback_source_ok": feedback_source_ok,
        "feedback_content_ok": feedback_content_ok,
        "status": status,
    }


def summarize_o9_cases(cases: Iterable[dict[str, Any]], runs_per_case: int = 3,
                       require_feedback_source: str = "nexent") -> dict[str, Any]:
    summaries = [summarize_o9_case(case, runs_per_case, require_feedback_source)
                 for case in cases]
    total_runs = sum(row["completed_runs"] for row in summaries)
    failed_runs = sum(row["failed_runs"] for row in summaries)
    retry_count = sum(len(row["retries"]) for row in summaries)
    passed = bool(summaries) and all(row["status"] == "consistent" for row in summaries)
    return {
        "kind": "o9-three-independent-runs-summary",
        "runs_per_case": runs_per_case,
        "require_feedback_source": require_feedback_source,
        "cases": summaries,
        "totals": {
            "cases": len(summaries),
            "cases_consistent": sum(row["status"] == "consistent" for row in summaries),
            "runs_required": runs_per_case * len(summaries),
            "runs_completed": total_runs,
            "runs_failed": failed_runs,
            "retries": retry_count,
        },
        "pass": passed,
        "criteria": "5 例各 3 次首次尝试完成、每个评分项方向一致、反馈来源为要求的真实平台；失败与重试不并入成功分母。",
        "model_id": UNRECORDED_MODEL,
        "reasoning_effort": UNRECORDED_MODEL,
    }


def merge_o9_reports(reports: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge separate invocation reports (including retry runs) by public_id.

    The same run_id is kept once; an unexpected duplicate is retained in ``duplicates``
    on the merged case instead of silently replacing the first record.
    """
    merged: dict[str, dict[str, Any]] = {}
    for report in reports:
        for case in report.get("cases") or []:
            public_id = case.get("public_id")
            target = merged.setdefault(public_id, {
                "public_id": public_id,
                "case_id": case.get("case_id"),
                "case_version": case.get("case_version"),
                "runs": [],
                "duplicates": [],
                "source_reports": [],
            })
            target["source_reports"].append(report.get("report_id"))
            if target.get("case_version") != case.get("case_version"):
                target.setdefault("version_conflict", []).append({
                    "report_id": report.get("report_id"),
                    "case_version": case.get("case_version"),
                })
            seen = {(run.get("run_id"), run.get("retry_of")) for run in target["runs"]}
            for run in case.get("runs") or []:
                key = (run.get("run_id"), run.get("retry_of"))
                if key in seen:
                    target["duplicates"].append({"run_id": run.get("run_id"),
                                                 "retry_of": run.get("retry_of")})
                    continue
                seen.add(key)
                target["runs"].append(run)
    return [merged[key] for key in sorted(merged)]


def _duration(row: dict[str, Any], key: str) -> float | None:
    value = (row.get("durations_ms") or {}).get(key)
    if not typeof_number(value) or not math.isfinite(value) or value < 0:
        return None
    return float(value)


def _extract_attempt_controls(row: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Normalize Nexent model_attempt_control events and relative ms timestamps into fixed fields."""
    adapter = row.get("adapter_trace")
    trace: dict[str, Any] = {}
    if isinstance(adapter, dict):
        inner = adapter.get("trace") or adapter.get("turn_trace")
        trace = inner if isinstance(inner, dict) else adapter

    raw_controls = trace.get("attempt_controls")
    controls: list[dict[str, Any]] = []
    if isinstance(raw_controls, list):
        for idx, item in enumerate(raw_controls, 1):
            if not isinstance(item, dict):
                continue
            phase = str(item.get("phase") or "unknown").strip().lower()
            if phase not in {"begin", "rollback", "commit"}:
                phase = "unknown"
            at_val = item.get("at_ms")
            at_ms = int(at_val) if isinstance(at_val, (int, float)) and not isinstance(at_val, bool) else None
            step_val = item.get("step")
            step = int(step_val) if isinstance(step_val, int) and not isinstance(step_val, bool) else None
            aid = item.get("attempt_id")
            attempt_id = aid if (isinstance(aid, int) and not isinstance(aid, bool)) or isinstance(aid, str) else None
            index_val = item.get("index")
            index = int(index_val) if isinstance(index_val, int) and not isinstance(index_val, bool) else idx
            controls.append({
                "index": index,
                "phase": phase,
                "attempt_id": attempt_id,
                "step": step,
                "at_ms": at_ms,
            })

    if controls:
        begin_count = sum(1 for c in controls if c["phase"] == "begin")
        rollback_count = sum(1 for c in controls if c["phase"] == "rollback")
        commit_count = sum(1 for c in controls if c["phase"] == "commit")
        unknown_count = sum(1 for c in controls if c["phase"] == "unknown")
        total = len(controls)
    else:
        ev_types = trace.get("event_types") if isinstance(trace.get("event_types"), dict) else {}
        raw_total = ev_types.get("model_attempt_control", 0)
        total = int(raw_total) if isinstance(raw_total, int) and not isinstance(raw_total, bool) else 0
        begin_count = 0
        rollback_count = 0
        commit_count = 0
        unknown_count = total

    begins = [c["at_ms"] for c in controls if c["phase"] == "begin" and c["at_ms"] is not None]
    rollbacks = [c["at_ms"] for c in controls if c["phase"] == "rollback" and c["at_ms"] is not None]
    commits = [c["at_ms"] for c in controls if c["phase"] == "commit" and c["at_ms"] is not None]
    summary = {
        "total": total,
        "begin": begin_count,
        "rollback": rollback_count,
        "commit": commit_count,
        "unknown": unknown_count,
        "first_begin_ms": begins[0] if begins else None,
        "last_rollback_ms": rollbacks[-1] if rollbacks else None,
        "commit_ms": commits[-1] if commits else None,
    }
    return controls, summary


def normalize_o10_row(row: dict[str, Any], thresholds: dict[str, Any] | None = None) -> dict[str, Any]:
    thresholds = thresholds or {}
    attempt_controls, attempt_summary = _extract_attempt_controls(row)
    first_threshold = float(thresholds.get("first_visible_ms", FIRST_VISIBLE_MS))
    complete_threshold = float(thresholds.get("complete_response_ms", COMPLETE_MS))
    visible = row.get("visible_answer")
    posted = row.get("posted_answer")
    saved = row.get("saved_answer")
    expected = row.get("expected")
    error = row.get("error")
    replayed = bool(row.get("replayed"))
    retry_of = row.get("retry_of")
    attempt_index = row.get("attempt_index", 1)
    waiting = is_waiting_text(visible) if visible else False
    visible_valid = not error and bool(visible) and not waiting and posted is not None and visible == posted
    saved_count = row.get("saved_event_count")
    saved_valid = (bool(saved) and posted is not None and saved == posted
                   and type(saved_count) is int and saved_count == 1)
    correct = expected is None or visible == expected
    first_ms = _duration(row, "click_to_first_visible_ms")
    complete_ms = _duration(row, "click_to_complete_visible_ms")
    within5 = first_ms is not None and first_ms <= first_threshold
    saved_ms = _duration(row, "click_to_saved_verified_ms")
    within60 = (complete_ms is not None and saved_ms is not None
                and complete_ms <= saved_ms <= complete_threshold
                and (first_ms is None or first_ms <= complete_ms))
    counted = retry_of in (None, "") and not replayed and attempt_index == 1
    reasons: list[str] = []
    if replayed:
        reasons.append("same_session_replay")
    if retry_of or attempt_index != 1:
        reasons.append("retry")
    if error:
        reasons.append("request_error")
    if waiting:
        reasons.append("waiting_text_not_body")
    if not visible_valid:
        reasons.append("visible_not_posted_answer")
    if not saved_valid:
        reasons.append("saved_event_mismatch")
    if expected is not None and visible != expected:
        reasons.append("wrong_expected_answer")
    if first_ms is None:
        reasons.append("missing_first_visible_ms")
    if complete_ms is None:
        reasons.append("missing_complete_ms")
    if saved_ms is None:
        reasons.append("missing_saved_verified_ms")
    if complete_ms is not None and ((first_ms is not None and first_ms > complete_ms)
                                    or (saved_ms is not None and saved_ms < complete_ms)):
        reasons.append("invalid_timing_order")
    if max(complete_ms or 0, saved_ms or 0) > complete_threshold:
        reasons.append("complete_or_saved_over_deadline")
    if first_ms is not None and not within5:
        reasons.append("first_visible_over_deadline")
    return {
        **row,
        "error": redact_text(error) if error else error,
        "first_threshold_ms": first_threshold,
        "complete_threshold_ms": complete_threshold,
        "waiting_text_detected": waiting,
        "waiting_texts": row.get("waiting_texts") or [],
        "visible_valid": visible_valid,
        "saved_valid": saved_valid,
        "correct": correct,
        "within_5s": within5,
        "within_60s": within60,
        "counted_first_attempt": counted,
        "first_correct_and_within_5s": counted and correct and visible_valid and saved_valid and within5,
        "model_attempt_controls": attempt_controls,
        "model_attempt_summary": attempt_summary,
        "invalid_reasons": reasons,
    }


def percentile(values: Iterable[float | int | None], rank: float) -> float | None:
    numbers = sorted(float(value) for value in values if isinstance(value, (int, float)))
    if not numbers:
        return None
    index = max(1, math.ceil(rank / 100 * len(numbers)))
    return round(numbers[index - 1], 2)


def _rate(numerator: int, denominator: int) -> dict[str, Any]:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "rate": round(numerator / denominator, 4) if denominator else None,
    }


def summarize_o10_rows(rows: Iterable[dict[str, Any]], thresholds: dict[str, Any] | None = None,
                       batch: str | None = None, historical: dict[str, Any] | None = None) -> dict[str, Any]:
    normalized = [normalize_o10_row(row, thresholds) for row in rows]
    first = [row for row in normalized if row["counted_first_attempt"]]
    retries = [row for row in normalized if "retry" in row["invalid_reasons"]]
    replays = [row for row in normalized if row.get("replayed")]
    failures = [row for row in first if row["invalid_reasons"]]
    first_visible = _rate(sum(1 for row in first if row["within_5s"] and row["visible_valid"]), len(first))
    correct_within = _rate(sum(1 for row in first if row["first_correct_and_within_5s"]), len(first))
    complete = _rate(sum(1 for row in first if row["within_60s"] and row["visible_valid"] and row["saved_valid"]), len(first))
    correct_complete = _rate(sum(1 for row in first if row["correct"] and row["within_60s"]
                                 and row["visible_valid"] and row["saved_valid"]), len(first))
    first_values = [row.get("durations_ms", {}).get("click_to_first_visible_ms") for row in first]
    complete_values = [row.get("durations_ms", {}).get("click_to_complete_visible_ms") for row in first]

    def group(key: str) -> list[dict[str, Any]]:
        result = []
        for value in sorted({str(row.get(key)) for row in first}):
            subset = [row for row in first if str(row.get(key)) == value]
            result.append({
                key: value,
                "first_attempts": len(subset),
                "first_visible_within_5s": sum(1 for row in subset if row["within_5s"] and row["visible_valid"]),
                "first_correct_and_within_5s": sum(1 for row in subset if row["first_correct_and_within_5s"]),
                "complete_within_60s": sum(1 for row in subset if row["within_60s"] and row["visible_valid"] and row["saved_valid"]),
                "failures": [row.get("request_id") for row in subset if row["invalid_reasons"]],
            })
        return result

    return {
        "kind": "o10-latency-summary",
        "batch": batch,
        "thresholds": thresholds or {},
        "model_id": UNRECORDED_MODEL,
        "reasoning_effort": UNRECORDED_MODEL,
        "denominator": {
            "first_attempts": len(first),
            "first_attempts_with_first_visible_ms": sum(
                1 for row in first if typeof_number(row.get("durations_ms", {}).get("click_to_first_visible_ms"))
            ),
            "first_attempts_with_complete_ms": sum(
                1 for row in first if typeof_number(row.get("durations_ms", {}).get("click_to_complete_visible_ms"))
            ),
        },
        "first_visible_within_5s": first_visible,
        "first_correct_and_within_5s": correct_within,
        "complete_and_saved_within_60s": complete,
        "first_correct_and_complete_within_60s": correct_complete,
        "p50_ms": {
            "click_to_first_visible": percentile(first_values, 50),
            "click_to_complete_visible": percentile(complete_values, 50),
        },
        "p95_ms": {
            "click_to_first_visible": percentile(first_values, 95),
            "click_to_complete_visible": percentile(complete_values, 95),
        },
        "failures": failures,
        "retries": retries,
        "replays": replays,
        "by_case": group("case"),
        "by_question": group("question"),
        "rows": normalized,
        "historical_baselines": historical or {},
        "historical_included_in_current_denominator": False,
        "o10a_pass": len(first) > 0 and first_visible["numerator"] == len(first),
        "o10b_pass": len(first) > 0 and complete["numerator"] == len(first),
        "all_visible_answers_correct": len(first) > 0 and all(
            row["correct"] and row["visible_valid"] and row["saved_valid"] for row in first
        ),
        "all_first_correct_and_within_5s": len(first) > 0 and correct_within["numerator"] == len(first),
        "pass": len(first) > 0 and first_visible["numerator"] == len(first)
                and complete["numerator"] == len(first) and correct_within["numerator"] == len(first),
    }


def typeof_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def render_o9_markdown(summary: dict[str, Any]) -> str:
    lines = [
        "# O9 三次独立运行汇总",
        "",
        f"- 正式批次通过：{summary.get('formal_o9_pass', '未核验')}；"
        f"证据问题：{', '.join(summary.get('formal_errors', [])) or '无'}",
        f"- 判定：{'通过（仅表示三次方向一致）' if summary['pass'] else '未通过/未完成'}",
        f"- 病例数：{summary['totals']['cases']}；完成首次尝试：{summary['totals']['runs_completed']}/"
        f"{summary['totals']['runs_required']}；失败：{summary['totals']['runs_failed']}；重试：{summary['totals']['retries']}",
        f"- 型号：{summary['model_id']}",
        f"- 推理档：{summary['reasoning_effort']}",
        "",
        "| 病例 | 状态 | 完成/要求 | 失败 | 重试 | 不一致评分项 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for case in summary["cases"]:
        inconsistent = [item["item_id"] for item in case["items"] if not item["consistent"]]
        lines.append(
            f"| {case['public_id']} | {case['status']} | {case['completed_runs']}/{case['runs_required']} | "
            f"{case['failed_runs']} | {len(case['retries'])} | {'、'.join(inconsistent) or '—'} |"
        )
    for case in summary["cases"]:
        inconsistent = [item for item in case["items"] if not item["consistent"]]
        if not inconsistent:
            continue
        lines.extend(["", f"### {case['public_id']} 方向差异", ""])
        run_ids = list(inconsistent[0]["runs"].keys())
        lines.append("| 评分项 | " + " | ".join(run_ids) + " |")
        lines.append("| --- | " + " | ".join("---" for _ in run_ids) + " |")
        for item in inconsistent:
            cells = []
            for run_id in run_ids:
                value = item["runs"].get(run_id) or {"missing": True}
                if value.get("missing"):
                    cells.append("缺失")
                else:
                    cells.append(f"{value['direction']} {value['score']}/{value['max_score']} "
                                 f"@{value.get('session_id')}")
            lines.append(f"| {item['item_id']} | " + " | ".join(cells) + " |")
    lines.extend(["", "每个不一致评分项的轮次、会话、分值和证据事件见 JSON 的 `cases[].items[].runs`。"])
    return "\n".join(lines) + "\n"


def render_o10_markdown(summary: dict[str, Any]) -> str:
    first = summary["first_visible_within_5s"]
    correct = summary["first_correct_and_within_5s"]
    complete = summary["complete_and_saved_within_60s"]
    lines = [
        "# O10 真实学生页面计时汇总",
        "",
        f"- 批次：{summary.get('batch') or '未记录'}；历史基线不并入本轮分母。",
        f"- 首次尝试分母：{summary['denominator']['first_attempts']}；失败：{len(summary['failures'])}；"
        f"重试：{len(summary['retries'])}；同会话重放：{len(summary['replays'])}",
        f"- 首正文 ≤5 秒：{first['numerator']}/{first['denominator']}",
        f"- 首次正确且 ≤5 秒：{correct['numerator']}/{correct['denominator']}",
        f"- 完整可见且保存核对 ≤60 秒：{complete['numerator']}/{complete['denominator']}",
        f"- 首次正确且完整/保存 ≤60 秒：{summary['first_correct_and_complete_within_60s']['numerator']}/"
        f"{summary['first_correct_and_complete_within_60s']['denominator']}",
        f"- P50：首正文 {summary['p50_ms']['click_to_first_visible']} ms；完整 "
        f"{summary['p50_ms']['click_to_complete_visible']} ms",
        f"- P95：首正文 {summary['p95_ms']['click_to_first_visible']} ms；完整 "
        f"{summary['p95_ms']['click_to_complete_visible']} ms",
        f"- 型号：{summary['model_id']}",
        f"- 推理档：{summary['reasoning_effort']}",
        "",
        "| 病例 | 首次尝试 | 首正文≤5s | 首次正确且≤5s | 完整且保存≤60s | 失败 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in summary["by_case"]:
        lines.append(
            f"| {row['case']} | {row['first_attempts']} | {row['first_visible_within_5s']} | "
            f"{row['first_correct_and_within_5s']} | {row['complete_within_60s']} | "
            f"{len(row['failures'])} |"
        )
    problems = [row for row in summary["rows"] if row["invalid_reasons"]]
    if problems:
        lines.extend(["", "## 异常/失败行", "",
                      "| 文件 | 病例 | 问句 | 请求号 | 事件号 | 原因 |",
                      "| --- | --- | --- | --- | --- | --- |"])
        for row in problems:
            lines.append(
                f"| {row.get('file', '未记录')} | {row.get('case', '')} | {row.get('question', '')} | "
                f"{row.get('request_id', '')} | {row.get('event_id', '')} | "
                f"{'、'.join(row['invalid_reasons'])} |"
            )
    lines.extend(["", "每个汇总数可沿 `rows[].file/run/batch/case/question/request_id/event_id` 回到原轮次和原事件。"])
    return "\n".join(lines) + "\n"
