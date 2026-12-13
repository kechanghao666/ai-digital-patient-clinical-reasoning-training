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
    owners = [env.headers, {"X-Owner-Id": "demo-second"}]
    ids = [env.client.post("/api/sessions?case_id=CASE-001", headers=h).json()["session_id"]
           for h in owners]
    assert env.client.get(f"/api/sessions/{ids[0]}", headers=owners[1]).status_code == 404

    def ask(n, level):
        return env.client.post(f"/api/sessions/{ids[n]}/ask", headers=owners[n], json={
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


def test_default_profile_and_exam_drift(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch, select("f_hx_htn"))
    settings = replace(env.settings, mode="nexent", effort_profiles=(("none", 41), ("high", 42)))
    runtime = IntegrationRuntime(settings, httpx.MockTransport(env._handle))
    monkeypatch.setattr(main, "RUNTIME", runtime)
    sid = env.new_session()
    path = f"/api/sessions/{sid}/ask"
    payload = {"request_id": "default", "question": "有高血压吗？"}
    assert env.client.post(path, headers=env.headers, json=payload).status_code == 200
    assert env.runs[0]["model_id"] == 41
    frozen = main.model_descriptor_from_settings(settings)
    assert frozen["default_effort"] == "none" and frozen["default_model_id"] == 41
    frozen["default_model_id"] = 43
    monkeypatch.setattr(runtime.assessment_conditions, "get",
                        lambda _: {"hint_policy": "denied", "model": frozen})
    assert env.client.post(path, headers=env.headers, json=dict(payload, request_id="changed")).status_code == 409
    assert len(env.runs) == 1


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
