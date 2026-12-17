"""Trusted feedback completion is independent of a model's closing sentence."""
import asyncio
from dataclasses import replace
import time

import httpx
import pytest

from app.integration.tools import FEEDBACK_STAGES
from test_integration import Env, _play_and_seal, select, sse, token_of


@pytest.mark.parametrize("state", ["submitted", "forged", "expired", "cancelled", "basis_mismatch"])
def test_feedback_execution_event_requires_trusted_valid_submission(tmp_path, monkeypatch, state):
    env = Env(tmp_path, monkeypatch, select("f_pain_character"), feedback_protocol="compact")
    sid = _play_and_seal(env)
    original = env.repository.get(sid, "demo-integration").model_dump_json()
    tokens = []

    def agent(_, body, service):
        token = token_of(body)
        tokens.append(token)
        if state != "forged":
            if state == "basis_mismatch":
                service.knowledge.entries = {
                    key: replace(entry, revision=entry.revision + 1)
                    for key, entry in service.knowledge.entries.items()
                }
            items = [{"stage": s, "comment": "请复核本环节得分。", "improvement": "按条目补齐记录。"} for s in FEEDBACK_STAGES]
            assert service.submit_feedback(token, items, True)["ok"]
            turn_id = token.split(".")[0]
            if state == "expired":
                with env.runtime.turns._connect() as c:
                    c.execute("UPDATE turns SET expires_at=0 WHERE turn_id=?", (turn_id,))
            elif state == "cancelled":
                env.runtime.turns.cancel(turn_id, "test_cancel")

        class Stream(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield sse({"type": "execution_logs", "content": '{"ok":true,"accepted_items":5}'})
                if state in {"submitted", "expired", "basis_mismatch"}:
                    raise AssertionError("Do not wait for model prose after trusted submission")
                yield sse({"type": "final_answer", "content": "反馈已提交"})

        return httpx.Response(200, headers={"conversation_id": "73"}, stream=Stream())

    env.agent = agent
    endpoint = f"/api/sessions/{sid}/feedback"
    r = env.client.post(endpoint, headers=env.headers, json={"request_id": "completion"})
    assert r.status_code == (200 if state == "submitted" else 502), r.text
    assert env.repository.get(sid, "demo-integration").model_dump_json() == original
    stored = env.runtime.feedback_store.get(sid, "demo-integration")
    if state == "submitted":
        assert r.json()["source"] == "nexent"
        assert r.json()["review_status"] == "pending_teacher_review" and r.json()["items"] == []
        assert len(stored["items"]) == 5
        trace = env.runtime.feedback_store.trace(sid, "demo-integration")
        assert trace["trusted_completion"] is True
        assert trace["platform_first_final_event_ms"] is None
        assert env.stops == ["/nb/v1/chat/stop/73"]
        assert env.client.get(endpoint, headers=env.headers).json() == r.json()
        assert env.client.post(endpoint, headers=env.headers, json={"request_id": "retry"}).json() == r.json()
        assert len(tokens) == 1
    else:
        assert stored is None


@pytest.mark.parametrize("scenario", ["recovered", "persistent", "started", "submitted", "feedback"])
def test_workdir_retry_only_before_patient_execution(tmp_path, scenario):
    from app.integration.nexent_client import NexentClient, NexentError
    from test_integration import settings_for

    posts = []

    async def handler(request):
        posts.append(request.headers["Idempotency-Key"])
        if scenario == "recovered" and len(posts) == 2:
            return httpx.Response(200, content=sse({"type": "final_answer", "content": "ok"}))
        prefix = sse({"type": "model_attempt_control", "phase": "begin"}) if scenario == "started" else b""
        detail = "Error in interaction: [Errno 2] No such file or directory: '/mnt/nexent/workdir/demo/sample'"
        return httpx.Response(200, content=prefix + sse({"type": "error", "content": detail}))

    client = NexentClient(settings_for(tmp_path), httpx.MockTransport(handler))
    role = "feedback" if scenario == "feedback" else "patient"

    def run():
        return client.run(agent_name=role, query="q", idempotency_key="one-turn",
                          metadata={"role": role}, trusted_completion=lambda: scenario == "submitted")

    if scenario == "recovered":
        assert run().workspace_retry_ms is not None
    else:
        with pytest.raises(NexentError):
            run()
    assert posts == ["one-turn"] * (2 if scenario in {"recovered", "persistent"} else 1)


@pytest.mark.parametrize('failure', ['before_start', 'after_call', 'started', 'persistent', 'other'])
def test_compact_feedback_retries_only_unstarted_workspace_error(tmp_path, monkeypatch, failure):
    env = Env(tmp_path, monkeypatch, select('f_pain_character'), feedback_protocol='compact')
    sid = _play_and_seal(env)
    posts = []

    def agent(request, body, service):
        token = token_of(body)
        posts.append((token, request.headers['Idempotency-Key']))
        if failure == 'before_start' and len(posts) == 2:
            items = [{'stage': s, 'comment': '请复核本环节得分。', 'improvement': '按条目补齐记录。'}
                     for s in FEEDBACK_STAGES]
            assert service.submit_feedback(token, items, True)['ok']
            return httpx.Response(200, content=sse({'type': 'execution_logs'}))
        if failure == 'after_call':
            env.runtime.turns.record_call(token.split('.')[0], 'submit_feedback', ok=False, detail='invalid')
        prefix = sse({'type': 'model_attempt_control', 'phase': 'begin'}) if failure == 'started' else b''
        detail = "Error in interaction: [Errno 2] No such file or directory: '/mnt/nexent/workdir/demo/sample'"
        return httpx.Response(200, content=prefix + sse({'type': 'error',
                              'content': 'other error' if failure == 'other' else detail}))

    env.agent = agent
    endpoint = f'/api/sessions/{sid}/feedback'
    result = env.client.post(endpoint, headers=env.headers, json={'request_id': 'recover'})
    if failure == 'before_start':
        assert result.status_code == 200
        assert env.runtime.feedback_store.trace(sid, 'demo-integration')['workspace_retry_ms'] is not None
        assert env.client.post(endpoint, headers=env.headers, json={'request_id': 'recover'}).json() == result.json()
    else:
        assert result.status_code == 502
        assert env.runtime.feedback_store.get(sid, 'demo-integration') is None
    assert len(set(posts)) == 1
    assert len(posts) == (2 if failure in ('before_start', 'persistent') else 1)


@pytest.mark.parametrize("status, touched", [(502, False), (504, False), (502, True), (504, True)])
def test_compact_gateway_recovery_only_before_tools(tmp_path, monkeypatch, status, touched):
    env = Env(tmp_path, monkeypatch, select("f_pain_character"), feedback_protocol="compact")
    sid = _play_and_seal(env)
    posts = []
    def agent(request, body, service):
        token = token_of(body)
        posts.append((token, request.headers["Idempotency-Key"]))
        if len(posts) == 1:
            if touched:
                env.runtime.turns.record_call(token.split(".")[0], "submit_feedback", ok=False, detail="invalid")
            return httpx.Response(status)
        items = [dict(stage=s, comment="请复核本环节得分。", improvement="按条目补齐记录。") for s in FEEDBACK_STAGES]
        assert service.submit_feedback(token, items, True)["ok"]
        return httpx.Response(200, content=sse({"type": "execution_logs"}))
    env.agent = agent
    endpoint = f"/api/sessions/{sid}/feedback"
    result = env.client.post(endpoint, headers=env.headers, json={"request_id": "same"})
    if touched:
        assert result.status_code in (502, 504)
        assert len(posts) == 1 and env.runtime.feedback_store.get(sid, "demo-integration") is None
    else:
        assert result.status_code == 200
        assert env.runtime.feedback_store.trace(sid, "demo-integration")["gateway_retry"]["status"] == status
        assert env.client.post(endpoint, headers=env.headers, json={"request_id": "same"}).json() == result.json()
        assert len(posts) == 2 and posts[0] == posts[1]


def test_trusted_completion_stop_wait_is_bounded(tmp_path):
    from app.integration.nexent_client import NexentClient
    from test_integration import settings_for

    async def handler(request):
        if request.method == "GET":
            await asyncio.sleep(10)
        return httpx.Response(200, headers={"conversation_id": "73"}, content=sse({"type": "execution_logs"}))

    client = NexentClient(settings_for(tmp_path), httpx.MockTransport(handler))
    started = time.monotonic()
    result = client.run(agent_name="feedback", query="q", trusted_completion=lambda: True)
    assert time.monotonic() - started < 0.75
    assert result.trusted_completion and result.first_final_event_ms is None


def test_compact_query_forbids_read_search_tools_and_extra_fields(tmp_path, monkeypatch):
    from app.adapters import diagnosis_leak_terms
    from app.integration.feedback import FeedbackService
    from test_cases_config import Api

    api = Api(tmp_path, monkeypatch)
    sid = api.start("CASE-001")
    api.ask(sid, "疼痛是什么性质")
    api.seal_and_score(sid)
    state = api.repository.get(sid, "demo-cfg")
    case = api.store.get(state.case_id, state.case_version)
    query = FeedbackService(None, None, None, None)._compact_query(state, case)
    assert query
    assert "请勿调用 get_sealed_review、search_teaching_basis" in query
    assert "下游可信工具提供的教学依据" not in query
    assert "分成两次模型回复" in query
    assert "<code>...</code>" not in query
    assert "use_stage_basis=True" in query
    assert "切勿附加 basis_ids、evidence_event_ids 或 score" in query
    lowered = "".join(query.casefold().split())
    assert all(term not in lowered for term in diagnosis_leak_terms(case))


def test_feedback_committed_before_post_tool_error_event_is_preserved(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch, select("f_pain_character"), feedback_protocol="compact")
    sid = _play_and_seal(env)
    original = env.repository.get(sid, "demo-integration").model_dump_json()

    def agent(_, body, service):
        token = token_of(body)
        items = [{"stage": s, "comment": "请复核本环节得分。", "improvement": "按条目补齐记录。"} for s in FEEDBACK_STAGES]
        assert service.submit_feedback(token, items, True)["ok"]
        return httpx.Response(
            200,
            headers={"conversation_id": "74"},
            content=sse({"type": "error", "error_code": "model_output_protocol_exhausted"}),
        )

    env.agent = agent
    endpoint = f"/api/sessions/{sid}/feedback"
    r = env.client.post(endpoint, headers=env.headers, json={"request_id": "post-commit-error"})
    assert r.status_code == 200, r.text
    assert r.json()["source"] == "nexent"
    assert r.json()["review_status"] == "pending_teacher_review" and r.json()["items"] == []
    assert env.repository.get(sid, "demo-integration").model_dump_json() == original
    stored = env.runtime.feedback_store.get(sid, "demo-integration")
    assert stored is not None and len(stored["items"]) == 5
    # Idempotent replay returns the same stored response without re-invoking Nexent.
    assert env.client.post(endpoint, headers=env.headers, json={"request_id": "post-commit-error"}).json() == r.json()


def test_feedback_error_after_read_without_submit_still_fails_502(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch, select("f_pain_character"), feedback_protocol="compact")
    sid = _play_and_seal(env)

    def agent(_, body, service):
        token = token_of(body)
        assert service.get_sealed_review(token)["ok"]
        assert service.search_teaching_basis(token, "病史采集")["ok"]
        return httpx.Response(
            200,
            headers={"conversation_id": "75"},
            content=sse({"type": "error", "error_code": "model_output_protocol_exhausted"}),
        )

    env.agent = agent
    r = env.client.post(f"/api/sessions/{sid}/feedback", headers=env.headers, json={"request_id": "no-submit-502"})
    assert r.status_code == 502
    assert env.runtime.feedback_store.get(sid, "demo-integration") is None


def test_trusted_completion_preserved_on_post_commit_timeout(tmp_path):
    from app.integration.nexent_client import NexentClient, NexentError
    from test_integration import settings_for

    class HangingStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            await asyncio.sleep(5)
            yield b""

    async def handler(request):
        if request.method == "GET":
            return httpx.Response(200)
        return httpx.Response(200, headers={"conversation_id": "76"}, stream=HangingStream())

    settings = replace(settings_for(tmp_path), first_event_timeout_s=0.15, total_timeout_s=0.25)
    client = NexentClient(settings, httpx.MockTransport(handler))
    result = client.run(agent_name="feedback", query="q", trusted_completion=lambda: True,
                        preserve_submission_on_stream_failure=True)
    assert result.trusted_completion is True

    with pytest.raises(NexentError) as exc_info:
        client.run(agent_name="feedback", query="q", trusted_completion=lambda: False,
                   preserve_submission_on_stream_failure=True)
    assert exc_info.value.kind == "timeout"


def test_feedback_committed_before_transport_disconnect_is_preserved(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch, select("f_pain_character"), feedback_protocol="compact")
    sid = _play_and_seal(env)
    original = env.repository.get(sid, "demo-integration").model_dump_json()

    class BrokenAfterCommit(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield sse({"type": "model_attempt_control", "phase": "begin", "attempt_id": 1})
            raise httpx.ReadError("peer closed stream after MCP commit")

    def agent(_, body, service):
        token = token_of(body)
        items = [{"stage": s, "comment": "请复核本环节得分。", "improvement": "按条目补齐记录。"} for s in FEEDBACK_STAGES]
        assert service.submit_feedback(token, items, True)["ok"]
        return httpx.Response(200, headers={"conversation_id": "77"}, stream=BrokenAfterCommit())

    env.agent = agent
    r = env.client.post(f"/api/sessions/{sid}/feedback", headers=env.headers, json={"request_id": "post-commit-eof"})
    assert r.status_code == 200, r.text
    assert env.repository.get(sid, "demo-integration").model_dump_json() == original
    stored = env.runtime.feedback_store.get(sid, "demo-integration")
    assert stored is not None and len(stored["items"]) == 5


def test_nexent_client_records_attempt_controls_on_rollback_and_failure(tmp_path, monkeypatch):
    import json

    env = Env(tmp_path, monkeypatch, select("f_pain_character"), feedback_protocol="compact")
    sid = env.new_session()

    def patient_with_rollback(_, body, service):
        token = token_of(body)
        assert service.submit_fact_selection(token, ["f_hx_htn"])["ok"]
        return httpx.Response(
            200,
            headers={"conversation_id": "78"},
            content=sse(
                {"type": "model_attempt_control", "phase": "begin", "attempt_id": "a1", "step": 1},
                {"type": "model_output_thinking", "content": "x"},
                {"type": "model_attempt_control", "content": '{"phase":"rollback","attempt_id":"a1","step":1}'},
                {"type": "model_attempt_control", "action": "begin", "attempt": 2, "step": 1},
                {"type": "model_attempt_control", "content": "commit", "attempt_id": 2, "step": 1},
                {"type": "execution_logs", "content": '{"ok":true}'},
            ),
        )

    env.agent = patient_with_rollback
    ok = env.ask(sid, "有高血压吗？", "ask-rollback-ok")
    assert ok.status_code == 200
    trace = env.stored_events(sid)[-1].result["adapter"]["trace"]
    assert trace["attempt_summary"] == {"total": 4, "begin": 2, "rollback": 1, "commit": 1, "unknown": 0}
    assert [c["phase"] for c in trace["attempt_controls"]] == ["begin", "rollback", "begin", "commit"]
    assert all(
        set(c) == {"index", "phase", "attempt_id", "step", "at_ms"} and isinstance(c["at_ms"], int)
        for c in trace["attempt_controls"]
    )

    def patient_pre_submit_exhausted(_, body, _service):
        return httpx.Response(
            200,
            headers={"conversation_id": "79"},
            content=sse(
                *[{"type": "model_attempt_control", "phase": phase, "attempt_id": i}
                  for i in range(8) for phase in ("begin", "rollback")],
                {"type": "error", "error_code": "model_output_protocol_exhausted"},
            ),
        )

    env.agent = patient_pre_submit_exhausted
    failed = env.ask(sid, "以前做过手术吗？", "ask-exhausted-502")
    assert failed.status_code == 502
    with env.runtime.turns._connect() as conn:
        row = conn.execute("SELECT turn_id FROM turns WHERE request_id=?", ("ask-exhausted-502",)).fetchone()
    boundaries = env.runtime.turns.boundaries(row["turn_id"])
    diag = json.loads(next(b["detail"] for b in boundaries if b["semantic"] == "nexent_run_failed"))
    assert diag["attempt_summary"] == {"total": 16, "begin": 8, "rollback": 8, "commit": 0, "unknown": 0}
    assert diag["http_status"] == 200
    assert diag["transport_error_type"] is None
    assert [c["phase"] for c in diag["attempt_controls"]] == ["begin", "rollback"] * 8
