"""O9/O10 复核工具的冻结计划、方向差异、分母和易误算回归。"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from app.case_store import CaseStore
from scripts.o9_o10_reporting import (
    STAGES,
    is_waiting_text,
    merge_o9_reports,
    redact_text,
    render_o10_markdown,
    render_o9_markdown,
    summarize_o10_rows,
    summarize_o9_cases,
)
from scripts.o9_three_runs import StageFailure, _preflight, _run_case, _summarize

ROOT = Path(__file__).parents[1]


def test_teacher_preflight_checks_original_before_any_training():
    from scripts.o9_three_runs import check_teacher_access
    from unittest.mock import Mock
    api = Mock()
    rows = [{"stage": s, "comment": "原稿"} for s in STAGES]
    api.call.return_value = {"session_id": "sample", "original": {"source": "nexent", "items": rows}}
    assert check_teacher_access(api, "u&1", "sample", "nexent") == {"teacher_original_readable": True}
    api.call.assert_called_once_with("GET", "/api/teacher/feedback/sample?owner_id=u%261", stage="preflight")
    for invalid in (rows[:-1], rows[:-1] + rows[:1], rows[:-1] + [dict(rows[-1], comment=" ")]):
        api.call.return_value["original"]["items"] = invalid
        with pytest.raises(StageFailure):
            check_teacher_access(api, "u", "sample", "nexent")
    with pytest.raises(StageFailure):
        check_teacher_access(None, "u", "sample", "nexent")


O9_PLAN = ROOT / "evaluation" / "o9_three_runs_plan_20261209.json"
O10_PLAN = ROOT / "evaluation" / "o10_latency_plan_20261209.json"


def _run(run_id: str, attempt: int, *, status: str = "complete", items: list[dict] | None = None,
         session: str = "session-1", source: str = "nexent", retry_of: str | None = None,
         feedback_items: list[dict] | None = None, failure: dict | None = None) -> dict:
    return {
        "run_id": run_id,
        "attempt_index": attempt,
        "retry_of": retry_of,
        "status": status,
        "session_id": session,
        "case_version": 2,
        "score_items": items or [],
        "feedback": {
            "student": {"source": source, "review_status": "pending_teacher_review", "items": []},
            "teacher": {"available": bool(feedback_items),
                        "editable_items": feedback_items or []},
        },
        "failure": failure,
    }


def _item(item_id: str, score: float, maximum: float, stage: str = "病史采集",
          evidence: list[str] | None = None) -> dict:
    return {"item_id": item_id, "stage": stage, "score": score, "max_score": maximum,
            "evidence_event_ids": evidence or ["event-1"], "evidence_seqs": [1]}


def test_o9_plan_freezes_five_current_versions_and_complete_action_sequences():
    plan = json.loads(O9_PLAN.read_text(encoding="utf-8"))
    assert plan["runs_per_case"] == 3
    assert plan["required_server_mode"] == "nexent"
    assert len(plan["cases"]) == 5
    store = CaseStore(ROOT / "cases")
    seen = set()
    for case in plan["cases"]:
        current = store.resolve_for_student(case["public_id"], include_unpublished=True)
        assert (current.case_id, current.version) == (case["case_id"], case["case_version"])
        labels = [action["label"] for action in case["actions"]]
        assert len(labels) == len(set(labels)), case["public_id"]
        types = {action["type"] for action in case["actions"]}
        assert {"ask", "order_exam", "wait", "update_notes", "differential",
                "submit_diagnosis", "execute_treatment"} <= types
        assert {item.stage for item in current.rubric} == {"病史采集", "检查选择", "鉴别诊断", "诊断", "治疗"}
        seen.add(case["public_id"])
    assert seen == {f"CASE-{n:03}" for n in range(1, 6)}
    text = O9_PLAN.read_text(encoding="utf-8")
    assert "Bearer " not in text and "api_key" not in text and "Authorization" not in text


def test_o9_plan_has_no_duplicate_evidence_labels_and_ddx_candidates_resolve():
    plan = json.loads(O9_PLAN.read_text(encoding="utf-8"))
    for case in plan["cases"]:
        labels = {action["label"] for action in case["actions"]}
        for action in case["actions"]:
            if action["type"] == "differential":
                for candidate in action["candidates"]:
                    assert candidate["evidence_actions"]
                    assert set(candidate["evidence_actions"]) <= labels


def test_o9_summary_flags_per_item_direction_differences_with_event_trace():
    case = {
        "public_id": "CASE-001", "case_id": "STEMI-001", "case_version": 3,
        "runs": [
            _run("CASE-001#attempt-1", 1,
                 items=[_item("f1", 1, 1, evidence=["e1"]), _item("f2", 0, 1, evidence=["e2"])],
                 session="s1"),
            _run("CASE-001#attempt-2", 2,
                 items=[_item("f1", 1, 1, evidence=["e3"]), _item("f2", 1, 1, evidence=["e4"])],
                 session="s2"),
            _run("CASE-001#attempt-3", 3,
                 items=[_item("f1", 1, 1, evidence=["e5"]), _item("f2", 1, 1, evidence=["e6"])],
                 session="s3"),
        ],
    }
    summary = summarize_o9_cases([case])
    assert summary["cases"][0]["status"] == "inconsistent"
    items = {row["item_id"]: row for row in summary["cases"][0]["items"]}
    assert items["f1"]["consistent"] is True
    assert items["f2"]["consistent"] is False
    assert len(items["f2"]["differences"]) == 3
    assert items["f2"]["runs"]["CASE-001#attempt-1"]["session_id"] == "s1"
    assert items["f2"]["runs"]["CASE-001#attempt-1"]["evidence_seqs"] == [1]
    assert summary["pass"] is False
    assert summary["totals"]["runs_completed"] == 3
    report = render_o9_markdown(summary)
    assert "方向差异" in report and "f2" in report and "s1" in report


def test_o9_summary_keeps_failed_first_attempt_and_retry_separate():
    case = {
        "public_id": "CASE-002", "case_id": "APPY-001", "case_version": 2,
        "runs": [
            _run("CASE-002#attempt-1", 1, status="failed",
                 failure={"stage": "ask", "message": "timeout"}),
            _run("CASE-002#attempt-2", 2, items=[_item("f1", 1, 1)]),
            _run("CASE-002#attempt-3", 3, items=[_item("f1", 1, 1)]),
            _run("CASE-002#attempt-4", 4, items=[_item("f1", 1, 1)],
                 retry_of="CASE-002#attempt-1"),
        ],
    }
    summary = summarize_o9_cases([case])
    row = summary["cases"][0]
    assert row["status"] == "incomplete"
    assert row["failed_runs"] == 1
    assert row["completed_runs"] == 2
    assert len(row["retries"]) == 1
    assert row["retries"][0]["retry_of"] == "CASE-002#attempt-1"
    assert summary["pass"] is False


def _feedback_all() -> list[dict]:
    return [{"stage": stage, "comment": "按记录复核。", "improvement": "保持当前做法。",
             "evidence_event_ids": ["event-1"]} for stage in STAGES]


def test_o9_summary_passes_consistent_item_directions_and_readable_feedback():
    case = {
        "public_id": "CASE-001", "case_id": "STEMI-001", "case_version": 3,
        "runs": [
            _run(f"CASE-001#attempt-{n}", n,
                 items=[_item("f1", 1, 1)], feedback_items=_feedback_all())
            for n in (1, 2, 3)
        ],
    }
    summary = summarize_o9_cases([case])
    assert summary["cases"][0]["status"] == "consistent"
    assert summary["cases"][0]["feedback_content_ok"] is True
    assert summary["pass"] is True


def test_o9_summary_requires_feedback_content_not_just_pending_source():
    case = {
        "public_id": "CASE-001", "case_id": "STEMI-001", "case_version": 3,
        "runs": [
            _run(f"CASE-001#attempt-{n}", n, items=[_item("f1", 1, 1)]) for n in (1, 2, 3)
        ],
    }
    summary = summarize_o9_cases([case])
    assert summary["cases"][0]["status"] == "feedback_content_missing"
    assert summary["cases"][0]["feedback_content_ok"] is False
    assert summary["pass"] is False


def test_o9_summary_requires_real_feedback_source():
    case = {
        "public_id": "CASE-003", "case_id": "STROKE-001", "case_version": 2,
        "runs": [
            _run("CASE-003#attempt-1", 1, items=[_item("f1", 1, 1)], source="local_rules"),
            _run("CASE-003#attempt-2", 2, items=[_item("f1", 1, 1)], source="local_rules"),
            _run("CASE-003#attempt-3", 3, items=[_item("f1", 1, 1)], source="local_rules"),
        ],
    }
    summary = summarize_o9_cases([case])
    assert summary["cases"][0]["status"] == "feedback_source_mismatch"
    assert summary["pass"] is False


def test_merge_o9_reports_preserves_duplicate_and_version_conflict():
    base = {
        "report_id": "r1",
        "cases": [{"public_id": "CASE-001", "case_id": "STEMI-001", "case_version": 3,
                   "runs": [_run("CASE-001#attempt-1", 1, items=[_item("f1", 1, 1)])]}],
    }
    duplicate = copy.deepcopy(base)
    duplicate["report_id"] = "r2"
    merged = merge_o9_reports([base, duplicate])
    assert len(merged) == 1
    assert len(merged[0]["runs"]) == 1
    assert merged[0]["duplicates"]


def _latency_row(question: str, first_ms: float | None, complete_ms: float | None, *,
                 visible: str = "答案", posted: str = "答案", saved: str = "答案",
                 expected: str = "答案", replayed: bool = False, retry_of: str | None = None,
                 request_id: str = "req-1", event_id: str = "event-1",
                 error: str | None = None, case: str = "CASE-001") -> dict:
    return {
        "case": case, "question": question, "request_id": request_id, "event_id": event_id,
        "session_id": "session-1", "visible_answer": visible, "posted_answer": posted,
        "saved_answer": saved, "saved_event_count": 1 if saved == posted else 0,
        "expected": expected, "replayed": replayed, "retry_of": retry_of,
        "attempt_index": 1, "error": error,
        "durations_ms": {"click_to_first_visible_ms": first_ms,
                         "click_to_complete_visible_ms": complete_ms,
                         "click_to_saved_verified_ms": complete_ms},
    }


def test_o10_same_session_replay_is_not_a_second_sample():
    rows = [
        _latency_row("有高血压吗？", 2000, 3000, request_id="req-1", event_id="e1"),
        _latency_row("有高血压吗？", 1000, 1000, request_id="req-1", event_id="e1", replayed=True),
    ]
    summary = summarize_o10_rows(rows, {"first_visible_ms": 5000, "complete_response_ms": 60000})
    assert summary["denominator"]["first_attempts"] == 1
    assert summary["first_visible_within_5s"]["numerator"] == 1
    assert len(summary["replays"]) == 1
    assert summary["replays"][0]["replayed"] is True


def test_o10_retry_does_not_erase_first_failure():
    rows = [
        _latency_row("当时在干什么？", None, None, visible="", posted="", saved="", expected="",
                     request_id="req-fail", error="request timeout"),
        _latency_row("当时在干什么？", 1800, 2500, request_id="req-retry", event_id="e2",
                     retry_of="req-fail"),
    ]
    summary = summarize_o10_rows(rows, {"first_visible_ms": 5000, "complete_response_ms": 60000})
    assert summary["denominator"]["first_attempts"] == 1
    assert summary["first_visible_within_5s"]["numerator"] == 0
    assert summary["first_correct_and_within_5s"]["numerator"] == 0
    assert len(summary["failures"]) == 1
    assert len(summary["retries"]) == 1
    assert summary["retries"][0]["request_id"] == "req-retry"


def test_o10_waiting_text_is_not_patient_body_and_counts_as_failure():
    rows = [
        _latency_row("有高血压吗？", 1200, 2500, request_id="req-good", event_id="e1"),
        _latency_row("有糖尿病吗？", 400, 900, visible="患者正在组织回答，请稍候…",
                     posted="有糖尿病5年。", saved="", expected="有糖尿病5年。",
                     request_id="req-wait", event_id="e2"),
    ]
    summary = summarize_o10_rows(rows, {"first_visible_ms": 5000, "complete_response_ms": 60000})
    assert is_waiting_text("患者正在组织回答，请稍候…") is True
    assert is_waiting_text("有糖尿病5年。") is False
    assert summary["denominator"]["first_attempts"] == 2
    assert summary["first_visible_within_5s"]["numerator"] == 1
    waiting = next(row for row in summary["rows"] if row["request_id"] == "req-wait")
    assert waiting["waiting_text_detected"] is True
    assert "waiting_text_not_body" in waiting["invalid_reasons"]
    assert len(summary["failures"]) == 1
    report = render_o10_markdown(summary)
    assert "异常/失败行" in report and "req-wait" in report


def test_o10_visible_answer_must_match_saved_event():
    rows = [
        _latency_row("有高血压吗？", 2000, 3000, visible="有高血压10年。",
                     posted="有高血压10年。", saved="有高血压10年。",
                     expected="有高血压10年。", request_id="req-ok", event_id="e1"),
        _latency_row("有糖尿病吗？", 2100, 3200, visible="有糖尿病5年。",
                     posted="有糖尿病5年。", saved="有糖尿病3年。",
                     expected="有糖尿病5年。", request_id="req-bad", event_id="e2"),
    ]
    summary = summarize_o10_rows(rows, {"first_visible_ms": 5000, "complete_response_ms": 60000})
    assert summary["first_correct_and_within_5s"]["numerator"] == 1
    assert summary["complete_and_saved_within_60s"]["numerator"] == 1
    bad = next(row for row in summary["rows"] if row["request_id"] == "req-bad")
    assert bad["saved_valid"] is False
    assert "saved_event_mismatch" in bad["invalid_reasons"]
    assert len(summary["failures"]) == 1


def test_o10_percentiles_and_traceability_fields():
    rows = [
        _latency_row("q1", 1000, 2000, request_id="r1", event_id="e1"),
        _latency_row("q2", 2000, 3000, request_id="r2", event_id="e2"),
        _latency_row("q3", 3000, 4000, request_id="r3", event_id="e3"),
    ]
    summary = summarize_o10_rows(rows, {"first_visible_ms": 5000, "complete_response_ms": 60000})
    assert summary["p50_ms"]["click_to_first_visible"] == 2000
    assert summary["p95_ms"]["click_to_first_visible"] == 3000
    for row in summary["rows"]:
        assert row["request_id"] and row["event_id"] and row["session_id"]
    assert summary["o10a_pass"] is True and summary["o10b_pass"] is True


def test_o10_plan_preserves_historical_denominators_and_slow_question():
    plan = json.loads(O10_PLAN.read_text(encoding="utf-8"))
    eight = plan["batches"]["browser-eight"]
    release = plan["batches"]["release-24"]
    assert eight["historical"]["within_5s"] == 7 and eight["historical"]["total"] == 8
    assert release["historical"]["within_5s"] == 24 and release["historical"]["total"] == 24
    assert release["repetitions"] == 3
    assert len(eight["questions"]) == len(release["questions"]) == 8
    slow = eight["historical"]["slow"]
    assert slow["question"] == "当时在干什么？"
    assert any(row["question"] == slow["question"] for row in eight["questions"])
    assert plan["replay_cases"][0]["question"] == slow["question"]
    text = O10_PLAN.read_text(encoding="utf-8")
    assert "Bearer " not in text and "api_key" not in text and "Authorization" not in text


class _FakeApi:
    """No-network API double for the runner's action/evidence plumbing."""

    def __init__(self, mode: str = "nexent"):
        self.mode = mode
        self.requests: list[dict] = []
        self.seq = 0
        self.events: list[dict] = []

    def _event(self, question: str | None = None) -> dict:
        self.seq += 1
        event = {
            "event_id": f"event-{self.seq}", "seq": self.seq,
            "request_id": f"request-{self.seq}", "action": "ask" if question else "action",
            "intent": question, "result": {"answer": "合成答复。" if question else None},
        }
        self.events.append(event)
        return event

    def call(self, method: str, path: str, *, body=None, expected: int = 200,
             stage: str = "api", label: str | None = None):
        self.requests.append({"method": method, "path": path, "elapsed_ms": 1.0,
                              "status": 200, "stage": stage, "label": label})
        if path == "/health":
            return {"status": "ok", "patient_adapter": self.mode}
        if path == "/api/cases":
            return [{"public_id": f"CASE-{n:03}", "version": 3 if n == 1 else 2}
                    for n in range(1, 6)]
        if path.startswith("/api/sessions?case_id="):
            return {"session_id": "s1", "case": {"public_id": "CASE-001", "version": 3}}
        if path.endswith("/ask"):
            return {"event": self._event(body.get("question")), "timing": {"replayed": False}}
        if path.endswith("/action"):
            return {"event": self._event(), "state": {"clinical_state": "initial"},
                    "response": {"clinical_updates": []}}
        if path.endswith("/differential"):
            return {"event": self._event()}
        if path.endswith("/seal"):
            return {"session_id": "s1"}
        if path == "/api/sessions/s1":
            return {"case": {"public_id": "CASE-001", "version": 3},
                    "state": {"seal_seq": self.seq, "seal_sim_time": 30, "events": self.events}}
        if path == "/api/sessions/s1/score":
            return {"items": [{"item_id": "f_pain_character", "stage": "病史采集",
                               "score": 1, "max_score": 1, "hit": True,
                               "reason": "已找到证据", "improvement": "",
                               "evidence_event_ids": ["event-1"]}]}
        if path == "/api/sessions/s1/feedback":
            if method == "POST":
                return {"source": "nexent", "review_status": "pending_teacher_review", "items": []}
            return {"source": "nexent", "review_status": "pending_teacher_review", "items": []}
        if path.startswith("/api/teacher/feedback/s1"):
            return {"editable_items": [{"stage": "病史采集", "comment": "有依据。",
                                        "improvement": "保持当前做法。",
                                        "evidence_event_ids": ["event-1"]}]}
        raise AssertionError(path)


def test_o9_runner_executes_actions_and_traces_evidence_without_network():
    plan = json.loads(O9_PLAN.read_text(encoding="utf-8"))
    case = plan["cases"][0]
    api = _FakeApi()
    teacher_api = _FakeApi()
    run = _run_case(api, teacher_api, "demo-o9", case, 1, None, "teacher-demo-owner",
                    "plan-sha")
    assert run["status"] == "complete", run.get("failure")
    assert run["session_id"] == "s1"
    assert run["case_version"] == 3
    assert run["seal_seq"] == len(api.events)
    assert run["input_sha256"]
    assert run["score_items"][0]["direction"] == "hit"
    assert run["score_items"][0]["evidence_seqs"] == [1]
    assert run["feedback"]["student"]["source"] == "nexent"
    assert run["feedback"]["teacher"]["editable_items"][0]["stage"] == "病史采集"
    assert len(run["actions"]) == len(case["actions"])
    assert run["actions"][0]["question"] == case["actions"][0]["question"]
    assert run["actions"][0]["answer"] == "合成答复。"


def test_o9_preflight_rejects_simulator_without_explicit_override():
    plan = json.loads(O9_PLAN.read_text(encoding="utf-8"))
    with pytest.raises(StageFailure):
        _preflight(_FakeApi(mode="simulator"), plan, False)


def test_o10_summary_cli_writes_report_with_traceable_denominator(tmp_path, monkeypatch):
    import sys
    from scripts import summarize_o10_latency

    rows_path = tmp_path / "o10-rows.json"
    rows_path.write_text(json.dumps({
        "batch": "browser-eight",
        "thresholds": {"first_visible_ms": 5000, "complete_response_ms": 60000},
        "historical": {"within_5s": 7, "total": 8},
        "rows": [
            _latency_row("有高血压吗？", 2000, 3000, request_id="r1", event_id="e1"),
            _latency_row("当时在干什么？", 2500, 4000, request_id="r2", event_id="e2",
                         visible="休息时突然发作。", posted="休息时突然发作。",
                         saved="休息时突然发作。", expected="休息时突然发作。"),
        ],
    }, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "report"
    monkeypatch.setattr(sys, "argv", ["summarize_o10_latency.py", str(rows_path),
                                      "--out", str(out)])
    assert summarize_o10_latency.main() == 1
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    report = summary["reports"][0]
    assert report["observed_rows_pass"] and not report["pass"]
    assert "frozen_questions_mismatch" in report["batch_errors"]
    assert report["denominator"]["planned_first_attempts"] == 8
    assert report["denominator"]["first_attempts"] == 2
    assert report["first_visible_within_5s"]["numerator"] == 2
    assert report["historical_baselines"]["within_5s"] == 7
    assert report["historical_included_in_current_denominator"] is False
    assert (out / "report.md").exists()
    assert all(row.get("file") for row in report["rows"])


@pytest.mark.parametrize("batch", ["browser-eight", "release-24"])
def test_frozen_o10_requires_independent_sessions_and_matching_receipts(batch):
    import hashlib
    from scripts.summarize_o10_latency import _batch_errors

    plan = json.loads(O10_PLAN.read_bytes())
    digest = hashlib.sha256(O10_PLAN.read_bytes()).hexdigest()
    data = {"batch": batch, "plan_id": plan["plan_id"], "plan_sha256": digest,
            "server_mode": "nexent", "thresholds": plan["thresholds"], "passed": True}
    rows = []
    for rep in range(1, plan["batches"][batch]["repetitions"] + 1):
        for q in plan["batches"][batch]["questions"]:
            rid, eid = f"r{len(rows)}", f"e{len(rows)}"
            answer = q["expected"]
            row = _latency_row(q["question"], 1200, 1300, case=q["case"], request_id=rid,
                               visible=answer, posted=answer, saved=answer, expected=answer)
            row.update(repetition=rep, session_id=f"{rep}-{q['case']}", saved_event_ids=[eid],
                       posted_event={"event_id": eid, "answer": answer},
                       adapter_trace={"trace": {"request_id": rid, "boundaries": [
                           {"request_id": rid, "semantic": "submit_fact_selection_committed"}]}})
            rows.append(row)
    summary = summarize_o10_rows(rows)
    assert summary["pass"] and not _batch_errors(data, summary, plan, digest)
    assert "real_mode_unconfirmed" in _batch_errors(dict(data, server_mode="simulator"), summary, plan, digest)
    assert "threshold_mismatch" in _batch_errors(dict(data, thresholds={}), summary, plan, digest)
    assert "frozen_questions_mismatch" in _batch_errors(data, summarize_o10_rows(rows[:-1]), plan, digest)
    rows[-1]["session_id"] = rows[0]["session_id"]
    rows[0]["adapter_trace"]["trace"]["boundaries"] = []
    rows[1]["saved_event_ids"] = []
    rows[2]["request_id"] = rows[0]["request_id"]
    rows[3]["question"] = rows[2]["question"]
    assert set(_batch_errors(data, summarize_o10_rows(rows), plan, digest)) >= {
        "invalid_session_group", "duplicate_or_replayed_event", "frozen_questions_mismatch",
        "saved_event_unconfirmed", "trusted_commit_unconfirmed"}


def test_o10_errors_invalid_timings_and_unlabelled_retries_cannot_pass():
    row = _latency_row("q", 100, 200)
    assert not summarize_o10_rows([dict(row, error="request failed")])["pass"]
    assert not summarize_o10_rows([dict(row, attempt_index=2)])["denominator"]["first_attempts"]
    assert not summarize_o10_rows([_latency_row("q", -1, 200)])["pass"]
    assert not summarize_o10_rows([_latency_row("q", 200, 100)])["pass"]


def test_report_redaction_removes_authorization_and_token_text():
    text = redact_text("Authorization: Bearer super-secret-token api_key=abc123")
    assert "super-secret-token" not in text
    assert "abc123" not in text
    assert "<redacted>" in text


def test_o9_formal_gate_rejects_reused_sessions_drift_and_incomplete_originals(tmp_path):
    from scripts.o9_three_runs import _input_digest, _read_plan

    plan, digest = _read_plan(O9_PLAN)
    store = CaseStore(ROOT / "cases")
    report = {"plan": {"sha256": digest}, "config": {"server_mode": "nexent"}, "cases": []}
    for target in plan["cases"]:
        case = store.get(target["case_id"], target["case_version"])
        runs = []
        for n in range(1, 4):
            sid = f"{target['public_id']}-{n}"
            run = _run(sid, n, session=sid, items=[
                _item(i.item_id, i.weight, i.weight, i.stage) for i in case.rubric])
            run["score_items"].append(_item("exam_stewardship", 1, 1, "检查选择"))
            run.update(case_public_id=target["public_id"], case_version=case.version,
                       input_sha256=_input_digest(target, digest))
            run["feedback"]["teacher"].update(session_id=sid, original={
                "source": "nexent", "items": _feedback_all()})
            run.update(seal_seq=1, events=[{"seq": 1, "action": "ask"}])
            run["feedback"]["teacher"].update(
                score_snapshot={"session_id": sid, "seal_seq": 1, "items": copy.deepcopy(run["score_items"])},
                events=[{"seq": 1, "action": "ask", "event_id": "event-1"}])
            runs.append(run)
        report["cases"].append(dict(target, runs=runs))
    assert _summarize([report], tmp_path)["formal_o9_pass"]
    a, b, c = report["cases"][0]["runs"]
    drift = copy.deepcopy(report)
    x, y, z = drift["cases"][0]["runs"]
    x["feedback"]["teacher"]["original"]["items"][0]["evidence_event_ids"] = ["another-session"]
    y["feedback"]["teacher"]["score_snapshot"]["items"][0]["score"] = 0
    z["feedback"]["teacher"]["original_evidence_conflicts"] = [{"stage": "病史采集"}]
    checked = _summarize([drift], tmp_path)
    assert not checked["formal_o9_pass"]
    assert {e.split(":")[-1] for e in checked["formal_errors"]} >= {
        "feedback_reference_mismatch", "score_snapshot_mismatch", "original_evidence_conflict"}
    b["session_id"] = a["session_id"]
    c["input_sha256"] = "other"
    a["feedback"]["teacher"]["original"]["items"].pop()
    a["feedback"]["teacher"]["editable_items"] = _feedback_all()
    for run in (a, b, c):
        run["score_items"].pop()
    result = _summarize([report], tmp_path)
    assert not result["formal_o9_pass"]
    assert {e.split(":")[-1] for e in result["formal_errors"]} >= {
        "teacher_original_unconfirmed", "rubric_mismatch", "missing_or_reused_session", "input_mismatch"}


def test_o9_subset_cannot_pass_full_gate(tmp_path):
    items = [_item("history", 1, 1)]
    feedback = [{"stage": stage, "comment": "反馈", "improvement": "建议"} for stage in STAGES]
    case = {"public_id": "CASE-002", "case_version": 2, "runs": [
        _run(f"case-{index}", index, session=f"sid-{index}", items=items,
             feedback_items=feedback) for index in range(1, 4)
    ]}
    report = {"config": {"server_mode": "nexent"}, "cases": [case]}
    summary = _summarize([report], tmp_path)
    assert summary["totals"]["cases_consistent"] == 1
    assert not summary["formal_o9_pass"]


def test_o10_late_save_fails_end_to_end_deadline():
    row = _latency_row("q", 2000, 3000)
    row["durations_ms"]["click_to_saved_verified_ms"] = 60001
    summary = summarize_o10_rows([row])
    assert summary["o10a_pass"]
    assert not summary["o10b_pass"]
    assert "complete_or_saved_over_deadline" in summary["failures"][0]["invalid_reasons"]


def test_o9_preflight_enforces_required_delivery_protocols():
    plan = json.loads(O9_PLAN.read_text(encoding="utf-8"))

    class _ProtoApi(_FakeApi):
        def __init__(self, patient_protocol: str, feedback_protocol: str):
            super().__init__(mode="nexent")
            self.patient_protocol = patient_protocol
            self.feedback_protocol = feedback_protocol

        def call(self, method, path, *, body=None, expected=200, stage="api", label=None):
            if path == "/health":
                return {
                    "status": "ok",
                    "patient_adapter": self.mode,
                    "patient_protocol": self.patient_protocol,
                    "feedback_protocol": self.feedback_protocol,
                }
            return super().call(method, path, body=body, expected=expected, stage=stage, label=label)

    with pytest.raises(StageFailure, match="NEXENT_PATIENT_PROTOCOL=single"):
        _preflight(_ProtoApi("dual", "compact"), plan, False,
                   require_patient_protocol="single", require_feedback_protocol="compact")
    with pytest.raises(StageFailure, match="NEXENT_FEEDBACK_PROTOCOL=compact"):
        _preflight(_ProtoApi("single", "review_tool"), plan, False,
                   require_patient_protocol="single", require_feedback_protocol="compact")
    ok = _preflight(_ProtoApi("single", "compact"), plan, False,
                    require_patient_protocol="single", require_feedback_protocol="compact")
    assert ok["health"]["patient_protocol"] == "single"
    assert ok["health"]["feedback_protocol"] == "compact"


def test_o9_preflight_enforces_formal_role_names_and_o10_normalizes_attempt_controls():
    plan = json.loads(O9_PLAN.read_text(encoding="utf-8"))

    class _RoleApi(_FakeApi):
        def __init__(self, patient_agent: str, feedback_agent: str):
            super().__init__(mode="nexent")
            self.patient_agent = patient_agent
            self.feedback_agent = feedback_agent

        def call(self, method, path, *, body=None, expected=200, stage="api", label=None):
            if path == "/health":
                return {
                    "status": "ok",
                    "patient_adapter": self.mode,
                    "patient_protocol": "single",
                    "feedback_protocol": "compact",
                    "patient_agent": self.patient_agent,
                    "feedback_agent": self.feedback_agent,
                }
            return super().call(method, path, body=body, expected=expected, stage=stage, label=label)

    with pytest.raises(StageFailure, match="clinical_reasoning_release_feedback"):
        _preflight(
            _RoleApi("clinical_patient_17b_lowlatency", "verify_delivery_feedback_20261208"),
            plan, False,
            require_patient_protocol="single",
            require_feedback_protocol="compact",
            require_patient_agent="clinical_patient_17b_lowlatency",
            require_feedback_agent="clinical_reasoning_release_feedback",
        )
    ok = _preflight(
        _RoleApi("clinical_patient_17b_lowlatency", "clinical_reasoning_release_feedback"),
        plan, False,
        require_patient_protocol="single",
        require_feedback_protocol="compact",
        require_patient_agent="clinical_patient_17b_lowlatency",
        require_feedback_agent="clinical_reasoning_release_feedback",
    )
    assert ok["health"]["feedback_agent"] == "clinical_reasoning_release_feedback"

    row = _latency_row("以前做过手术吗？", 8808.6, 8830.0, request_id="req-surgery")
    row["adapter_trace"] = {
        "trace": {
            "request_id": "req-surgery",
            "attempt_controls": [
                {"index": 1, "phase": "begin", "attempt_id": 1, "step": 1, "at_ms": 156},
                {"index": 2, "phase": "rollback", "attempt_id": 1, "step": 1, "at_ms": 4380},
                {"index": 3, "phase": "begin", "attempt_id": 2, "step": 1, "at_ms": 4395},
                {"index": 4, "phase": "commit", "attempt_id": 2, "step": 1, "at_ms": 8740},
            ],
        }
    }
    summary = summarize_o10_rows([row])
    assert summary["model_id"].startswith("未记录")
    assert summary["reasoning_effort"].startswith("未记录")
    norm = summary["rows"][0]
    assert norm["model_attempt_summary"] == {
        "total": 4,
        "begin": 2,
        "rollback": 1,
        "commit": 1,
        "unknown": 0,
        "first_begin_ms": 156,
        "last_rollback_ms": 4380,
        "commit_ms": 8740,
    }
    assert [c["phase"] for c in norm["model_attempt_controls"]] == ["begin", "rollback", "begin", "commit"]
