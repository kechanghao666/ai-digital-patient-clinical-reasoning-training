"""Contract tests for the Nexent integration boundary.

These tests use a scripted fake of the Nexent northbound API (httpx.MockTransport). The fake "agent"
calls the real trusted tool service with the turn token it received, exactly as a platform agent
would call the MCP tools. They prove the backend contract only; they are NOT evidence that a real
Nexent instance, model or MCP connection works. Real-platform evidence is stored separately under
docs/evidence/ and is absent until an instance is available.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.adapters import diagnosis_leak_terms
from app.case_store import CaseStore
from app.integration.config import IntegrationSettings
from app.integration.knowledge import KnowledgeStore
from app.integration.nexent_client import NexentClient, NexentError
from app.integration.runtime import IntegrationRuntime
from app.integration.tools import FEEDBACK_STAGES, TrustedToolService
from app.integration.turns import FEEDBACK, PATIENT, TurnError, TurnStore
from app.state_machine import StateMachine
from app.storage import SessionRepository

ROOT = Path(__file__).parents[1]
API_KEY = "test-key-not-real-0123456789"
HIDDEN = "急性ST段抬高型心肌梗死（下壁），待医学审核"


def sse(*events: dict) -> bytes:
    return "".join(f"data: {json.dumps(e, ensure_ascii=False)}\n\n" for e in events).encode()


def ok_response(text: str = "好的", conv: str = "42") -> httpx.Response:
    return httpx.Response(
        200,
        headers={"content-type": "text/event-stream", "conversation_id": conv},
        content=sse(
            {"type": "model_output_thinking", "content": "思考", "unit_index": 1},
            {"type": "final_answer", "content": text, "unit_index": 2},
        ),
    )


class BrokenStream(httpx.AsyncByteStream):
    async def __aiter__(self):
        yield b'data: {"type":"model_output_thinking","content":"x"}\n\n'
        raise httpx.ReadError("connection reset")


def settings_for(tmp_path: Path, **overrides) -> IntegrationSettings:
    values = dict(
        mode="nexent",
        nexent_base_url="http://nexent.test",
        nexent_api_key=API_KEY,
        patient_agent_name="digital_patient",
        feedback_agent_name="feedback_reviewer",
        connect_timeout_s=1.0,
        first_event_timeout_s=1.0,
        total_timeout_s=5.0,
        turn_ttl_s=60.0,
        mcp_service_token="s" * 32,
        integration_db_path=tmp_path / "integration.db",
        knowledge_dir=ROOT / "knowledge",
    )
    values.update(overrides)
    return IntegrationSettings(**values)


class Env:
    """Scripted Nexent fake plus an API client wired to temporary stores."""

    def __init__(self, tmp_path: Path, monkeypatch, agent=None, mode: str = "nexent", feedback_protocol: str = "review_tool",
                 patient_protocol: str = "dual"):
        self.runs: list[dict] = []
        self.stops: list[str] = []
        self.requests: list[httpx.Request] = []
        self.agent = agent
        self.repository = SessionRepository(tmp_path / "sessions.db")
        cases = CaseStore(ROOT / "cases")
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setattr(main, "REPOSITORY", self.repository)
        monkeypatch.setattr(main, "MACHINE", StateMachine(cases, self.repository))
        self.settings = settings_for(tmp_path, mode=mode, feedback_protocol=feedback_protocol,
                                     patient_protocol=patient_protocol, first_event_timeout_s=3.0 if patient_protocol == "single" else 1.0)
        self.runtime = IntegrationRuntime(self.settings, httpx.MockTransport(self._handle))
        monkeypatch.setattr(main, "RUNTIME", self.runtime)
        self.service = TrustedToolService(
            self.runtime.turns, self.repository, cases, KnowledgeStore(ROOT / "knowledge")
        )
        self.client = TestClient(main.app)
        self.headers = {"X-Owner-Id": "demo-integration"}

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.method == "GET" and request.url.path.startswith("/nb/v1/chat/stop/"):
            self.stops.append(request.url.path)
            return httpx.Response(200, json={"message": "success"})
        body = json.loads(request.content)
        self.runs.append(body)
        assert self.agent is not None, "unexpected Nexent call"
        return self.agent(request, body, self.service)

    def new_session(self) -> str:
        response = self.client.post("/api/sessions?case_id=CASE-001", headers=self.headers)
        assert response.status_code == 200
        return response.json()["session_id"]

    def ask(self, session_id: str, question: str, request_id: str):
        return self.client.post(
            f"/api/sessions/{session_id}/ask",
            headers=self.headers,
            json={"request_id": request_id, "question": question},
        )

    def stored_events(self, session_id: str):
        return self.repository.get(session_id, "demo-integration").events


def token_of(body: dict) -> str:
    return body["metadata"]["turn_token"]


def select(*fact_ids: str, final: str = "已回答"):
    def agent(request, body, service):
        token = token_of(body)
        context = service.get_turn_context(token)
        assert context["ok"]
        service.submit_fact_selection(token, list(fact_ids))
        return ok_response(final)

    return agent


# --------------------------------------------------------------------------- patient chain
def test_nexent_selection_subset_is_rendered_by_backend(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch, select("f_hx_htn", final="患者诊断为STEMI，api_key=abc"))
    sid = env.new_session()
    response = env.ask(sid, "请问既往史和用药情况", "r1")
    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "有高血压10年。"
    assert "STEMI" not in json.dumps(body, ensure_ascii=False)
    assert "api_key" not in json.dumps(body)
    assert body["disclosed_fact_count"] == 1
    event = env.stored_events(sid)[0]
    assert event.fact_ids_revealed == ["f_hx_htn"]
    adapter = event.result["adapter"]
    assert adapter["source"] == "nexent"
    assert [c["tool"] for c in adapter["trace"]["tool_calls"]] == ["get_turn_context", "submit_fact_selection"]
    assert all(c["ok"] for c in adapter["trace"]["tool_calls"])
    assert "adapter" not in body["event"]["result"]
    request = env.requests[0]
    assert request.headers["authorization"] == f"Bearer {API_KEY}"
    assert env.runs[0]["final_answer_mode"] == "complete"
    assert "turn_token" in env.runs[0]["metadata"]
    # The audit-only block carries no owner or session identifiers.
    assert "demo-integration" not in json.dumps(env.runs[0], ensure_ascii=False)
    assert sid not in json.dumps(env.runs[0], ensure_ascii=False)


@pytest.mark.parametrize("pause_at", ["before_submission", "after_submission", "after_validation"])
def test_answer_waits_for_platform_wakeup_validation_and_save(tmp_path, monkeypatch, pause_at):
    """A submitted selection is not yet a saved answer; no real platform or timing threshold."""
    import asyncio
    from concurrent.futures import ThreadPoolExecutor

    paused, release = threading.Event(), threading.Event()
    observed = []

    def pause(stage):
        observed.append(stage)
        if stage == pause_at:
            paused.set()
            assert release.wait(5), "test did not release the controlled wait"

    def agent(request, body, service):
        class Stream(httpx.AsyncByteStream):
            async def __aiter__(self):
                token = token_of(body)
                assert service.get_turn_context(token)["ok"]
                yield sse({"type": "model_output_thinking", "content": "untrusted draft"})
                await asyncio.to_thread(pause, "before_submission")
                assert service.submit_fact_selection(token, ["f_hx_htn"])["ok"]
                await asyncio.to_thread(pause, "after_submission")
                yield sse({"type": "execution_result", "content": "submitted"})
        return httpx.Response(200, headers={"conversation_id": "42"}, stream=Stream())

    env = Env(tmp_path, monkeypatch, agent)
    sid = env.new_session()
    original = main.authorized_answer_or_fallback

    def validate(*args, **kwargs):
        result = original(*args, **kwargs)
        pause("after_validation")
        return result

    monkeypatch.setattr(main, "authorized_answer_or_fallback", validate)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(env.ask, sid, "有高血压吗", "controlled-wait")
        try:
            assert paused.wait(5)
            assert not future.done()
            assert env.stored_events(sid) == []
            if pause_at == "after_submission":
                assert "after_validation" not in observed
        finally:
            release.set()
        response = future.result(timeout=5)
    assert response.status_code == 200, response.text
    assert response.json()["answer"] == "有高血压10年。"
    assert env.stored_events(sid)[0].result["answer"] == response.json()["answer"]
    replay = env.ask(sid, "有高血压吗", "controlled-wait")
    assert replay.json()["event"]["event_id"] == response.json()["event"]["event_id"]
    assert len(env.stored_events(sid)) == len(env.runs) == 1


def test_ask_records_request_scoped_stage_and_trace_timestamps(tmp_path, monkeypatch):
    """Ask response + persisted event carry monotonic stage stamps; no token or model text leaks."""

    def agent(request, body, service):
        token = token_of(body)
        assert service.get_turn_context(token)["ok"]
        assert service.submit_fact_selection(token, ["f_hx_htn"])["ok"]
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream", "conversation_id": "42"},
            content=sse({"type": "execution_result", "content": "submitted"}),
        )

    env = Env(tmp_path, monkeypatch, agent)
    sid = env.new_session()
    response = env.ask(sid, "有高血压吗", "r-stages")
    assert response.status_code == 200, response.text
    body = response.json()
    stages = body["timing"]["stages"]
    for key in ("request_entry", "classified", "adapter_returned", "validated", "saved"):
        assert isinstance(stages[key], int) and stages[key] >= 0
    assert stages["request_entry"] == 0
    values = [stages[k] for k in ("request_entry", "classified", "adapter_returned", "validated", "saved")]
    assert values == sorted(values) and values[-1] <= body["timing"]["api_ready_ms"]
    assert "turn_token" not in json.dumps(stages, ensure_ascii=False)
    event = env.stored_events(sid)[0]
    persisted_stages = event.result["server_stage_ms"]
    # The persisted event snapshots the stages up to validation; "saved" is stamped after save.
    for key in ("request_entry", "classified", "adapter_returned", "validated"):
        assert persisted_stages[key] == stages[key]
    assert "saved" not in persisted_stages
    trace = event.result["adapter"]["trace"]
    assert isinstance(trace["trusted_completion_ms"], int)
    assert isinstance(trace["finalize_ms"], int)
    # The submit-fact landing itself is wall-clock turn_calls.at, not these monotonic stages.
    calls = env.runtime.turns.calls(trace["turn_id"])
    assert {c["tool"] for c in calls} == {"get_turn_context", "submit_fact_selection"}
    assert all(isinstance(c["at"], float) for c in calls)


def test_questions_without_authorized_facts_do_not_call_the_model(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch)
    sid = env.new_session()
    response = env.ask(sid, "你昨天晚饭吃了什么", "r1")
    assert response.status_code == 200
    assert env.runs == []
    assert env.stored_events(sid)[0].result["adapter"]["source"] == "local_no_candidates"


def test_selection_outside_candidates_is_refused_and_falls_back(tmp_path, monkeypatch):
    results = []

    def agent(request, body, service):
        token = token_of(body)
        results.append(service.submit_fact_selection(token, ["f_hx_smoke"]))
        results.append(service.submit_fact_selection(token, []))
        return ok_response()

    env = Env(tmp_path, monkeypatch, agent)
    sid = env.new_session()
    response = env.ask(sid, "有高血压吗", "r1")
    assert results[0]["ok"] is False and results[0]["error"] == "unauthorized_fact"
    assert results[1]["ok"] is True
    assert response.json()["answer"].startswith("我不太确定")
    event = env.stored_events(sid)[0]
    assert event.fact_ids_revealed == []
    assert event.result["fallback"] is True
    assert env.repository.get(sid, "demo-integration").disclosed_fact_ids == []


def test_agent_that_skips_tools_can_retry_without_recording_and_token_dies(tmp_path, monkeypatch):
    seen = {}

    def agent(request, body, service):
        seen["token"] = token_of(body)
        return ok_response("有高血压10年。")

    env = Env(tmp_path, monkeypatch, agent)
    sid = env.new_session()
    response = env.ask(sid, "有高血压吗", "r1")
    assert response.status_code == 502
    assert env.stored_events(sid) == []
    import sqlite3
    with sqlite3.connect(env.settings.integration_db_path) as db:
        raw, = db.execute("SELECT detail FROM turn_boundaries WHERE semantic='nexent_submission_missing'").fetchone()
    assert "高血压" not in raw and seen["token"] not in raw
    assert json.loads(raw)["tool_calls"] == 0
    late = env.service.submit_fact_selection(seen["token"], ["f_hx_htn"])
    assert late["ok"] is False and late["error"] == "turn_cancelled"
    env.agent = select("f_hx_htn")
    retry = env.ask(sid, "有高血压吗", "r1")
    assert retry.status_code == 200
    replay = env.ask(sid, "有高血压吗", "r1")
    assert replay.json()["event"]["event_id"] == retry.json()["event"]["event_id"]
    assert len(env.stored_events(sid)) == 1


@pytest.mark.parametrize("terminal", ["final_answer", "error"])
@pytest.mark.parametrize("outcome", ["recovers", "twice", "rejected_tool", "no_rollback", "submitted"])
def test_single_patient_recovery_is_bounded_and_requires_empty_turn(tmp_path, monkeypatch, outcome, terminal):
    posts = []

    def agent(request, body, service):
        token = token_of(body)
        posts.append((request.headers["Idempotency-Key"], token))
        if outcome == "submitted" or (outcome == "recovers" and len(posts) == 2):
            assert service.submit_fact_selection(token, ["f_hx_htn"])["ok"]
        if outcome == "rejected_tool":
            assert not service.submit_fact_selection(token, ["f_hx_smoke"])["ok"]
        if outcome == "no_rollback":
            return httpx.Response(200, content=sse({"type": terminal, "content": "不可信文本"}))
        if terminal == "error" and (outcome == "submitted" or (outcome == "recovers" and len(posts) == 2)):
            return ok_response()
        return httpx.Response(200, content=sse(
            {"type": "model_attempt_control", "phase": "begin"},
            {"type": "model_attempt_control", "phase": "rollback"},
            {"type": terminal, "content": "不可信文本"},
        ))

    env = Env(tmp_path, monkeypatch, agent, patient_protocol="single")
    sid = env.new_session()
    response = env.ask(sid, "有高血压吗", "r1")
    if outcome in {"recovers", "submitted"}:
        assert response.status_code == 200 and response.json()["answer"] == "有高血压10年。"
        assert ("selection_retry_ms" in response.json()["timing"]["stages"]) == (outcome == "recovers")
        assert env.ask(sid, "有高血压吗", "r1").status_code == 200
        assert len(env.stored_events(sid)) == 1
    else:
        assert response.status_code == 502 and not env.stored_events(sid)
    assert len(posts) == (2 if outcome in {"recovers", "twice"} else 1)
    assert len(set(posts)) == 1


def test_timeout_registers_nothing_and_late_tool_calls_are_rejected(tmp_path, monkeypatch):
    seen = {}
    mode = {"timeout": True}

    def agent(request, body, service):
        if mode["timeout"]:
            seen["token"] = token_of(body)
            raise httpx.ReadTimeout("slow", request=request)
        return select("f_hx_htn")(request, body, service)

    env = Env(tmp_path, monkeypatch, agent)
    sid = env.new_session()
    response = env.ask(sid, "有高血压吗", "r1")
    assert response.status_code == 504
    assert env.stored_events(sid) == []
    assert env.repository.get(sid, "demo-integration").pending_request_hashes == {}
    late = env.service.submit_fact_selection(seen["token"], ["f_hx_htn"])
    assert late["ok"] is False and late["error"] == "turn_cancelled"
    mode["timeout"] = False
    retry = env.ask(sid, "有高血压吗", "r1")
    assert retry.status_code == 200
    assert len(env.stored_events(sid)) == 1


def test_connection_loss_midstream_registers_nothing(tmp_path, monkeypatch):
    def agent(request, body, service):
        service.get_turn_context(token_of(body))
        return httpx.Response(200, headers={"conversation_id": "7"}, stream=BrokenStream())

    env = Env(tmp_path, monkeypatch, agent)
    sid = env.new_session()
    response = env.ask(sid, "有高血压吗", "r1")
    assert response.status_code == 502
    assert env.stored_events(sid) == []
    assert env.stops == ["/nb/v1/chat/stop/7"]


@pytest.mark.parametrize(
    ("status", "expected"), [(401, 502), (403, 502), (500, 502), (400, 502), (429, 429)]
)
def test_platform_errors_map_without_leaking_credentials(tmp_path, monkeypatch, status, expected):
    env = Env(tmp_path, monkeypatch, lambda r, b, s: httpx.Response(status, json={"detail": f"{API_KEY} boom"}))
    sid = env.new_session()
    response = env.ask(sid, "有高血压吗", "r1")
    assert response.status_code == expected
    assert API_KEY not in response.text
    assert env.stored_events(sid) == []


def test_duplicate_request_replays_without_second_model_call(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch, select("f_hx_htn"))
    sid = env.new_session()
    first = env.ask(sid, "有高血压吗", "same")
    second = env.ask(sid, "有高血压吗", "same")
    assert first.json()["answer"] == second.json()["answer"]
    assert len(env.runs) == 1
    assert len(env.stored_events(sid)) == 1
    changed = env.ask(sid, "有糖尿病吗", "same")
    assert changed.status_code == 409
    assert len(env.runs) == 1


def test_ask_after_seal_is_rejected_before_any_model_call(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch)
    sid = env.new_session()
    sealed = env.client.post(f"/api/sessions/{sid}/seal", headers=env.headers, json={"request_id": "s1"})
    assert sealed.status_code == 200
    blocked = env.ask(sid, "有高血压吗", "r-after")
    assert blocked.status_code == 409
    assert env.runs == []


def test_other_owner_cannot_use_session(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch)
    sid = env.new_session()
    other = env.client.post(
        f"/api/sessions/{sid}/ask",
        headers={"X-Owner-Id": "demo-other"},
        json={"request_id": "x", "question": "有高血压吗"},
    )
    assert other.status_code == 404
    assert env.runs == []


def test_concurrent_change_during_model_call_discards_stale_answer(tmp_path, monkeypatch):
    holder = {}

    def agent(request, body, service):
        # While the model is "thinking" the student acts in another tab.
        env = holder["env"]
        env.client.post(
            f"/api/sessions/{holder['sid']}/action",
            headers=env.headers,
            json={"request_id": "other-tab", "action": "order_exam", "payload": {"exam_id": "ex_ecg"}},
        )
        result = service.get_turn_context(token_of(body))
        holder["context"] = result
        holder["selection"] = service.submit_fact_selection(token_of(body), ["f_hx_htn"])
        return ok_response()

    env = Env(tmp_path, monkeypatch, agent)
    holder["env"] = env
    holder["sid"] = env.new_session()
    response = env.ask(holder["sid"], "有高血压吗", "r1")
    assert holder["context"]["ok"] is False and holder["context"]["error"] == "state_changed"
    assert holder["selection"]["ok"] is False
    # The stale ask is rejected as a version conflict; only the other tab's action persists.
    assert response.status_code == 409
    events = env.stored_events(holder["sid"])
    assert [e.action.value for e in events] == ["order_exam"]


# ---------------------------------------------------------------------- token / tool boundary
def _issue(env: Env, sid: str, *, kind=PATIENT, version=0, ttl=60.0, mode="simulator"):
    session = env.repository.get(sid, "demo-integration")
    return env.runtime.turns.issue(
        kind=kind,
        owner_id="demo-integration",
        session_id=sid,
        case_id=session.case_id,
        case_version=session.case_version,
        request_id="r",
        state_version=version,
        question="有高血压吗",
        candidate_fact_ids=["f_hx_htn"],
        ttl_s=ttl,
        mode=mode,
    )


def test_turn_stats_aggregate_calls_latency_and_mode(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch)
    sid = env.new_session()
    turns = env.runtime.turns

    # A finalized turn with one ok and one failed tool call.
    turn, _token = _issue(env, sid, kind=PATIENT, mode="nexent")
    assert turns.submit(turn.turn_id, {"fact_ids": ["f_hx_htn"]})
    turns.record_call(turn.turn_id, "get_turn_context", ok=True)
    turns.record_call(turn.turn_id, "submit_fact_selection", ok=False, detail="rejected")
    assert turns.finalize(turn.turn_id)

    # An unfinalized turn with no calls.
    _issue(env, sid, kind=PATIENT, mode="simulator")

    stats = turns.stats()
    assert stats["coverage"].startswith("recorded trusted turns only")
    assert stats["turns_total"] == 2
    assert stats["by_adapter_mode"] == {"nexent": 1, "simulator": 1}
    assert stats["by_kind"] == {PATIENT: 2}
    assert stats["tool_calls_total"] == 2
    assert stats["tool_calls_failed"] == 1
    assert stats["tool_calls_failure_rate"] == 0.5
    assert stats["turn_completion"]["measured_count"] == 1
    assert stats["turn_completion"]["negative_count"] == 0
    assert stats["token_usage"] == "unknown" and stats["cost"] == "unknown"
    # The finalized turn carries the mode and a finalized_at timestamp.
    assert turns.get(turn.turn_id).mode == "nexent"
    assert turns.get(turn.turn_id).finalized_at is not None


def test_turn_stats_median_handles_empty_single_odd_even_and_negative(tmp_path, monkeypatch):
    import sqlite3

    counter = 0

    def store_with_intervals(intervals):
        # Fresh store per case (unique subdir) so empty/single/odd/even are independent.
        nonlocal counter
        case_dir = tmp_path / f"case{counter}"
        counter += 1
        env = Env(case_dir, monkeypatch)
        sid = env.new_session()
        turns = env.runtime.turns
        for created, finalized in intervals:
            turn, _ = _issue(env, sid, kind=PATIENT)
            assert turns.submit(turn.turn_id, {"fact_ids": ["f_hx_htn"]})
            assert turns.finalize(turn.turn_id)
            with sqlite3.connect(env.settings.integration_db_path) as db:
                db.execute("UPDATE turns SET created_at=?, finalized_at=? WHERE turn_id=?",
                           (created, finalized, turn.turn_id))
        return turns.stats()["turn_completion"]

    empty = store_with_intervals([])
    assert empty["measured_count"] == 0 and empty["negative_count"] == 0
    assert empty["min_ms"] is None and empty["median_ms"] is None and empty["max_ms"] is None

    single = store_with_intervals([(0.0, 2.5)])
    assert single["measured_count"] == 1
    assert single["median_ms"] == 2500 and single["min_ms"] == 2500 and single["max_ms"] == 2500

    odd = store_with_intervals([(0.0, 1.0), (0.0, 2.0), (0.0, 4.0)])
    assert odd["measured_count"] == 3
    assert odd["median_ms"] == 2000 and odd["min_ms"] == 1000 and odd["max_ms"] == 4000

    even = store_with_intervals([(0.0, 1.0), (0.0, 3.0)])
    assert even["measured_count"] == 2
    assert even["median_ms"] == 2000  # not the upper median 3000

    mixed = store_with_intervals([(0.0, 1.0), (0.0, 3.0), (5.0, 4.0)])
    assert mixed["measured_count"] == 2 and mixed["negative_count"] == 1
    assert mixed["median_ms"] == 2000 and mixed["min_ms"] == 1000 and mixed["max_ms"] == 3000


def test_turn_stats_read_only_and_missing_path(tmp_path, monkeypatch):
    import sqlite3

    from app.integration.turns import read_stats

    env = Env(tmp_path, monkeypatch)
    sid = env.new_session()
    turns = env.runtime.turns
    turn, _ = _issue(env, sid, kind=PATIENT)
    turns.submit(turn.turn_id, {"fact_ids": ["f_hx_htn"]})
    turns.finalize(turn.turn_id)

    result = read_stats(env.settings.integration_db_path)
    assert result["ok"] is True
    assert result["stats"]["turns_total"] == 1
    assert "schema_note" not in result["stats"]

    # Missing path -> explicit failure and no file/dir is created.
    missing = tmp_path / "does-not-exist" / "integration.db"
    result = read_stats(missing)
    assert result["ok"] is False
    assert not missing.exists()

    # Old store predating the observability columns -> compatible result + schema note, not migrated.
    old_path = tmp_path / "old.db"
    db = sqlite3.connect(old_path)
    db.executescript(
        """
        CREATE TABLE turns (
            turn_id TEXT PRIMARY KEY, secret_hash TEXT NOT NULL, kind TEXT NOT NULL,
            owner_id TEXT NOT NULL, session_id TEXT NOT NULL, case_id TEXT NOT NULL,
            case_version INTEGER NOT NULL, request_id TEXT NOT NULL, state_version INTEGER NOT NULL,
            question TEXT NOT NULL, candidates_json TEXT NOT NULL, status TEXT NOT NULL,
            expires_at REAL NOT NULL, submission_json TEXT, cancel_reason TEXT, created_at REAL NOT NULL
        );
        CREATE TABLE turn_calls (
            call_id INTEGER PRIMARY KEY AUTOINCREMENT, turn_id TEXT NOT NULL,
            tool TEXT NOT NULL, ok INTEGER NOT NULL, detail TEXT NOT NULL, at REAL NOT NULL
        );
        """
    )
    db.execute(
        "INSERT INTO turns(turn_id, secret_hash, kind, owner_id, session_id, case_id, case_version, "
        "request_id, state_version, question, candidates_json, status, expires_at, created_at) "
        "VALUES ('t1','h','patient','o','s','c',1,'r',0,'q','[]','open',0.0,0.0)"
    )
    db.commit()
    db.close()

    result = read_stats(old_path)
    assert result["ok"] is True
    assert result["stats"]["turns_total"] == 1
    assert result["stats"]["by_adapter_mode"] == {"unknown": 1}
    assert "schema_note" in result["stats"]

    # read_stats did not migrate the old store.
    db = sqlite3.connect(old_path)
    columns = {row[1] for row in db.execute("PRAGMA table_info(turns)")}
    db.close()
    assert "finalized_at" not in columns and "mode" not in columns


def test_read_stats_reports_corrupt_and_incomplete_stores(tmp_path):
    import sqlite3

    from app.integration.turns import read_stats

    # A non-SQLite file is reported as corrupted, never as empty data, and leaks no path/detail.
    text_db = tmp_path / "text.db"
    text_db.write_text("this is not a database", encoding="utf-8")
    result = read_stats(text_db)
    assert result["ok"] is False and result["reason"] == "corrupted"
    assert str(text_db) not in result["error"]

    # A store with `turns` but no `turn_calls` is reported as incomplete.
    no_calls = tmp_path / "no_calls.db"
    db = sqlite3.connect(no_calls)
    db.execute(
        "CREATE TABLE turns (turn_id TEXT PRIMARY KEY, secret_hash TEXT, kind TEXT, owner_id TEXT, "
        "session_id TEXT, case_id TEXT, case_version INTEGER, request_id TEXT, state_version INTEGER, "
        "question TEXT, candidates_json TEXT, status TEXT, expires_at REAL, submission_json TEXT, "
        "cancel_reason TEXT, created_at REAL, finalized_at REAL, mode TEXT)"
    )
    db.commit()
    db.close()
    result = read_stats(no_calls)
    assert result["ok"] is False and result["reason"] == "incomplete"

    # A valid store reports ok with empty stats (no turns recorded yet).
    normal = tmp_path / "normal.db"
    db = sqlite3.connect(normal)
    db.executescript(
        """
        CREATE TABLE turns (turn_id TEXT PRIMARY KEY, secret_hash TEXT, kind TEXT, owner_id TEXT,
            session_id TEXT, case_id TEXT, case_version INTEGER, request_id TEXT, state_version INTEGER,
            question TEXT, candidates_json TEXT, status TEXT, expires_at REAL, submission_json TEXT,
            cancel_reason TEXT, created_at REAL, finalized_at REAL, mode TEXT);
        CREATE TABLE turn_calls (call_id INTEGER PRIMARY KEY AUTOINCREMENT, turn_id TEXT,
            tool TEXT, ok INTEGER, detail TEXT, at REAL);
        """
    )
    db.commit()
    db.close()
    result = read_stats(normal)
    assert result["ok"] is True and result["stats"]["turns_total"] == 0


def test_turn_store_concurrent_init_on_old_schema(tmp_path):
    import concurrent.futures
    import sqlite3

    from app.integration.turns import TurnStore

    # An old store (pre-observability columns) shared by API and MCP processes.
    old_path = tmp_path / "old.db"
    db = sqlite3.connect(old_path)
    db.executescript(
        """
        CREATE TABLE turns (
            turn_id TEXT PRIMARY KEY, secret_hash TEXT NOT NULL, kind TEXT NOT NULL,
            owner_id TEXT NOT NULL, session_id TEXT NOT NULL, case_id TEXT NOT NULL,
            case_version INTEGER NOT NULL, request_id TEXT NOT NULL, state_version INTEGER NOT NULL,
            question TEXT NOT NULL, candidates_json TEXT NOT NULL, status TEXT NOT NULL,
            expires_at REAL NOT NULL, submission_json TEXT, cancel_reason TEXT, created_at REAL NOT NULL
        );
        CREATE TABLE turn_calls (
            call_id INTEGER PRIMARY KEY AUTOINCREMENT, turn_id TEXT NOT NULL,
            tool TEXT NOT NULL, ok INTEGER NOT NULL, detail TEXT NOT NULL, at REAL NOT NULL
        );
        """
    )
    db.execute(
        "INSERT INTO turns(turn_id, secret_hash, kind, owner_id, session_id, case_id, case_version, "
        "request_id, state_version, question, candidates_json, status, expires_at, created_at) "
        "VALUES ('t1','h','patient','o','s','c',1,'r',0,'q','[]','open',0.0,0.0)"
    )
    db.commit()
    db.close()

    def init():
        TurnStore(old_path)

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(lambda _: init(), range(8)))

    # The columns exist exactly once and the original row survived.
    db = sqlite3.connect(old_path)
    columns = {row[1] for row in db.execute("PRAGMA table_info(turns)")}
    row = db.execute("SELECT mode FROM turns WHERE turn_id='t1'").fetchone()
    db.close()
    assert "finalized_at" in columns and "mode" in columns
    assert row[0] == "unknown"


def test_teacher_observability_is_permission_isolated_and_read_only(tmp_path, monkeypatch):
    from app.accounts import AccountStore

    env = Env(tmp_path, monkeypatch, select("f_hx_htn"))
    sid = env.new_session()
    assert env.ask(sid, "有高血压吗", "r1").status_code == 200
    monkeypatch.setenv("APP_AUTH_MODE", "local")
    accounts = AccountStore(tmp_path / "accounts.db")
    monkeypatch.setattr(main, "ACCOUNTS", accounts)
    teacher_id = accounts.create("teachera", "Ta-Pass-2026", "teacher", "老师甲")

    # Students/owners and anonymous callers are rejected.
    assert env.client.get("/api/teacher/observability", headers=env.headers).status_code in (401, 403)
    assert env.client.get("/api/teacher/observability", headers={}).status_code in (401, 403)

    # A teacher with no classes sees an empty scoped aggregate, not the full library.
    login = env.client.post("/api/auth/login", json={"username": "teachera", "password": "Ta-Pass-2026"})
    headers = {"Authorization": "Bearer " + login.json()["token"]}
    res = env.client.get("/api/teacher/observability", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["stats"]["turns_total"] == 0
    assert body["stats"]["token_usage"] == "unknown" and body["stats"]["cost"] == "unknown"


def test_teacher_observability_scopes_to_own_class_members(tmp_path, monkeypatch):
    from app.accounts import AccountStore
    from app.roster import RosterStore

    env = Env(tmp_path, monkeypatch, select("f_hx_htn"))
    monkeypatch.setenv("APP_AUTH_MODE", "local")
    accounts = AccountStore(tmp_path / "accounts.db")
    monkeypatch.setattr(main, "ACCOUNTS", accounts)

    ta = accounts.create("teachera", "Ta-Pass-2026", "teacher", "老师甲")
    tb = accounts.create("teacherb", "Tb-Pass-2026", "teacher", "老师乙")
    roster = RosterStore(accounts)
    class_a = roster.create_class(ta, "甲班")
    class_b = roster.create_class(tb, "乙班")
    roster.add_students(class_a["id"], ta, [{"username": "s001", "display_name": "学生一"}])
    roster.add_students(class_b["id"], tb, [{"username": "s002", "display_name": "学生二"},
                                            {"username": "s003", "display_name": "学生三"}])

    def add_turn(owner_id, rid):
        turn, _ = env.runtime.turns.issue(
            kind=PATIENT, owner_id=owner_id, session_id=f"ses-{rid}", case_id="CASE-001",
            case_version=1, request_id=rid, state_version=0, question="有高血压吗",
            candidate_fact_ids=["f_hx_htn"], mode="nexent",
        )
        env.runtime.turns.record_call(turn.turn_id, "get_turn_context", ok=True)
        env.runtime.turns.record_call(turn.turn_id, "submit_fact_selection", ok=True)
        env.runtime.turns.submit(turn.turn_id, {"fact_ids": ["f_hx_htn"]})
        env.runtime.turns.finalize(turn.turn_id)

    add_turn(accounts.find("s001")["id"], "r1")
    add_turn(accounts.find("s002")["id"], "r2")
    add_turn(accounts.find("s003")["id"], "r3")

    def login(username, password):
        res = env.client.post("/api/auth/login", json={"username": username, "password": password})
        assert res.status_code == 200, res.text
        return {"Authorization": "Bearer " + res.json()["token"]}

    a = env.client.get("/api/teacher/observability", headers=login("teachera", "Ta-Pass-2026")).json()
    b = env.client.get("/api/teacher/observability", headers=login("teacherb", "Tb-Pass-2026")).json()

    # Each teacher sees only their own class members' turns; tool calls follow the same scope.
    assert a["ok"] is True and a["stats"]["turns_total"] == 1
    assert b["ok"] is True and b["stats"]["turns_total"] == 2
    assert a["stats"]["tool_calls_total"] == 2
    assert b["stats"]["tool_calls_total"] == 4


def test_observability_roster_failure_is_unavailable_not_empty(tmp_path, monkeypatch):
    from app.accounts import AccountStore

    env = Env(tmp_path, monkeypatch, select("f_hx_htn"))
    monkeypatch.setenv("APP_AUTH_MODE", "local")
    accounts = AccountStore(tmp_path / "accounts.db")
    monkeypatch.setattr(main, "ACCOUNTS", accounts)
    accounts.create("teachera", "Ta-Pass-2026", "teacher", "老师甲")

    class BrokenRoster:
        def classes(self, teacher_id):
            raise RuntimeError("roster store corrupted")

    # A broken roster must be reported as "statistics unavailable", not silently as "no class".
    monkeypatch.setattr(main, "roster_for", lambda accounts: BrokenRoster())
    login = env.client.post("/api/auth/login", json={"username": "teachera", "password": "Ta-Pass-2026"})
    headers = {"Authorization": "Bearer " + login.json()["token"]}
    res = env.client.get("/api/teacher/observability", headers=headers)
    assert res.status_code == 503


def test_teacher_export_is_scoped_and_deidentified(tmp_path, monkeypatch):
    import json as _json

    from app.accounts import AccountStore
    from app.export import ExportAudit
    from app.models import ActionKind, Event, ScoreItem, ScoreSnapshot, SessionState
    from app.roster import RosterStore

    env = Env(tmp_path, monkeypatch, select("f_hx_htn"))
    monkeypatch.setenv("APP_AUTH_MODE", "local")
    accounts = AccountStore(tmp_path / "accounts.db")
    monkeypatch.setattr(main, "ACCOUNTS", accounts)
    audit = ExportAudit(tmp_path / "accounts.db")
    monkeypatch.setattr(main, "EXPORT_AUDIT", audit)

    ta = accounts.create("teachera", "Ta-Pass-2026", "teacher", "老师甲")
    tb = accounts.create("teacherb", "Tb-Pass-2026", "teacher", "老师乙")
    roster = RosterStore(accounts)
    ca = roster.create_class(ta, "甲班")
    cb = roster.create_class(tb, "乙班")
    student_created = roster.add_students(ca["id"], ta, [{"username": "s001", "display_name": "学生一"}])[0]
    roster.add_students(cb["id"], tb, [{"username": "s002", "display_name": "学生二"}])
    s1 = accounts.find("s001")["id"]
    s2 = accounts.find("s002")["id"]

    case = main.CASE_STORE.get_by_public_id("CASE-001")
    case_id, case_version = case.case_id, case.version

    def save_state(owner_id, mark):
        env.repository.create(SessionState(
            session_id=f"sid-{owner_id}",
            owner_id=owner_id,
            case_id=case_id,
            case_version=case_version,
            events=[Event(request_id="req-internal", seq=1, actor="student", action=ActionKind.ASK,
                          intent=f"我的手机号 13800001111 {mark}", payload={},
                          result={"answer": "有高血压10年。", "fact_ids": ["f_hx_htn"]},
                          sim_time=0, state_before={}, state_after={})],
            case_notes=f"姓名张三 {mark}",
            score_snapshot=ScoreSnapshot(session_id=f"sid-{owner_id}", seal_seq=1, total_score=1.0,
                                         max_score=5.0, status="complete",
                                         items=[ScoreItem(item_id="i1", stage="病史采集", hit=True,
                                                          score=1.0, max_score=1.0,
                                                          evidence_event_ids=[], reason="命中")]),
        ))

    save_state(s1, "AAA")
    save_state(s2, "BBB")

    def login(u, p):
        r = env.client.post("/api/auth/login", json={"username": u, "password": p})
        assert r.status_code == 200, r.text
        return {"Authorization": "Bearer " + r.json()["token"]}

    # Student and anonymous callers are rejected.
    first_login = login("s001", student_created["temporary_password"])
    changed = env.client.post("/api/auth/password", headers=first_login,
                              json={"current_password": student_created["temporary_password"],
                                    "new_password": "S001-Pass-2026"})
    assert changed.status_code == 200
    student_headers = {"Authorization": "Bearer " + changed.json()["token"]}
    assert env.client.post("/api/teacher/export", headers=student_headers, json={}).status_code == 403
    assert env.client.post("/api/teacher/export", headers={}, json={}).status_code in (401, 403)

    ta_headers = login("teachera", "Ta-Pass-2026")
    tb_headers = login("teacherb", "Tb-Pass-2026")

    # Teacher A exports their own class (no class_id -> all owned) -> only s001's record.
    a = env.client.post("/api/teacher/export", headers=ta_headers, json={}).json()
    assert a["ok"] is True and a["record_count"] == 1
    blob = _json.dumps(a["records"], ensure_ascii=False)
    for forbidden in ("s001", "s002", "sid-", "req-internal", "13800001111", "张三", "有高血压", "我的手机号", "AAA", "BBB"):
        assert forbidden not in blob, forbidden
    rec = a["records"][0]
    assert rec["export_index"] == 1
    assert rec["events"][0]["action"] == "ask"
    assert rec["score"]["items"][0]["stage"] == "病史采集"

    # Teacher B sees only their own student's record.
    b = env.client.post("/api/teacher/export", headers=tb_headers, json={}).json()
    assert b["ok"] is True and b["record_count"] == 1

    # Tampered class id (B's class requested by A) is rejected, not leaked.
    assert env.client.post("/api/teacher/export", headers=ta_headers, json={"class_id": cb["id"]}).status_code == 404

    # Audit records success and rejection, and never stores the removed identity strings.
    audit_rows = audit.recent()
    assert any(r["result"] == "success" and r["record_count"] == 1 for r in audit_rows)
    assert any(r["result"] == "rejected" for r in audit_rows)
    audit_blob = _json.dumps(audit_rows, ensure_ascii=False)
    assert "13800001111" not in audit_blob and "张三" not in audit_blob and "sid-" not in audit_blob

    # Original trainings are unchanged (the export is read-only).
    assert env.repository.get(f"sid-{s1}", s1).case_notes == "姓名张三 AAA"
    assert env.repository.get(f"sid-{s2}", s2).case_notes == "姓名张三 BBB"


def test_tokens_are_bound_and_unforgeable(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch)
    sid = env.new_session()
    turn, token = _issue(env, sid)
    assert env.service.get_turn_context(token)["ok"]
    for bad in ("", "nodot", turn.turn_id + ".wrong", "other." + token.split(".")[1], "x" * 300):
        result = env.service.get_turn_context(bad)
        assert result["ok"] is False and result["error"] == "invalid_token"
    wrong_kind = env.service.get_sealed_review(token)
    assert wrong_kind["ok"] is False and wrong_kind["error"] == "wrong_kind"
    # The token is stored only as a hash.
    import sqlite3

    raw = sqlite3.connect(env.settings.integration_db_path).execute("SELECT secret_hash FROM turns").fetchone()[0]
    assert token.split(".")[1] not in raw


def test_tool_signatures_never_accept_authoritative_fields():
    import asyncio
    from fastmcp import Client

    from app.mcp_server import build_mcp

    class Dummy:
        def __getattr__(self, name):
            raise AssertionError("tools must not be invoked here")

    async def collect():
        async with Client(build_mcp(Dummy())) as client:
            return {tool.name: set(tool.input_schema["properties"]) for tool in await client.list_tools()}

    tools = asyncio.run(collect())
    assert tools == {
        "get_turn_context": {"turn_token"},
        "submit_fact_selection": {"turn_token", "fact_ids"},
        "get_sealed_review": {"turn_token"},
        "search_teaching_basis": {"turn_token", "query", "stage"},
        "submit_feedback": {"turn_token", "items", "use_stage_basis"},
    }
    forbidden = {"session_id", "owner_id", "case_id", "case_version", "score", "facts", "hidden_diagnosis"}
    assert not forbidden & set().union(*tools.values())


def test_mcp_protocol_roundtrip_matches_service(tmp_path, monkeypatch):
    import asyncio
    from fastmcp import Client

    from app.mcp_server import build_mcp

    env = Env(tmp_path, monkeypatch)
    sid = env.new_session()
    turn, token = _issue(env, sid)

    async def run():
        async with Client(build_mcp(env.service)) as client:
            context = await client.call_tool("get_turn_context", {"turn_token": token})
            bad = await client.call_tool("submit_fact_selection", {"turn_token": token, "fact_ids": ["f_hx_dm"]})
            good = await client.call_tool("submit_fact_selection", {"turn_token": token, "fact_ids": ["f_hx_htn"]})
            return context.data, bad.data, good.data

    context, bad, good = asyncio.run(run())
    assert context["candidates"] == [{"fact_id": "f_hx_htn", "content": "有高血压10年。"}]
    assert bad["error"] == "unauthorized_fact"
    assert good["ok"] is True
    assert env.runtime.turns.get(turn.turn_id).submission == {"fact_ids": ["f_hx_htn"]}


def test_expired_state_changed_and_sealed_turns_are_refused(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch)
    sid = env.new_session()
    _, expired = _issue(env, sid, ttl=-1.0)
    assert env.service.get_turn_context(expired)["error"] == "turn_expired"
    # state version differs from the one recorded on the turn
    _, stale = _issue(env, sid, version=5)
    assert env.service.get_turn_context(stale)["error"] == "state_changed"
    _, live = _issue(env, sid, version=0)
    env.client.post(f"/api/sessions/{sid}/seal", headers=env.headers, json={"request_id": "s"})
    assert env.service.get_turn_context(live)["ok"] is False
    # After sealing the same session cannot receive new patient turns' selections either.
    _, after = _issue(env, sid, version=0)
    assert env.service.submit_fact_selection(after, ["f_hx_htn"])["error"] == "session_sealed"


def test_new_turn_supersedes_old_one_and_repeated_misuse_cancels(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch)
    sid = env.new_session()
    _, first = _issue(env, sid)
    _, second = _issue(env, sid)
    assert env.service.get_turn_context(first)["error"] == "turn_cancelled"
    assert env.service.get_turn_context(second)["ok"]
    for _ in range(3):
        assert env.service.submit_fact_selection(second, ["f_hx_dm"])["error"] == "unauthorized_fact"
    assert env.service.submit_fact_selection(second, ["f_hx_htn"])["error"] == "turn_cancelled"


def test_only_one_concurrent_selection_wins(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch)
    sid = env.new_session()
    _, token = _issue(env, sid)
    results = []
    barrier = threading.Barrier(6)

    def worker():
        barrier.wait()
        results.append(env.service.submit_fact_selection(token, ["f_hx_htn"])["ok"])

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(True) == 1


def test_turn_store_tokens_do_not_cross_sessions(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch)
    a, b = env.new_session(), env.new_session()
    turn_a, token_a = _issue(env, a)
    turn_b, token_b = _issue(env, b)
    assert env.runtime.turns.resolve(token_a, kind=PATIENT).session_id == a
    assert env.runtime.turns.resolve(token_b, kind=PATIENT).session_id == b
    with pytest.raises(TurnError):
        env.runtime.turns.resolve(token_a.split(".")[0] + "." + token_b.split(".")[1], kind=PATIENT)


# -------------------------------------------------------------------------- feedback chain
def _play_and_seal(env: Env, *, wait_minutes=5) -> str:
    sid = env.new_session()
    assert env.ask(sid, "疼痛是什么性质", "q1").status_code == 200
    for rid, action, payload in (
        ("o1", "order_exam", {"exam_id": "ex_ecg"}),
        ("w1", "wait", {"minutes": wait_minutes}),
        ("d1", "submit_diagnosis", {"diagnosis": "STEMI"}),
        ("t1", "execute_treatment", {"treatment_id": "reperfusion_pathway", "confirm_execution": True}),
    ):
        res = env.client.post(
            f"/api/sessions/{sid}/action", headers=env.headers, json={"request_id": rid, "action": action, "payload": payload}
        )
        assert res.status_code == 200, res.text
    sealed = env.client.post(f"/api/sessions/{sid}/seal", headers=env.headers, json={"request_id": "seal"})
    assert sealed.status_code == 200
    return sid


def feedback_agent(items_factory=None, record=None):
    def agent(request, body, service):
        assert "search_teaching_basis" in body["query"]
        assert "knowledge_base_search" not in body["query"]
        token = token_of(body)
        review = service.get_sealed_review(token)
        assert review["ok"], review
        assert set(review["stage_basis"]) == set(FEEDBACK_STAGES)
        for stage, entry in review["stage_basis"].items():
            assert stage in service.knowledge.entries[entry["basis_id"]].stages
        assert "diagnosis" not in review["submissions"]
        assert all("diagnosis" not in event for event in review["events"])
        assert all(item["description"] == "诊断结论" for item in review["score"]["items"] if item["stage"] == "诊断")
        basis = service.search_teaching_basis(token, "心电图 优先 检查选择", "检查选择")
        assert basis["ok"] and basis["results"]
        assert all("检查选择" in entry["stages"] for entry in basis["results"])
        grouped = service.search_teaching_basis(token, "病史 检查 鉴别 诊断 治疗 反馈")
        assert set(grouped["stage_basis"]) == set(FEEDBACK_STAGES)
        for stage, entry in grouped["stage_basis"].items():
            assert stage in service.knowledge.entries[entry["basis_id"]].stages
        event_ids = [e["event_id"] for e in review["events"]]
        items = (
            items_factory(review, basis, event_ids)
            if items_factory
            else [
                {
                    "stage": stage,
                    "comment": "请结合已记录的操作与本环节评分复核训练过程。",
                    "improvement": "回看本环节事件，补充尚未采集或记录的依据。",
                    "evidence_event_ids": [event_ids[1]],
                    "basis_ids": ["kb_feedback_principles"],
                }
                for stage in FEEDBACK_STAGES
            ]
        )
        if record is not None:
            record.append(service.submit_feedback(token, items))
        else:
            service.submit_feedback(token, items)
        return ok_response("反馈已提交")

    return agent


def test_feedback_chain_is_independent_after_seal_and_idempotent(tmp_path, monkeypatch):
    results = []
    env = Env(tmp_path, monkeypatch, None)
    env.agent = lambda r, b, s: select("f_pain_character")(r, b, s) if b["agent_name"] == "digital_patient" else feedback_agent(record=results)(r, b, s)
    sid = _play_and_seal(env)
    before = env.repository.get(sid, "demo-integration").model_dump_json()
    assert env.client.get(f"/api/sessions/{sid}/feedback", headers=env.headers).status_code == 404
    first = env.client.post(f"/api/sessions/{sid}/feedback", headers=env.headers, json={"request_id": "f1"})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["source"] == "nexent"
    assert body["review_status"] == "pending_teacher_review" and body["items"] == []
    stored = env.runtime.feedback_store.get(sid, "demo-integration")
    assert [item["stage"] for item in stored["items"]] == list(FEEDBACK_STAGES)
    assert results == [{"ok": True, "accepted_items": 5}]
    again = env.client.post(f"/api/sessions/{sid}/feedback", headers=env.headers, json={"request_id": "f2"})
    assert again.json() == body
    fetched = env.client.get(f"/api/sessions/{sid}/feedback", headers=env.headers)
    assert fetched.json() == body
    assert len([r for r in env.runs if r["agent_name"] == "feedback_reviewer"]) == 1
    # Sealed record, including the score snapshot, is untouched by feedback generation.
    assert env.repository.get(sid, "demo-integration").model_dump_json() == before
    text = json.dumps(body, ensure_ascii=False)
    assert HIDDEN not in text and "turn_token" not in text and API_KEY not in text


def test_feedback_rejected_before_seal(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch)
    sid = env.new_session()
    response = env.client.post(f"/api/sessions/{sid}/feedback", headers=env.headers, json={"request_id": "f"})
    assert response.status_code == 409
    assert env.runs == []
    session = env.repository.get(sid, "demo-integration")
    _, token = env.runtime.turns.issue(
        kind=FEEDBACK, owner_id="demo-integration", session_id=sid, case_id=session.case_id,
        case_version=session.case_version, request_id="f", state_version=0,
    )
    assert env.service.get_sealed_review(token)["error"] == "not_sealed"


@pytest.mark.parametrize("mode", ["nexnet", "bogus"])
def test_feedback_invalid_mode_never_falls_back_to_local_rules(tmp_path, monkeypatch, mode):
    env = Env(tmp_path, monkeypatch, agent=select("f_pain_character"))
    sid = _play_and_seal(env)
    before = env.repository.get(sid, "demo-integration").model_dump_json()
    calls_before = len(env.runs)
    env.runtime.__dict__["settings"] = settings_for(tmp_path, mode=mode)
    endpoint = f"/api/sessions/{sid}/feedback"
    response = env.client.post(endpoint, headers=env.headers, json={"request_id": "invalid-mode"})
    assert response.status_code == 502
    assert env.runtime.feedback_store.get(sid, "demo-integration") is None
    assert len(env.runs) == calls_before
    assert env.repository.get(sid, "demo-integration").model_dump_json() == before


@pytest.mark.parametrize(
    "mutate",
    [
        lambda item, ids: item.update(score=10),
        lambda item, ids: item.update(evidence_event_ids=["not-an-event"]),
        lambda item, ids: item.update(basis_ids=["kb_unknown"]),
        lambda item, ids: item.update(stage="不存在的环节"),
        lambda item, ids: item.update(comment="正确诊断是" + HIDDEN),
        lambda item, ids: item.update(comment="x" * 601),
        lambda item, ids: item.update(improvement="请使用 api_key 访问"),
    ],
)
def test_feedback_validation_rejects_unsafe_items(tmp_path, monkeypatch, mutate):
    outcome = []

    def factory(review, basis, ids):
        item = {
            "stage": "诊断",
            "comment": "诊断结论明确。",
            "improvement": "补充心电图依据。",
            "evidence_event_ids": [ids[-3]],
            "basis_ids": [basis["results"][0]["basis_id"]],
        }
        mutate(item, ids)
        return [item if stage == "诊断" else {
            "stage": stage, "comment": "复核本环节训练记录。", "improvement": "补充可核对的依据。",
            "evidence_event_ids": [], "basis_ids": ["kb_feedback_principles"],
        } for stage in FEEDBACK_STAGES]

    env = Env(tmp_path, monkeypatch, None)
    env.agent = lambda r, b, s: select("f_pain_character")(r, b, s) if b["agent_name"] == "digital_patient" else feedback_agent(factory, outcome)(r, b, s)
    sid = _play_and_seal(env)
    response = env.client.post(f"/api/sessions/{sid}/feedback", headers=env.headers, json={"request_id": "f"})
    assert outcome and outcome[0]["ok"] is False and outcome[0]["error"] == "invalid_feedback"
    assert response.status_code == 502
    assert env.client.get(f"/api/sessions/{sid}/feedback", headers=env.headers).status_code == 404


def test_feedback_failure_stores_nothing_and_can_be_retried(tmp_path, monkeypatch):
    mode = {"fail": True}
    env = Env(tmp_path, monkeypatch, None)

    def agent(request, body, service):
        if body["agent_name"] == "digital_patient":
            return select("f_pain_character")(request, body, service)
        if mode["fail"]:
            raise httpx.ReadTimeout("slow", request=request)
        return feedback_agent()(request, body, service)

    env.agent = agent
    sid = _play_and_seal(env)
    failed = env.client.post(f"/api/sessions/{sid}/feedback", headers=env.headers, json={"request_id": "f"})
    assert failed.status_code == 504
    assert env.client.get(f"/api/sessions/{sid}/feedback", headers=env.headers).status_code == 404
    mode["fail"] = False
    retry = env.client.post(f"/api/sessions/{sid}/feedback", headers=env.headers, json={"request_id": "f"})
    assert retry.status_code == 200


def test_feedback_other_owner_is_denied(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch, None, mode="simulator")
    sid = _play_and_seal(env)
    response = env.client.post(
        f"/api/sessions/{sid}/feedback", headers={"X-Owner-Id": "demo-other"}, json={"request_id": "f"}
    )
    assert response.status_code == 404


def test_simulator_feedback_is_deterministic_and_labelled_local(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch, None, mode="simulator")
    sid = _play_and_seal(env)
    response = env.client.post(f"/api/sessions/{sid}/feedback", headers=env.headers, json={"request_id": "f"})
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "local_rules"
    assert {item["stage"] for item in body["items"]} == {"病史采集", "检查选择", "鉴别诊断", "诊断", "治疗"}
    assert env.runs == []
    assert HIDDEN not in json.dumps(body, ensure_ascii=False)


# --------------------------------------------------------------------------- client protocol
def make_client(tmp_path, handler) -> NexentClient:
    return NexentClient(settings_for(tmp_path), httpx.MockTransport(handler))


@pytest.mark.parametrize("status,event,kind", [(403, None, "auth"), (200, "run_error", "rejected")])
def test_nexent_rejection_log_omits_remote_error_text(tmp_path, caplog, status, event, kind):
    remote_detail = "private-provider-error"
    if event:
        payload = json.dumps({"type": event, "content": remote_detail})
        response = httpx.Response(status, text=f"data: {payload}\n\n")
    else:
        response = httpx.Response(status, text=remote_detail)
    client = make_client(tmp_path, lambda _: response)
    with pytest.raises(NexentError) as raised:
        client.run(agent_name="agent", query="private-query")
    assert raised.value.kind == kind
    assert f"kind={kind} http_status={status} error_event={event}" in caplog.text
    assert remote_detail not in caplog.text
    assert "private-query" not in caplog.text


def test_client_complete_and_delta_modes(tmp_path):
    complete = make_client(
        tmp_path,
        lambda r: httpx.Response(
            200,
            content=sse({"type": "final_answer", "answer_phase": "delta", "content": "你"},
                        {"type": "final_answer", "answer_phase": "delta", "content": "好"},
                        {"type": "final_answer", "answer_phase": "complete", "content": ""}),
        ),
    ).run(agent_name="a", query="q")
    assert complete.final_text == "你好"
    revised = make_client(
        tmp_path,
        lambda r: httpx.Response(
            200,
            content=sse({"type": "final_answer", "answer_phase": "delta", "content": "草"},
                        {"type": "final_answer", "answer_phase": "complete", "content": "终稿"}),
        ),
    ).run(agent_name="a", query="q")
    assert revised.final_text == "终稿"


def test_client_sends_idempotency_key_and_never_retries(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(500)

    client = make_client(tmp_path, handler)
    with pytest.raises(NexentError) as raised:
        client.run(agent_name="a", query="q", idempotency_key="k1")
    assert raised.value.kind == "unavailable"
    assert len(calls) == 1
    assert calls[0].headers["idempotency-key"] == "k1"
    assert API_KEY not in str(raised.value)


@pytest.mark.parametrize(
    ("content", "kind"),
    [
        (sse({"type": "model_output_thinking", "content": "x"}), "protocol"),
        (sse({"type": "error", "content": "boom"}), "rejected"),
        (b"", "protocol"),
    ],
)
def test_client_requires_a_final_answer(tmp_path, content, kind):
    client = make_client(tmp_path, lambda r: httpx.Response(200, content=content))
    with pytest.raises(NexentError) as raised:
        client.run(agent_name="a", query="q")
    assert raised.value.kind == kind


def test_client_conflict_header_is_not_retried(tmp_path):
    client = make_client(tmp_path, lambda r: httpx.Response(200, headers={"x-stream-status": "conflict"}, content=b""))
    with pytest.raises(NexentError) as raised:
        client.run(agent_name="a", query="q")
    assert raised.value.kind == "conflict"


def test_client_requires_configuration(tmp_path):
    with pytest.raises(NexentError):
        NexentClient(settings_for(tmp_path, nexent_api_key=""))
    with pytest.raises(NexentError):
        make_client(tmp_path, lambda r: httpx.Response(200)).run(agent_name="", query="q")


def test_unconfigured_nexent_mode_fails_closed(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch, None)
    env.runtime.__dict__["settings"] = settings_for(tmp_path, nexent_api_key="")
    sid = env.new_session()
    response = env.ask(sid, "有高血压吗", "r1")
    assert response.status_code == 502
    assert env.stored_events(sid) == []
    env.runtime.__dict__["settings"] = settings_for(tmp_path, mode="bogus")
    assert env.ask(sid, "有高血压吗", "r2").status_code == 502


def test_settings_validation(monkeypatch):
    monkeypatch.setenv("NEXENT_TOTAL_TIMEOUT_S", "abc")
    with pytest.raises(ValueError):
        IntegrationSettings.from_env()
    monkeypatch.setenv("NEXENT_TOTAL_TIMEOUT_S", "-1")
    with pytest.raises(ValueError):
        IntegrationSettings.from_env()
    monkeypatch.setenv("NEXENT_TOTAL_TIMEOUT_S", "30")
    monkeypatch.setenv("NEXENT_MODE", " NEXENT ")
    assert IntegrationSettings.from_env().uses_nexent
    monkeypatch.setenv("NEXENT_FEEDBACK_PROTOCOL", "compact")
    assert IntegrationSettings.from_env().feedback_protocol == "compact"
    monkeypatch.setenv("NEXENT_FEEDBACK_PROTOCOL", "unknown")
    with pytest.raises(ValueError, match="NEXENT_FEEDBACK_PROTOCOL"):
        IntegrationSettings.from_env()


# ------------------------------------------------------------------------- MCP transport auth
def test_bearer_gate_requires_service_token():
    from app.mcp_server import BearerGate

    seen = []

    async def inner(scope, receive, send):
        seen.append(scope["type"])
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    client = TestClient(BearerGate(inner, "t" * 32))
    assert client.post("/mcp").status_code == 401
    assert client.post("/mcp", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.post("/mcp", headers={"Authorization": "Basic " + "t" * 32}).status_code == 401
    assert seen == []
    assert client.post("/mcp", headers={"Authorization": "Bearer " + "t" * 32}).status_code == 200
    with pytest.raises(ValueError):
        BearerGate(inner, "")
    with pytest.raises(ValueError):
        BearerGate(inner, "short")


def test_mcp_http_app_requires_token_and_serves_tools(tmp_path, monkeypatch):
    from app.mcp_server import BearerGate, build_mcp

    env = Env(tmp_path, monkeypatch)
    app = BearerGate(build_mcp(env.service).http_app(path="/mcp", transport="streamable-http"), "t" * 32)
    with TestClient(app) as client:
        init = {
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}},
        }
        accept = {"Accept": "application/json, text/event-stream"}
        assert client.post("/mcp", json=init, headers=accept).status_code == 401
        good = client.post("/mcp", json=init, headers={**accept, "Authorization": "Bearer " + "t" * 32})
        assert good.status_code == 200
        assert "ai-digital-patient-trusted-tools" in good.text


def test_second_specialty_uses_the_same_trusted_chain(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch, select("f_fever", final="考虑阑尾炎"))
    sid = env.client.post("/api/sessions?case_id=CASE-002", headers=env.headers).json()["session_id"]
    response = env.ask(sid, "有没有发热，体温多少", "r1")
    assert response.status_code == 200, response.text
    assert response.json()["answer"] == "自己量过体温，37.8℃，有点发热。"
    assert "阑尾" not in response.text
    session = env.repository.get(sid, "demo-integration")
    assert session.case_id == "APPY-001"
    assert session.events[0].result["adapter"]["source"] == "nexent"


@pytest.mark.parametrize("delayed", [False, True])
def test_compact_feedback_binds_sealed_references_without_model_ids(tmp_path, monkeypatch, delayed):
    env = Env(tmp_path, monkeypatch, agent=select("f_pain_character"), feedback_protocol="compact")
    sid = _play_and_seal(env, wait_minutes=65 if delayed else 5)
    original = env.repository.get(sid, env.headers["X-Owner-Id"])
    case = CaseStore(ROOT / "cases").get(original.case_id, original.case_version)

    def agent(_, body, service):
        assert "use_stage_basis=True" in body["query"]
        assert ("治疗处置未及时执行" in body["query"]) == delayed
        normalized_query = "".join(body["query"].casefold().split())
        assert all(term not in normalized_query for term in diagnosis_leak_terms(case))
        assert all(stage in body["query"] for stage in FEEDBACK_STAGES)
        items = [
            {"stage": stage, "comment": "复核本环节记录。", "improvement": "补充可核对的依据。"}
            for stage in FEEDBACK_STAGES
        ]
        if delayed:
            treatment = next(item for item in items if item["stage"] == "治疗")
            treatment["comment"] = "短" * 590 + "turn_token"
            assert service.submit_feedback(token_of(body), items, True)["error"] == "invalid_feedback"
            treatment["comment"] = "请复核。" * 150
        invalid = [dict(items[0], basis_ids=["bad"]), *items[1:]]
        assert service.submit_feedback(token_of(body), invalid, True)["error"] == "invalid_feedback"
        assert service.submit_feedback(token_of(body), items, True) == {"ok": True, "accepted_items": 5}
        return ok_response("反馈已提交")

    env.agent = agent
    endpoint = f"/api/sessions/{sid}/feedback"
    response = env.client.post(endpoint, headers=env.headers, json={"request_id": "compact"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["source"] == "nexent"
    assert result["review_status"] == "pending_teacher_review" and result["items"] == []
    stored = env.runtime.feedback_store.get(sid, "demo-integration")
    assert len(stored["items"]) == 5
    for item in stored["items"]:
        assert item["basis_ids"]
        for basis_id in item["basis_ids"]:
            assert item["stage"] in env.service.knowledge.entries[basis_id].stages
        expected = {
            event_id for score in original.score_snapshot.items if score.stage == item["stage"]
            for event_id in score.evidence_event_ids
        }
        if delayed and item["stage"] == "治疗":
            assert original.events[2].rule_id
            assert "错误环节" in item["comment"] and len(item["comment"]) <= 600
            expected.add(original.events[2].event_id)
        assert set(item["evidence_event_ids"]) == expected
    assert env.client.get(endpoint, headers=env.headers).json() == result
    assert env.client.post(endpoint, headers=env.headers, json={"request_id": "compact"}).json() == result
    assert env.repository.get(sid, env.headers["X-Owner-Id"]) == original
