from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier

import httpx
import pytest

from app import main
from app.integration.runtime import IntegrationRuntime
from test_integration import Env, select, feedback_agent, _play_and_seal
from teacher_scope_helpers import bind_demo_class


def configure(env, monkeypatch):
    settings = replace(env.settings, mode="nexent", effort_profiles=(("low", 31), ("high", 32)))
    monkeypatch.setattr(main, "RUNTIME", IntegrationRuntime(settings, httpx.MockTransport(env._handle)))


def test_simultaneous_requests_keep_independent_profiles(tmp_path, monkeypatch):
    gate = Barrier(2)

    def agent(request, body, service):
        gate.wait(timeout=5)
        assert request.headers["x-request-id"] == body["meta_data"]["turn_id"]
        return select("f_hx_htn")(request, body, service)

    env = Env(tmp_path, monkeypatch, agent)
    configure(env, monkeypatch)
    ids = [env.new_session(), env.new_session()]

    def ask(n, level):
        return env.client.post(f"/api/sessions/{ids[n]}/ask", headers=env.headers, json={
            "request_id": "same", "question": "有高血压吗？", "reasoning_effort": level})

    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(ask, [0, 1], ["low", "high"]))
    assert [r.status_code for r in responses] == [200, 200]
    assert {b["meta_data"]["requested_effort"]: b["model_id"] for b in env.runs} == {"low": 31, "high": 32}
    assert ask(0, "high").status_code == 409
    assert ask(0, "low").status_code == 200
    assert len(env.runs) == 2
    with pytest.raises(ValueError):
        replace(env.settings, effort_profiles=(("low", 1), ("high", 1)))


def test_teacher_generation_once(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch, mode="simulator")
    sid = _play_and_seal(env)
    configure(env, monkeypatch)
    env.agent = feedback_agent()
    path = f"/api/teacher/feedback/{sid}/generate"
    body = {"owner_id": "demo-integration", "request_id": "g1", "reasoning_effort": "high"}
    teacher = {"X-Owner-Id": "teacher-demo"}
    assert env.client.post(path, headers=teacher, json=body).status_code == 404
    bind_demo_class(tmp_path, monkeypatch, ["teacher-demo"], ["demo-integration"])
    assert env.client.post(path, headers=env.headers, json=body).status_code == 403
    assert env.client.post(path, headers=teacher, json=dict(body, reasoning_effort="none")).status_code == 422
    for _ in range(2):
        assert env.client.post(path, headers=teacher, json=body).status_code == 200
    assert [r["model_id"] for r in env.runs] == [32]
