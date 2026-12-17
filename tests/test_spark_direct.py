import httpx
import pytest

from app import main
from app.integration.config import IntegrationSettings
from app.integration.runtime import IntegrationRuntime
from app.integration.selected_models import CHAT, MAAS_HOST
from scripts.deployment_preflight import check_environment
from test_cases_config import Api


@pytest.mark.parametrize("fail_once", [None, 503, "invalid_selection"])
def test_direct_receipts_and_publication(tmp_path, monkeypatch, fail_once):
    api = Api(tmp_path, monkeypatch)
    monkeypatch.setenv("NEXENT_MODE", "auto")
    monkeypatch.delenv("NEXENT_API_KEY", raising=False)
    monkeypatch.setenv("SPARK_CHAT_API_KEY", "synthetic-direct")
    monkeypatch.setenv("INTEGRATION_DB_PATH", str(tmp_path / "integration.db"))
    settings = IntegrationSettings.from_env()
    assert settings.mode == "spark"
    runtime = IntegrationRuntime(settings)
    monkeypatch.setattr(main, "RUNTIME", runtime)
    sid = api.start("CASE-001")
    url = "/api/sessions/" + sid
    assert api.client.get(url, headers=api.headers).json()["patient_mode"] == "spark"
    calls = []

    def direct(endpoint, *, json, **options):
        assert endpoint == MAAS_HOST + "/v1/responses"
        assert json["model"] == CHAT and not json["store"]
        assert sid not in json["input"] and "demo-cfg" not in json["input"]
        calls.append(json["input"])
        if len(calls) == 4 and fail_once == 503:
            return httpx.Response(503, request=httpx.Request("POST", endpoint))
        return httpx.Response(200, request=httpx.Request("POST", endpoint), json={
            "model": "other" if len(calls) == 1 else CHAT, "status": "completed", "id": "sample@receipt",
            "reasoning": {"effort": "none"}, "usage": {"input_tokens": 2, "output_tokens": 1, "total_tokens": 3},
            "output": [{"type": "message", "content": [{"type": "output_text",
                       "text": "999" if len(calls) == 2 or (len(calls) == 4 and fail_once == "invalid_selection") else "1"}]}]})
    monkeypatch.setattr(httpx, "post", direct)

    def ask():
        return api.client.post(url + "/ask", headers=api.headers,
                               json={"question": "哪里不舒服", "request_id": "question"})
    assert ask().status_code == ask().status_code == 502
    assert not api.state(sid)["events"]
    response = ask().raise_for_status()
    assert response.json()["event"]["result"]["reply_source"] == "星火直连选取事实"
    assert "sample@receipt" not in response.text
    assert ask().json()["timing"]["replayed"] and len(calls) == 3
    api.seal_and_score(sid)
    for _ in range(2):
        feedback = api.client.post(url + "/feedback", headers=api.headers,
                                   json={"request_id": "feedback"}).raise_for_status().json()
        assert feedback["review_status"] == "pending_teacher_review" and not feedback["items"]
    assert len(calls) == 4 + bool(fail_once)
    saved = runtime.feedback_store.get(sid, "demo-cfg")
    assert len(saved["items"]) == 5 and saved["source"] == "spark"
    assert sum("建议优先复盘" in i["comment"] for i in saved["items"]) == 1
    trace = runtime.feedback_store.trace(sid, "demo-cfg")
    assert trace["total_tokens"] == 3
    if fail_once:
        assert trace["attempts"] == 2
        assert trace["first_failure"] == ("http_503" if fail_once == 503 else fail_once)
    from app.teacher_score_api import _effective_config_summary
    info = _effective_config_summary(api.repository.get(sid, "demo-cfg"), None, trace, saved)
    assert info["patient"]["requests"][0]["receipt"]["model"] == CHAT
    assert info["feedback"]["receipt"]["priority_stage"] == trace["priority_stage"]
    assert "provider_request_id" not in str(info)


def test_direct_preflight_distinguishes_official_route():
    env = {"SPARK_CHAT_API_KEY": "synthetic-direct", "APP_AUTH_MODE": "local"}
    checks = check_environment(env)
    assert all(c["ok"] for c in checks)
    assert "synthetic-direct" not in str(checks)
    assert not all(c["ok"] for c in check_environment(env, selected_models=True))
    assert not all(c["ok"] for c in check_environment(dict(env, NEXENT_MODE="nexent")))
