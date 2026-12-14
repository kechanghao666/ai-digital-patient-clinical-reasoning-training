from scripts.deployment_preflight import check_environment, check_health


def valid_environment(tmp_path):
    return {
        "APP_ENV": "production", "APP_AUTH_MODE": "local", "NEXENT_MODE": "nexent",
        "NEXENT_BASE_URL": "https://nexent.example.test", "NEXENT_API_KEY": "secret-api-value",
        "NEXENT_PATIENT_PROTOCOL": "single", "NEXENT_PATIENT_AGENT_SINGLE": "published-patient",
        "NEXENT_FEEDBACK_PROTOCOL": "compact", "NEXENT_FEEDBACK_AGENT": "published-feedback",
        "MCP_SERVICE_TOKEN": "secret-mcp-value-long-enough", "MCP_TRANSPORT": "streamable-http",
        "APP_DATA_DIR": str(tmp_path / "data"), "INTEGRATION_DB_PATH": str(tmp_path / "data" / "integration.db"),
        "KNOWLEDGE_DIR": "knowledge",
    }


def test_preflight_accepts_production_shape_without_echoing_secret_values(tmp_path):
    results = check_environment(valid_environment(tmp_path))
    assert all(item["ok"] for item in results if item["level"] == "error")
    assert "secret-api-value" not in repr(results)
    assert "secret-mcp-value" not in repr(results)


def test_preflight_detects_simulator_demo_auth_and_invalid_endpoints(tmp_path):
    env = valid_environment(tmp_path)
    env.update(APP_ENV="development", APP_AUTH_MODE="demo", NEXENT_MODE="simulator",
               NEXENT_BASE_URL="https://user:password@example.test/nb/v1", MCP_PORT="99999")
    failed = {item["name"] for item in check_environment(env)}
    assert {"app_environment", "authentication", "model_mode", "nexent_base_url", "mcp_listener"} <= failed


def test_preflight_rejects_partial_optional_configuration_and_invalid_profiles(tmp_path):
    env = valid_environment(tmp_path)
    env.update(EMBEDDING_BASE_URL="https://embedding.example.test", NEXENT_SPARK_LOW_ID="not-an-id",
               NEXENT_SPARK_HIGH_ID="12")
    results = {item["name"]: item for item in check_environment(env)}
    assert not results["optional_embedding"]["ok"]
    assert not results["effort_profiles"]["ok"]
    assert results["optional_embedding"]["level"] == "warning"


def test_health_check_distinguishes_live_simulator_from_nexent(monkeypatch):
    class Response:
        status = 200

        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def read(self, _limit):
            return self.body

    body = b'{"status":"ok","patient_adapter":"simulator","patient_agent":"","feedback_agent":""}'
    monkeypatch.setattr("scripts.deployment_preflight.urlopen", lambda *_args, **_kwargs: Response(body))
    result = check_health("http://127.0.0.1:8000/health")
    assert not result["ok"]
    assert "alive" in result["detail"]


def test_health_check_accepts_nexent_business_configuration(monkeypatch):
    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def read(self, _limit):
            return b'{"status":"ok","patient_adapter":"nexent","patient_agent":"patient","feedback_agent":"feedback"}'

    monkeypatch.setattr("scripts.deployment_preflight.urlopen", lambda *_args, **_kwargs: Response())
    assert check_health("http://127.0.0.1:8000/health")["ok"]
