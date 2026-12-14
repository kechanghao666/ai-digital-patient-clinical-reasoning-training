"""O9 三次独立训练执行器。

对五个当前固定病例，按 evaluation/o9_three_runs_plan_20261209.json 的动作顺序各执行
三次独立训练。每次新建会话，记录病例版本、输入指纹、训练号、封存点、评分项、
反馈方向与证据事件；输出按病例×轮次×评分项可追查的差异。

本脚本不自动重试、不自动切换模拟器、不覆盖已有输出目录。真实模式要求服务端
/health 返回 nexent；缺少配置时在执行前失败并写出 preflight.json。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.o9_o10_reporting import (  # noqa: E402
    STAGES,
    UNRECORDED_MODEL,
    base_url_origin,
    canonical_json,
    redact_text,
    render_o9_markdown,
    sha256_canonical,
    summarize_o9_cases,
)

PLAN_PATH = ROOT / "evaluation" / "o9_three_runs_plan_20261209.json"


class StageFailure(RuntimeError):
    def __init__(self, stage: str, message: str, *, label: str | None = None,
                 http_status: int | None = None, elapsed_ms: float | None = None,
                 detail: str = ""):
        super().__init__(message)
        self.stage = stage
        self.label = label
        self.http_status = http_status
        self.elapsed_ms = elapsed_ms
        self.detail = redact_text(detail)

    def as_report(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "label": self.label,
            "message": redact_text(str(self)),
            "http_status": self.http_status,
            "elapsed_ms": self.elapsed_ms,
            "detail": self.detail,
        }


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_plan(path: Path) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    return json.loads(raw.decode("utf-8")), hashlib.sha256(raw).hexdigest()


def _headers(args: argparse.Namespace) -> tuple[dict[str, str], str]:
    token = (os.getenv(args.token_env, "") if args.token_env else "").strip()
    if token:
        return {"Authorization": f"Bearer {token}"}, "bearer"
    return {"X-Owner-Id": args.owner_id}, "demo-owner"


def _teacher_headers(args: argparse.Namespace) -> tuple[dict[str, str] | None, str]:
    token = (os.getenv(args.teacher_token_env, "")
             if args.teacher_token_env else "").strip()
    if token:
        return {"Authorization": f"Bearer {token}"}, "teacher-bearer"
    if args.teacher_owner_id:
        return {"X-Owner-Id": args.teacher_owner_id}, "teacher-demo-owner"
    return None, "unavailable"


class Api:
    def __init__(self, base_url: str, headers: dict[str, str], timeout_s: float):
        self.base_url = base_url
        self.client = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={**headers, "Content-Type": "application/json"},
            timeout=httpx.Timeout(timeout_s, connect=min(timeout_s, 15.0), write=15.0),
            follow_redirects=False,
        )
        self.requests: list[dict[str, Any]] = []

    def close(self) -> None:
        self.client.close()

    def call(self, method: str, path: str, *, body: dict | None = None,
             expected: int = 200, stage: str = "api", label: str | None = None) -> Any:
        started = time.perf_counter()
        try:
            response = self.client.request(method, path, json=body)
        except httpx.TimeoutException as exc:
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            raise StageFailure(stage, "请求超时", label=label, elapsed_ms=elapsed,
                               detail=str(exc)) from exc
        except httpx.HTTPError as exc:
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            raise StageFailure(stage, "请求失败", label=label, elapsed_ms=elapsed,
                               detail=str(exc)) from exc
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        text = response.text
        try:
            data = response.json() if text else None
        except ValueError:
            data = text
        self.requests.append({
            "method": method, "path": path, "status": response.status_code,
            "request_id": (body or {}).get("request_id"),
            "elapsed_ms": elapsed, "expected_status": expected, "stage": stage,
            "label": label,
        })
        if response.status_code != expected:
            detail = canonical_json(data) if not isinstance(data, str) else data
            raise StageFailure(stage, f"HTTP {response.status_code}", label=label,
                               http_status=response.status_code, elapsed_ms=elapsed,
                               detail=detail)
        return data


def _record_event(events: dict[str, dict[str, Any]], label: str, event: dict[str, Any] | None) -> None:
    if not event or not event.get("event_id"):
        raise StageFailure("action", "响应缺少事件回执", label=label)
    events[label] = {
        "event_id": event.get("event_id"),
        "seq": event.get("seq"),
        "action": event.get("action"),
        "request_id": event.get("request_id"),
    }


def _input_digest(case: dict, plan_sha256: str) -> str:
    return sha256_canonical({"plan_sha256": plan_sha256, "public_id": case["public_id"],
                             "case_version": case.get("case_version"), "actions": case.get("actions")})


def _run_case(api: Api, teacher_api: Api | None, student_owner_id: str,
              case: dict[str, Any], attempt_index: int, retry_of: str | None,
              teacher_auth_mode: str, plan_sha256: str,
              allow_simulator: bool = False) -> dict[str, Any]:
    public_id = case["public_id"]
    run_id = f"{public_id}#attempt-{attempt_index}"
    result: dict[str, Any] = {
        "run_id": run_id,
        "attempt_index": attempt_index,
        "retry_of": retry_of,
        "status": "failed",
        "public_id": public_id,
        "case_id_plan": case.get("case_id"),
        "case_version_plan": case.get("case_version"),
        "input_sha256": _input_digest(case, plan_sha256),
        "started_at": _now(),
        "request_log": [],
        "actions": [],
        "events": [],
    }
    label_by_action: dict[str, str] = {}
    try:
        created = api.call("POST", f"/api/sessions?case_id={public_id}", stage="start")
        sid = created["session_id"]
        result["session_id"] = sid
        result["case_version"] = (created.get("case") or {}).get("version")
        result["case_public_id"] = (created.get("case") or {}).get("public_id")
        result["case"] = created.get("case")
        if result["case_version"] != case.get("case_version"):
            raise StageFailure("start", "病例版本与冻结计划不一致",
                               detail=f"计划 {case.get('case_version')}，实际 {result['case_version']}")

        events: dict[str, dict[str, Any]] = {}
        for action in case["actions"]:
            label = action["label"]
            kind = action["type"]
            label_by_action[label] = label
            if kind == "ask":
                body = {"request_id": f"{run_id}:{label}", "question": action["question"]}
                data = api.call("POST", f"/api/sessions/{sid}/ask", body=body,
                                stage="ask", label=label)
                event = data.get("event")
                _record_event(events, label, event)
                result["actions"].append({
                    "label": label, "type": kind, "question": action["question"],
                    "event_id": event.get("event_id"), "seq": event.get("seq"),
                    "answer": (event.get("result") or {}).get("answer"),
                    "elapsed_ms": api.requests[-1]["elapsed_ms"],
                })
            elif kind == "order_exam":
                data = api.call("POST", f"/api/sessions/{sid}/action", body={
                    "request_id": f"{run_id}:{label}", "action": "order_exam",
                    "payload": {"exam_id": action["exam_id"]},
                }, stage="order_exam", label=label)
                _record_event(events, label, data.get("event"))
                result["actions"].append({"label": label, "type": kind, "exam_id": action["exam_id"],
                                          "event_id": data["event"]["event_id"],
                                          "seq": data["event"]["seq"],
                                          "elapsed_ms": api.requests[-1]["elapsed_ms"]})
            elif kind == "wait":
                data = api.call("POST", f"/api/sessions/{sid}/action", body={
                    "request_id": f"{run_id}:{label}", "action": "wait",
                    "payload": {"minutes": action["minutes"]},
                }, stage="wait", label=label)
                _record_event(events, label, data.get("event"))
                result["actions"].append({"label": label, "type": kind, "minutes": action["minutes"],
                                          "event_id": data["event"]["event_id"],
                                          "seq": data["event"]["seq"],
                                          "elapsed_ms": api.requests[-1]["elapsed_ms"]})
            elif kind == "update_notes":
                data = api.call("POST", f"/api/sessions/{sid}/action", body={
                    "request_id": f"{run_id}:{label}", "action": "update_notes",
                    "payload": {"notes": action["notes"]},
                }, stage="update_notes", label=label)
                _record_event(events, label, data.get("event"))
                result["actions"].append({"label": label, "type": kind,
                                          "event_id": data["event"]["event_id"],
                                          "seq": data["event"]["seq"],
                                          "elapsed_ms": api.requests[-1]["elapsed_ms"]})
            elif kind == "differential":
                candidates = []
                for candidate in action["candidates"]:
                    try:
                        evidence_ids = [events[key]["event_id"] for key in candidate["evidence_actions"]]
                    except KeyError as exc:
                        raise StageFailure("differential", f"缺少证据动作 {exc.args[0]}",
                                           label=label) from exc
                    candidates.append({
                        "candidate_id": candidate["candidate_id"],
                        "supporting_evidence": candidate.get("supporting_evidence") or [],
                        "opposing_evidence": candidate.get("opposing_evidence") or [],
                        "evidence_event_ids": list(dict.fromkeys(evidence_ids)),
                    })
                data = api.call("POST", f"/api/sessions/{sid}/differential", body={
                    "request_id": f"{run_id}:{label}", "candidates": candidates,
                }, stage="differential", label=label)
                event = data.get("event") if isinstance(data, dict) else None
                if event:
                    _record_event(events, label, event)
                result["actions"].append({"label": label, "type": kind,
                                          "candidate_ids": [c["candidate_id"] for c in candidates],
                                          "event_id": (event or {}).get("event_id"),
                                          "seq": (event or {}).get("seq"),
                                          "elapsed_ms": api.requests[-1]["elapsed_ms"]})
            elif kind == "submit_diagnosis":
                data = api.call("POST", f"/api/sessions/{sid}/action", body={
                    "request_id": f"{run_id}:{label}", "action": "submit_diagnosis",
                    "payload": {"diagnosis": action["diagnosis"]},
                }, stage="diagnosis", label=label)
                _record_event(events, label, data.get("event"))
                result["actions"].append({"label": label, "type": kind,
                                          "diagnosis": action["diagnosis"],
                                          "event_id": data["event"]["event_id"],
                                          "seq": data["event"]["seq"],
                                          "elapsed_ms": api.requests[-1]["elapsed_ms"]})
            elif kind == "execute_treatment":
                data = api.call("POST", f"/api/sessions/{sid}/action", body={
                    "request_id": f"{run_id}:{label}", "action": "execute_treatment",
                    "payload": {"treatment_id": action["treatment_id"], "confirm_execution": True},
                }, stage="treatment", label=label)
                _record_event(events, label, data.get("event"))
                result["actions"].append({"label": label, "type": kind,
                                          "treatment_id": action["treatment_id"],
                                          "event_id": data["event"]["event_id"],
                                          "seq": data["event"]["seq"],
                                          "elapsed_ms": api.requests[-1]["elapsed_ms"]})
            else:
                raise StageFailure("action", f"未知动作类型 {kind}", label=label)

        sealed = api.call("POST", f"/api/sessions/{sid}/seal",
                          body={"request_id": f"{run_id}:seal"}, stage="seal")
        seal_event = sealed.get("event") if isinstance(sealed, dict) else None
        result["seal_response"] = {
            "event_id": (seal_event or {}).get("event_id"),
            "seq": (seal_event or {}).get("seq"),
            "request_id": (sealed or {}).get("request_id"),
        }
        detail = api.call("GET", f"/api/sessions/{sid}", stage="detail")
        state = detail.get("state") or {}
        result["case_version"] = (detail.get("case") or {}).get("version", result.get("case_version"))
        result["seal_seq"] = state.get("seal_seq")
        result["seal_sim_time"] = state.get("seal_sim_time")
        if result["seal_seq"] is None:
            raise StageFailure("seal", "缺少封存点")
        result["events"] = [
            {"seq": event.get("seq"), "action": event.get("action"),
             "request_id": event.get("request_id"), "intent": event.get("intent"),
             "answer": (event.get("result") or {}).get("answer"),
             "clinical_state": (event.get("result") or {}).get("clinical_state"),
             "state_after": (event.get("state_after") or {}).get("clinical_state"),
             "exam_results": (event.get("result") or {}).get("exam_results"),
             "clinical_updates": (event.get("result") or {}).get("clinical_updates")}
            for event in state.get("events") or []
        ]

        score = api.call("GET", f"/api/sessions/{sid}/score", stage="score")
        seq_by_event = {event.get("event_id"): event.get("seq") for event in state.get("events") or []}
        score_items = []
        for item in score.get("items") or []:
            evidence_ids = item.get("evidence_event_ids") or []
            score_items.append({
                **item,
                "direction": ("hit" if item.get("score") == item.get("max_score")
                              else "partial" if item.get("score", 0) > 0 else "miss"),
                "evidence_seqs": [seq_by_event.get(event_id) for event_id in evidence_ids],
            })
        result["score"] = score
        result["score_items"] = score_items

        feedback_posted = api.call("POST", f"/api/sessions/{sid}/feedback",
                                   body={"request_id": f"{run_id}:feedback"}, stage="feedback")
        feedback_read = api.call("GET", f"/api/sessions/{sid}/feedback", stage="feedback")
        feedback = {
            "post": feedback_posted,
            "student": feedback_read,
            "teacher": None,
            "teacher_auth_mode": teacher_auth_mode,
        }
        source = (feedback_read or {}).get("source")
        if source == "local_rules" and allow_simulator:
            feedback["engineering_only"] = True
        elif source == "local_rules":
            raise StageFailure("feedback", "真实模式返回 local_rules，拒绝标为 Nexent 结果")
        elif source != "nexent":
            raise StageFailure("feedback", f"反馈来源不是 nexent：{source}")
        if teacher_api is not None:
            try:
                teacher_read = teacher_api.call(
                    "GET", f"/api/teacher/feedback/{sid}?owner_id={student_owner_id}",
                    stage="teacher_feedback")
                feedback["teacher"] = teacher_read
            except StageFailure:
                feedback["teacher"] = {"available": False,
                                       "reason": "教师复核接口不可读（权限或归属不匹配）"}
        else:
            feedback["teacher"] = {"available": False,
                                   "reason": "未提供教师令牌/教师身份，反馈原文按学生端待复核状态记录"}
        result["feedback"] = feedback
        result["status"] = "complete"
        result["finished_at"] = _now()
        return result
    except StageFailure as exc:
        result["failure"] = exc.as_report()
    except Exception as exc:  # noqa: BLE001 - preserve the original failed run
        result["failure"] = {
            "stage": "unexpected",
            "message": redact_text(str(exc)),
            "detail": redact_text(traceback.format_exc()),
        }
    result["finished_at"] = _now()
    return result


def _preflight(api: Api, plan: dict[str, Any], allow_simulator: bool,
               require_patient_protocol: str | None = None,
               require_feedback_protocol: str | None = None,
               require_patient_agent: str | None = None,
               require_feedback_agent: str | None = None) -> dict[str, Any]:
    health = api.call("GET", "/health", stage="preflight")
    mode = health.get("patient_adapter")
    required = plan.get("required_server_mode")
    if mode != required and not allow_simulator:
        raise StageFailure(
            "preflight",
            f"服务端模式是 {mode}，冻结计划要求 {required}；未自动切换模拟器。"
            "若只做工程演练，请显式加 --allow-simulator。",
        )
    patient_protocol = health.get("patient_protocol")
    if require_patient_protocol and patient_protocol != require_patient_protocol:
        raise StageFailure(
            "preflight",
            f"服务端问诊协议是 {patient_protocol}，要求 {require_patient_protocol}；"
            f"请按交付配置设置 NEXENT_PATIENT_PROTOCOL={require_patient_protocol}。",
        )
    feedback_protocol = health.get("feedback_protocol")
    if require_feedback_protocol and feedback_protocol != require_feedback_protocol:
        raise StageFailure(
            "preflight",
            f"服务端反馈协议是 {feedback_protocol}，要求 {require_feedback_protocol}；"
            f"请按交付配置设置 NEXENT_FEEDBACK_PROTOCOL={require_feedback_protocol}。",
        )
    patient_agent = health.get("patient_agent")
    if require_patient_agent and patient_agent != require_patient_agent:
        raise StageFailure(
            "preflight",
            f"服务端病人角色是 {patient_agent}，要求 {require_patient_agent}；"
            f"请核对 NEXENT_PATIENT_AGENT / NEXENT_PATIENT_AGENT_SINGLE。",
        )
    feedback_agent = health.get("feedback_agent")
    if require_feedback_agent and feedback_agent != require_feedback_agent:
        raise StageFailure(
            "preflight",
            f"服务端反馈角色是 {feedback_agent}，要求 {require_feedback_agent}；"
            f"请绑定正式反馈角色 NEXENT_FEEDBACK_AGENT={require_feedback_agent}。",
        )
    cases = api.call("GET", "/api/cases", stage="preflight")
    versions = {row.get("public_id"): row.get("version") for row in cases}
    mismatches = []
    for case in plan["cases"]:
        actual = versions.get(case["public_id"])
        if actual != case["case_version"]:
            mismatches.append({"public_id": case["public_id"],
                               "plan_version": case["case_version"],
                               "actual_version": actual})
    if mismatches:
        raise StageFailure("preflight", "病例当前版本与冻结计划不一致，拒绝开跑",
                           detail=canonical_json(mismatches))
    return {"health": health, "case_versions": versions}


def _write(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _formal_errors(reports: list[dict], merged: list[dict]) -> list[str]:
    from scripts.o9_evidence import evidence_problems
    from backend.app.case_store import CaseStore
    from backend.app.scoring import STEWARDSHIP_ITEM

    plan, digest = _read_plan(PLAN_PATH)
    expected = {case["public_id"]: case for case in plan["cases"]}
    errors = set()
    if {case["public_id"] for case in merged} != set(expected):
        errors.add("case_set_mismatch")
    if any(report.get("plan", {}).get("sha256") != digest for report in reports):
        errors.add("plan_mismatch")
    store = CaseStore(ROOT / "cases")
    seen = set()
    for case in merged:
        pid = case["public_id"]
        target = expected.get(pid)
        if not target:
            continue
        version = target["case_version"]
        if case.get("case_id") != target["case_id"] or case.get("case_version") != version:
            errors.add(f"{pid}:case_mismatch")
        rubric = store.get(target["case_id"], version).rubric
        required = {(item.item_id, item.stage, item.weight) for item in rubric}
        required.add((STEWARDSHIP_ITEM, "检查选择", 1.0))
        runs = [r for r in case["runs"] if not r.get("retry_of")]
        if sorted(r.get("attempt_index", 0) for r in runs) != list(range(1, plan["runs_per_case"] + 1)):
            errors.add(f"{pid}:attempts_mismatch")
        for run in runs:
            label = f"{pid}#{run.get('attempt_index')}"
            sid = run.get("session_id")
            if not sid or sid in seen:
                errors.add(f"{label}:missing_or_reused_session")
            seen.add(sid)
            if (run.get("case_public_id") != pid or run.get("case_version") != version
                    or run.get("input_sha256") != _input_digest(target, digest)):
                errors.add(f"{label}:input_mismatch")
            items = run.get("score_items") or []
            if (len(items) != len(required)
                    or {(i.get("item_id"), i.get("stage"), i.get("max_score")) for i in items} != required
                    or any(type(i.get("score")) not in (int, float)
                           or not 0 <= i["score"] <= i["max_score"] for i in items)):
                errors.add(f"{label}:rubric_mismatch")
            teacher = (run.get("feedback") or {}).get("teacher") or {}
            if not valid_original(teacher, sid, plan["require_feedback_source"]):
                errors.add(f"{label}:teacher_original_unconfirmed")
            elif run.get("status") == "complete":
                errors.update(f"{label}:{reason}" for reason in evidence_problems(run))
    return sorted(errors)


def _summarize(reports: list[dict[str, Any]], out: Path) -> dict[str, Any]:
    from scripts.o9_o10_reporting import merge_o9_reports

    merged = merge_o9_reports(reports)
    summary = summarize_o9_cases(merged)
    real_modes = {report.get("config", {}).get("server_mode") for report in reports}
    summary["server_modes"] = sorted(str(mode) for mode in real_modes if mode)
    summary["version_conflicts"] = [
        {"public_id": case.get("public_id"), "conflicts": case.get("version_conflict")}
        for case in merged if case.get("version_conflict")
    ]
    summary["duplicate_runs"] = [
        {"public_id": case.get("public_id"), "duplicates": case.get("duplicates")}
        for case in merged if case.get("duplicates")
    ]
    summary["pass"] = bool(summary["pass"] and not summary["version_conflicts"]
                           and not summary["duplicate_runs"])
    summary["formal_errors"] = _formal_errors(reports, merged)
    summary["formal_o9_pass"] = bool(
        summary["pass"] and real_modes == {"nexent"} and not summary["formal_errors"]
    )
    summary["source_reports"] = [report.get("report_id") for report in reports]
    summary["output"] = str(out)
    _write(out / "summary.json", summary)
    (out / "report.md").write_text(render_o9_markdown(summary), encoding="utf-8")
    return summary


def valid_original(teacher, sid, source):
    if not isinstance(teacher, dict) or teacher.get("session_id") != sid or teacher.get("original_validation_error"):
        return False
    original = teacher.get("original")
    if not isinstance(original, dict) or original.get("source") != source:
        return False
    rows = original.get("items")
    return (isinstance(rows, list) and len(rows) == len(STAGES)
            and all(isinstance(row, dict) and isinstance(row.get("stage"), str)
                    and isinstance(row.get("comment"), str) and row["comment"].strip() for row in rows)
            and {row["stage"] for row in rows} == set(STAGES))


def check_teacher_access(api, owner, session_id, source):
    from urllib.parse import quote, urlencode
    if api is None or not session_id.strip():
        raise StageFailure("preflight", "需要教师身份及已生成反馈的样本训练")
    path = "/api/teacher/feedback/" + quote(session_id, safe="")
    result = api.call("GET", path + "?" + urlencode({"owner_id": owner}), stage="preflight")
    if not valid_original(result, session_id, source):
        raise StageFailure("preflight", "未能确认同一学生的五环节教师反馈原稿")
    return {"teacher_original_readable": True}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", help="运行中的 FastAPI 地址，如 http://127.0.0.1:8000")
    parser.add_argument("--out", type=Path, help="新的输出目录；不得覆盖已有证据")
    parser.add_argument("--plan", type=Path, default=PLAN_PATH)
    parser.add_argument("--owner-id", default="demo-o9", help="演示模式 X-Owner-Id")
    parser.add_argument("--token-env", default="O9_TOKEN",
                        help="从该环境变量读取学生 Bearer 令牌；不写入报告")
    parser.add_argument("--teacher-token-env", default="O9_TEACHER_TOKEN",
                        help="可选：教师 Bearer 令牌环境变量")
    parser.add_argument("--teacher-owner-id", default="",
                        help="可选：演示教师 X-Owner-Id")
    parser.add_argument("--case", action="append", choices=[f"CASE-{n:03}" for n in range(1, 6)],
                        help="只跑指定病例；可重复")
    parser.add_argument("--attempt-base", type=int, default=1,
                        help="首次尝试从 1 开始；重试时设为 4 等新编号")
    parser.add_argument("--retry-of", default=None,
                        help="重试时填写被重试的 run_id，如 CASE-001#attempt-2")
    parser.add_argument("--timeout", type=float, default=90.0, help="单请求读超时秒")
    parser.add_argument("--allow-simulator", action="store_true",
                        help="仅工程演练：允许 simulator，报告不会标为真实 O9")
    parser.add_argument("--require-patient-protocol", choices=["single", "dual"], default=None,
                        help="可选：预检强制要求服务端 /health.patient_protocol 与交付配置一致（如 single）")
    parser.add_argument("--require-feedback-protocol", choices=["compact", "review_tool"], default=None,
                        help="可选：预检强制要求服务端 /health.feedback_protocol 与交付配置一致（如 compact）")
    parser.add_argument("--require-patient-agent", default=None,
                        help="可选：预检强制要求服务端 /health.patient_agent 为指定角色名")
    parser.add_argument("--require-feedback-agent", default=None,
                        help="可选：预检强制要求服务端 /health.feedback_agent 为正式反馈角色名")
    parser.add_argument("--preflight-only", action="store_true",
                        help="只检查 /health、病例版本和认证，不创建训练")
    parser.add_argument("--verify-teacher-session", help="先读回本班该学生既有五环节反馈原稿，失败则不创建训练")
    parser.add_argument("--summarize", nargs="*", type=Path,
                        help="只汇总已有报告 JSON，不访问网络")
    args = parser.parse_args()

    if args.summarize:
        out = (args.out or Path.cwd() / "local-only" / "o9-summary").resolve()
        out.mkdir(parents=True, exist_ok=True)
        reports = [json.loads(path.read_text(encoding="utf-8")) for path in args.summarize]
        summary = _summarize(reports, out)
        print(json.dumps({k: summary[k] for k in ("totals", "pass", "formal_o9_pass")},
                         ensure_ascii=False))
        return 0 if summary["formal_o9_pass"] else 1

    if args.retry_of and not args.case:
        parser.error("--retry-of 需与 --case 同时使用，避免把五例都标成同一轮重试")
    if not args.base_url or not args.out:
        parser.error("--base-url 和 --out 必填（或使用 --summarize）")
    out = args.out.resolve()
    if out.exists() and any(out.iterdir()):
        parser.error(f"输出目录非空，拒绝覆盖已有证据：{out}")
    out.mkdir(parents=True, exist_ok=True)
    plan, plan_sha = _read_plan(args.plan)
    headers, auth_mode = _headers(args)
    teacher_headers, teacher_auth_mode = _teacher_headers(args)
    report_id = "o9-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    report: dict[str, Any] = {
        "schema_version": 1,
        "kind": "o9-three-independent-runs",
        "report_id": report_id,
        "created_at": _now(),
        "plan": {"path": str(args.plan), "sha256": plan_sha,
                 "plan_id": plan.get("plan_id"), "frozen_at": plan.get("frozen_at")},
        "config": {
            "base_url_origin": base_url_origin(args.base_url),
            "auth_mode": auth_mode,
            "teacher_auth_mode": teacher_auth_mode,
            "timeout_s": args.timeout,
            "server_mode": None,
            "patient_protocol": None,
            "feedback_protocol": None,
            "patient_agent": None,
            "feedback_agent": None,
            "model_id": UNRECORDED_MODEL,
            "reasoning_effort": UNRECORDED_MODEL,
            "note": "型号/推理档未出现在供应商回执中，按未记录输出。",
        },
        "cases": [],
        "preflight": None,
    }
    api = Api(args.base_url, headers, args.timeout)
    teacher_api = Api(args.base_url, teacher_headers, args.timeout) if teacher_headers else None
    try:
        try:
            report["preflight"] = _preflight(
                api, plan, args.allow_simulator,
                require_patient_protocol=args.require_patient_protocol,
                require_feedback_protocol=args.require_feedback_protocol,
                require_patient_agent=args.require_patient_agent,
                require_feedback_agent=args.require_feedback_agent,
            )
            health = report["preflight"]["health"]
            report["config"]["server_mode"] = health.get("patient_adapter")
            report["config"]["patient_protocol"] = health.get("patient_protocol")
            report["config"]["feedback_protocol"] = health.get("feedback_protocol")
            report["config"]["patient_agent"] = health.get("patient_agent")
            report["config"]["feedback_agent"] = health.get("feedback_agent")
            if auth_mode == "bearer":
                me = api.call("GET", "/api/auth/me", stage="preflight")
                student_owner_id = me.get("id") if isinstance(me, dict) else None
                if not student_owner_id:
                    raise StageFailure("preflight", "无法从 /api/auth/me 取得学生账号编号")
            else:
                student_owner_id = args.owner_id
            if args.verify_teacher_session is not None:
                report["preflight"].update(check_teacher_access(
                    teacher_api, student_owner_id, args.verify_teacher_session, plan["require_feedback_source"]))
            api.requests.clear()
        except StageFailure as exc:
            report["preflight"] = {"error": exc.as_report()}
            _write(out / "preflight.json", report["preflight"])
            _write(out / "run-plan.json", report)
            print(f"PREFLIGHT FAILED: {exc}", file=sys.stderr)
            return 2
        _write(out / "preflight.json", report["preflight"])
        _write(out / "run-plan.json", report)
        if args.preflight_only:
            print(json.dumps({"preflight": "ok", "server_mode": report["config"]["server_mode"],
                              "patient_protocol": report["config"]["patient_protocol"],
                              "feedback_protocol": report["config"]["feedback_protocol"],
                              "patient_agent": report["config"]["patient_agent"],
                              "feedback_agent": report["config"]["feedback_agent"],
                              "case_versions": report["preflight"]["case_versions"]},
                             ensure_ascii=False))
            return 0

        selected = set(args.case or [case["public_id"] for case in plan["cases"]])
        for case in plan["cases"]:
            if case["public_id"] not in selected:
                continue
            case_record = {"public_id": case["public_id"], "case_id": case["case_id"],
                           "case_version": case["case_version"], "runs": []}
            for offset in range(plan["runs_per_case"]):
                attempt_index = args.attempt_base + offset
                run = _run_case(api, teacher_api, student_owner_id, case, attempt_index,
                                args.retry_of, teacher_auth_mode, plan_sha,
                                allow_simulator=args.allow_simulator)
                run["request_log"] = list(api.requests)
                api.requests.clear()
                case_record["runs"].append(run)
                print(f"{run['run_id']} {run['status']}"
                      f"{' ' + run['failure']['stage'] + ': ' + run['failure']['message'] if run.get('failure') else ''}")
            report["cases"].append(case_record)
            _write(out / f"{case['public_id']}.json", case_record)
        report["finished_at"] = _now()
        _write(out / "o9-report.json", report)
        summary = _summarize([report], out)
        print(json.dumps({k: summary[k] for k in ("totals", "pass", "formal_o9_pass")},
                         ensure_ascii=False))
        return 0 if summary["formal_o9_pass"] else 1
    finally:
        api.close()
        if teacher_api is not None:
            teacher_api.close()


if __name__ == "__main__":
    raise SystemExit(main())
