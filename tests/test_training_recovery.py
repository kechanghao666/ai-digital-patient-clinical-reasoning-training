"""Existing teaching fixtures only; no clinical cutoffs are inferred here."""
import sqlite3
from contextlib import closing

import httpx
import pytest

from app.models import ActionKind
from app.state_machine import StateMachine
from app.storage import ConcurrentUpdateError, SessionRepository
from app.integration.tools import FEEDBACK_STAGES
from test_cases_config import Api
from test_integration import Env, _play_and_seal, select, sse, token_of


def test_failed_write_reopen_retry_and_stale_writer(tmp_path, monkeypatch):
    api = Api(tmp_path, monkeypatch)
    sid = api.start("CASE-004")
    path = tmp_path / "s.db"
    original = api.repository.get(sid, "demo-cfg")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TRIGGER interrupt AFTER UPDATE ON sessions "
                   "BEGIN SELECT RAISE(ABORT, 'interrupted write'); END")
    with pytest.raises(sqlite3.IntegrityError, match="interrupted write"):
        api.wait(sid, 5)
    repo = SessionRepository(path)
    assert repo.get(sid, "demo-cfg") == original
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP TRIGGER interrupt")
    for _ in range(2):
        repo = SessionRepository(path)
        StateMachine(api.store, repo).apply(repo.get(sid, "demo-cfg"), "r1", ActionKind.WAIT, {"minutes": 5})
    with pytest.raises(ConcurrentUpdateError):
        StateMachine(api.store, api.repository).apply(original, "late", ActionKind.WAIT, {"minutes": 7})
    final = SessionRepository(path).get(sid, "demo-cfg")
    assert final.sim_time_minutes == 5
    assert [e.request_id for e in final.events if e.request_id in {"r1", "late"}] == ["r1"]


@pytest.mark.parametrize("index", range(1, 6))
@pytest.mark.parametrize("execute", [False, True])
def test_delayed_event_at_boundary_and_after_reopen(tmp_path, monkeypatch, index, execute):
    api = Api(tmp_path, monkeypatch)
    sid = api.start(f"CASE-{index:03}")
    case = api.store.resolve_for_student(f"CASE-{index:03}", include_unpublished=True)
    rule, = case.rules
    api.act(sid, "order_exam", {"exam_id": rule.delay_anchor_exam})
    state = api.repository.get(sid, "demo-cfg")
    due = state.orders[0].return_sim_time + rule.delay_minutes
    api.wait(sid, due - state.sim_time_minutes - 1)
    assert not api.repository.get(sid, "demo-cfg").clinical_updates
    treatment, = rule.delay_exclusion_treatments
    api.act(sid, "execute_treatment" if execute else "plan_treatment",
            {"treatment_id": treatment, "confirm_execution": execute})
    endpoint = f"/api/sessions/{sid}"
    payload = {"request_id": "boundary", "action": "wait", "payload": {"minutes": 1}}
    for _ in range(2):
        assert api.client.post(endpoint + "/action", headers=api.headers, json=payload).is_success
    sealed = api.seal_and_score(sid)
    restored = SessionRepository(tmp_path / "s.db").get(sid, "demo-cfg")
    assert restored.sim_time_minutes == due
    assert restored.score_snapshot.total_score == sealed["total_score"]
    assert [e.rule_id for e in restored.events if e.rule_id] == ([] if execute else [rule.rule_id])
    assert sum(e.request_id == "boundary" for e in restored.events) == 1
    assert bool(restored.clinical_updates) == (not execute)
    detail = api.client.get(endpoint, headers=api.headers).json()
    assert detail["state"]["clinical_updates"] == restored.clinical_updates


@pytest.mark.parametrize("timeout", [False, True])
def test_feedback_failed_attempt_retry_and_saved_replay(tmp_path, monkeypatch, timeout):
    env = Env(tmp_path, monkeypatch, select("f_pain_character"), feedback_protocol="compact")
    sid = _play_and_seal(env)
    original = env.repository.get(sid, "demo-integration").model_dump_json()
    attempts = []

    def agent(_, body, service):
        token = token_of(body)
        attempts.append(token)
        if len(attempts) == 1:
            if timeout:
                raise httpx.ReadTimeout("synthetic timeout")
            return httpx.Response(200, content=sse({"type": "final_answer", "content": "完成"}))
        items = [{"stage": stage, "comment": "请复核本环节得分。", "improvement": "按条目补齐记录。"}
                 for stage in FEEDBACK_STAGES]
        assert service.submit_feedback(token, items, True)["ok"]
        return httpx.Response(200, content=sse({"type": "execution_logs", "content": "ok"}))

    env.agent = agent
    endpoint = f"/api/sessions/{sid}/feedback"
    request = dict(headers=env.headers, json={"request_id": "retry-feedback"})
    assert env.client.post(endpoint, **request).status_code == (504 if timeout else 502)
    assert env.client.get(endpoint, headers=env.headers).status_code == 404
    response = env.client.post(endpoint, **request)
    assert response.status_code == 200 and response.json()["items"] == []
    assert env.client.post(endpoint, **request).json() == response.json()
    assert env.client.get(endpoint, headers=env.headers).json() == response.json()
    assert len(attempts) == 2 and attempts[0] != attempts[1]
    assert env.repository.get(sid, "demo-integration").model_dump_json() == original
