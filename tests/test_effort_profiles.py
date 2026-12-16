from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier

import httpx
import pytest

from app import main
from app.integration.runtime import IntegrationRuntime
from test_integration import Env, select, feedback_agent, _play_and_seal
from teacher_scope_helpers import bind_demo_class


def test_exported_profile_reloads_without_secrets_and_honors_process_override(tmp_path, monkeypatch):
    from dotenv import load_dotenv
    from app.integration.config import IntegrationSettings
    from scripts.operations_console import model_profile

    values = dict(NEXENT_CHAT_MODEL_ID="17", NEXENT_SPARK_LOW_ID="42",
                  NEXENT_SPARK_NONE_ID="", NEXENT_SPARK_HIGH_ID="44")
    for key in values:
        monkeypatch.setenv(key, "")
        monkeypatch.delenv(key)
    monkeypatch.setenv("NEXENT_MODE", "nexent")
    monkeypatch.setenv("NEXENT_API_KEY", "synthetic-secret")
    monkeypatch.setenv("NEXENT_SPARK_LOW_ID", "56")
    path = tmp_path / "profile.env"
    path.write_text(model_profile(values), encoding="ascii")
    assert "synthetic-secret" not in path.read_text()
    assert load_dotenv(path)
    settings = IntegrationSettings.from_env()
    assert settings.requested_model_id(None) == 17
    assert settings.effort_profiles == (("low", 56), ("high", 44))
    for extra in [dict(NEXENT_API_KEY="x"), dict(NEXENT_SPARK_HIGH_ID="042"),
                  dict(NEXENT_CHAT_MODEL_ID="17\nOTHER=1")]:
        with pytest.raises(ValueError):
            model_profile({**values, **extra})


def test_selected_profile_needs_tenant_and_loads_teacher_models(monkeypatch):
    from io import StringIO
    from dotenv import dotenv_values
    from app.integration.config import IntegrationSettings
    from scripts.operations_console import model_profile, MODEL_FIELDS

    values = dict.fromkeys(MODEL_FIELDS, "")
    with pytest.raises(ValueError, match="共用编号"):
        model_profile(values, preset=True)
    values["NEXENT_CHAT_MODEL_ID"] = "23"
    profile = dotenv_values(stream=StringIO(model_profile(values, preset=True)))
    assert set(profile) == {"NEXENT_CHAT_MODEL_ID", "EMBEDDING_MODEL", "RERANK_MODEL", "OCR_MODEL"}
    for key, value in profile.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("NEXENT_MODE", "simulator")
    assert IntegrationSettings.from_env().requested_model_id(None) is None
    monkeypatch.setenv("NEXENT_MODE", "nexent")
    settings = IntegrationSettings.from_env()
    assert settings.requested_model_id(None) == 23
    assert settings.embedding_model == "xop3qwen8bembedding"
    assert settings.rerank_model == "xop3qwen8breranker"
    assert settings.ocr_model == "xoppaddleocrv16"


def configure(env, monkeypatch):
    settings = replace(env.settings, mode="nexent", effort_profiles=(("low", 31), ("high", 32)))
    monkeypatch.setattr(main, "RUNTIME", IntegrationRuntime(settings, httpx.MockTransport(env._handle)))


@pytest.mark.parametrize("role_routes", [False, True])
def test_simultaneous_requests_keep_independent_profiles(tmp_path, monkeypatch, role_routes):
    gate = Barrier(2)

    def agent(request, body, service):
        gate.wait(timeout=5)
        assert request.headers["x-request-id"] == body["meta_data"]["turn_id"]
        return select("f_hx_htn")(request, body, service)

    env = Env(tmp_path, monkeypatch, agent)
    configure(env, monkeypatch)
    if role_routes:
        settings = replace(env.settings, mode="nexent", chat_model_id=4,
                           effort_agents=(("low", "patient-low", "feedback-low"),
                                          ("high", "patient-high", "feedback-high")))
        monkeypatch.setattr(main, "RUNTIME", IntegrationRuntime(settings, httpx.MockTransport(env._handle)))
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
    if role_routes:
        assert all("model_id" not in b for b in env.runs)
        assert {b["meta_data"]["requested_effort"]: b["agent_name"] for b in env.runs} == {
            "low": "patient-low", "high": "patient-high"}
    else:
        assert {b["meta_data"]["requested_effort"]: b["model_id"] for b in env.runs} == {"low": 31, "high": 32}
    assert ask(0, "high").status_code == 409
    assert ask(0, "low").status_code == 200
    assert len(env.runs) == 2
    with pytest.raises(ValueError):
        replace(env.settings, effort_profiles=(("low", 1), ("high", 1)))


def test_agent_routes_freeze_roles_and_refuse_changed_exam_feedback(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch, select("f_pain_character"))
    settings = replace(env.settings, effort_agents=(("none", "p0", "f0"),))
    def install(current):
        runtime = IntegrationRuntime(current, httpx.MockTransport(env._handle))
        monkeypatch.setattr(main, "RUNTIME", runtime)
        monkeypatch.setattr(runtime.assessment_conditions, "get",
                            lambda _: {"assessment_mode": "exam", "model": frozen})

    frozen = main.model_descriptor_from_settings(settings)
    install(settings)
    sid = _play_and_seal(env)
    env.agent = feedback_agent()
    path = f"/api/sessions/{sid}/feedback"
    install(replace(settings, effort_agents=(("none", "p0", "f1"),)))
    assert env.client.post(path, headers=env.headers, json={"request_id":"f"}).status_code == 409
    install(settings)
    assert env.client.post(path, headers=env.headers, json={"request_id":"f"}).status_code == 200
    assert [run["agent_name"] for run in env.runs] == ["p0", "f0"]
    assert all("model_id" not in run for run in env.runs)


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


@pytest.mark.parametrize("protocol, override, expected", [
    ("single", "single-patient", "single-patient"),
    ("single", "", "digital_patient"),
    ("dual", "ignored", "digital_patient"),
])
def test_exam_agent_matches_actual_request_and_health(tmp_path, monkeypatch, protocol, override, expected):
    env = Env(tmp_path, monkeypatch, select("f_hx_htn"))
    settings = replace(env.settings, mode="nexent", patient_protocol=protocol, patient_agent_single=override)
    runtime = IntegrationRuntime(settings, httpx.MockTransport(env._handle))
    monkeypatch.setattr(main, "RUNTIME", runtime)
    sid = env.new_session()
    frozen = main.model_descriptor_from_settings(settings)
    assert frozen["patient_agent_name"] == env.client.get("/health").json()["patient_agent"] == expected
    monkeypatch.setattr(runtime.assessment_conditions, "get",
                        lambda _: {"hint_policy": "denied", "model": frozen})
    assert env.ask(sid, "有高血压吗？", "original").status_code == 200
    assert env.runs[0]["agent_name"] == expected
    if protocol == "single":
        monkeypatch.setattr(runtime, "settings", replace(settings, patient_agent_single="changed"))
        assert env.ask(sid, "有高血压吗？", "new").status_code == 409
        assert env.ask(sid, "有高血压吗？", "original").status_code == 200
        assert len(env.runs) == 1


def test_exam_feedback_pins_role_and_profile_until_saved(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch, mode="simulator")
    sid = _play_and_seal(env)
    bind_demo_class(tmp_path, monkeypatch, ["teacher-demo"], ["demo-integration"])
    settings = replace(env.settings, mode="nexent", effort_profiles=(("none", 41), ("high", 42)))
    frozen = main.model_descriptor_from_settings(settings)

    def install(current):
        runtime = IntegrationRuntime(current, httpx.MockTransport(env._handle))
        monkeypatch.setattr(main, "RUNTIME", runtime)
        monkeypatch.setattr(runtime.assessment_conditions, "get",
                            lambda _: {"assessment_mode": "exam", "model": frozen})

    student_path = f"/api/sessions/{sid}/feedback"
    teacher_path = f"/api/teacher/feedback/{sid}"
    teacher = {"X-Owner-Id": "teacher-demo"}
    body = {"owner_id": "demo-integration", "request_id": "generate", "reasoning_effort": "none"}
    for changed in (replace(settings, feedback_agent_name="other"),
                    replace(settings, effort_profiles=(("none", 45), ("high", 42)))):
        install(changed)
        assert env.client.post(student_path, headers=env.headers, json={"request_id": "f"}).status_code == 409
        assert env.client.post(teacher_path + "/generate", headers=teacher, json=body).status_code == 409
    install(settings)
    assert env.client.get(teacher_path + "?owner_id=demo-integration",
                          headers=teacher).json()["reasoning_efforts"] == ["none"]
    assert env.client.post(teacher_path + "/generate", headers=teacher,
                           json=dict(body, reasoning_effort="high")).status_code == 409
    assert not env.runs
    env.agent = feedback_agent()
    assert env.client.post(teacher_path + "/generate", headers=teacher, json=body).status_code == 200
    install(replace(settings, feedback_agent_name="changed-after-save"))
    assert env.client.post(student_path, headers=env.headers, json={"request_id": "f"}).status_code == 200
    assert [run["model_id"] for run in env.runs] == [41]


def test_shared_model_both_roles_without_inventing_effort(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch, select("f_pain_character"))
    shared = replace(env.settings, chat_model_id=7, effort_profiles=(("none", 11), ("high", 12)))
    runtime = IntegrationRuntime(shared, httpx.MockTransport(env._handle))
    monkeypatch.setattr(main, "RUNTIME", runtime)
    sid = _play_and_seal(env)
    env.agent = feedback_agent()
    response = env.client.post(f"/api/sessions/{sid}/feedback", headers=env.headers, json={"request_id":"feedback"})
    assert response.status_code == 200
    assert [b["model_id"] for b in env.runs] == [7, 7]
    assert all(b["meta_data"]["requested_effort"] is None for b in env.runs)
    assert main.model_descriptor_from_settings(shared)["default_model_id"] == 7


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
