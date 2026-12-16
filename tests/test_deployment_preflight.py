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
    assert all(item["ok"] for item in results)
    assert not (tmp_path / "data").exists()
    assert "secret-api-value" not in repr(results)
    assert "secret-mcp-value" not in repr(results)


def test_preflight_detects_simulator_demo_auth_and_invalid_endpoints(tmp_path):
    env = valid_environment(tmp_path)
    env.update(APP_ENV="development", APP_AUTH_MODE="demo", NEXENT_MODE="simulator",
               NEXENT_BASE_URL="https://user:password@example.test/nb/v1", MCP_PORT="99999")
    failed = {item["name"] for item in check_environment(env) if not item["ok"]}
    assert {"app_environment", "authentication", "model_mode", "nexent_base_url", "mcp_listener"} <= failed


def test_preflight_rejects_partial_optional_configuration_and_invalid_profiles(tmp_path):
    env = valid_environment(tmp_path)
    env.update(EMBEDDING_BASE_URL="https://embedding.example.test", NEXENT_SPARK_LOW_ID="not-an-id",
               NEXENT_SPARK_HIGH_ID="12")
    results = {item["name"]: item for item in check_environment(env)}
    assert not results["optional_embedding"]["ok"]
    assert not results["effort_profiles"]["ok"]
    assert results["optional_embedding"]["level"] == "warning"


def test_preflight_rejects_development_default_demo_and_numeric_aliases(tmp_path):
    env = valid_environment(tmp_path)
    env.pop("APP_AUTH_MODE")
    env.update(APP_ENV="development", NEXENT_SPARK_NONE_ID="01", NEXENT_SPARK_HIGH_ID="1",
               NEXENT_BASE_URL="http://host:99999")
    results = check_environment(env, strict_production=False)
    assert {check["name"] for check in results if check["level"] == "error"} == {
        "authentication", "effort_profiles", "nexent_base_url"}


def test_preflight_checks_backup_layout_and_knowledge_manifest_without_initialising(tmp_path):
    env = valid_environment(tmp_path)
    env.update(KNOWLEDGE_DIR=str(tmp_path))
    for relative in ("app.db", "accounts.db", "nested/integration.db"):
        env["INTEGRATION_DB_PATH"] = str(tmp_path / "data" / relative)
        assert {c["name"] for c in check_environment(env) if not c["ok"]} == {
            "integration_database", "knowledge_directory"}
    env.update(INTEGRATION_DB_PATH=str(tmp_path / "separate" / "integration.db"), KNOWLEDGE_DIR="knowledge")
    assert all(c["ok"] for c in check_environment(env))
    assert not list(tmp_path.iterdir())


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
    for body in (b"[]", b"null", b'{"status":"ok","patient_adapter":"nexent","patient_agent":42,"feedback_agent":"f"}'):
        assert not check_health("http://127.0.0.1:8000/health")["ok"]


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


def test_selected_models_require_full_config_without_leaking_values(tmp_path):
    from app.integration.selected_models import TEACHER_MODELS
    env = valid_environment(tmp_path)

    def failures():
        results = check_environment(env, selected_models=True)
        assert "secret-api-value" not in str(results)
        return {r["name"] for r in results if not r["ok"] and r["name"].startswith("M")}

    assert failures() == {"M03_shared", "M10_profiles", "M13_embedding", "M13_rerank", "M13_ocr"}
    env.update(TEACHER_MODELS, NEXENT_CHAT_MODEL_ID="1", NEXENT_SPARK_NONE_ID="2",
               NEXENT_SPARK_LOW_ID="3", NEXENT_SPARK_HIGH_ID="4")
    for role in ("OCR", "EMBEDDING", "RERANK"):
        env[role + "_BASE_URL"] = "https://example.test"
        env[role + "_API_KEY"] = "secret-api-value"
    assert not failures()
    env.update(OCR_MODEL="other", NEXENT_SPARK_LOW_ID="4")
    assert failures() == {"M10_profiles", "M13_ocr"}


def test_preflight_role_pairs_reject_mixed_or_incomplete_routes(tmp_path):
    env = valid_environment(tmp_path)
    env.update(NEXENT_SPARK_NONE_ID="4", NEXENT_SPARK_LOW_PATIENT_AGENT="p1",
               NEXENT_SPARK_LOW_FEEDBACK_AGENT="f1", NEXENT_SPARK_HIGH_PATIENT_AGENT="p2",
               NEXENT_SPARK_HIGH_FEEDBACK_AGENT="f2")
    def passes(**changes):
        rows = check_environment({**env, **changes}, selected_models=True)
        return all(row["ok"] for row in rows if row["name"] in ("M10_profiles", "effort_profiles"))
    assert passes()
    assert not passes(NEXENT_SPARK_LOW_ID="5")
    assert not passes(NEXENT_SPARK_HIGH_FEEDBACK_AGENT="")
    assert not passes(NEXENT_SPARK_HIGH_PATIENT_AGENT="p1")


def test_teacher_preset_is_opt_in_and_scopes_shared_key_to_selected_endpoints(tmp_path, monkeypatch):
    from app.integration.config import IntegrationSettings
    from app.integration.selected_models import TEACHER_ENDPOINTS
    for role in TEACHER_ENDPOINTS:
        for suffix in ("_MODEL", "_API_KEY", "_BASE_URL"):
            monkeypatch.delenv(role + suffix, raising=False)
    monkeypatch.delenv("TEACHER_MAAS_PRESET", raising=False)
    monkeypatch.setenv("PHASE2_API_KEY", "synthetic-key")
    assert not IntegrationSettings.from_env().embedding_enabled
    monkeypatch.setenv("TEACHER_MAAS_PRESET", "1")
    settings = IntegrationSettings.from_env()
    assert settings.embedding_enabled and settings.rerank_enabled and settings.ocr_enabled
    assert settings.ocr_api_key == "synthetic-key" and settings.ocr_model == "xoppaddleocrv16"
    monkeypatch.setenv("EMBEDDING_BASE_URL", "https://example.test")
    monkeypatch.setenv("OCR_MODEL", "other")
    monkeypatch.setenv("RERANK_API_KEY", "separate")
    settings = IntegrationSettings.from_env()
    assert not settings.embedding_api_key and not settings.ocr_api_key
    assert settings.rerank_api_key == "separate"
    env = dict(valid_environment(tmp_path), TEACHER_MAAS_PRESET="1", PHASE2_API_KEY="synthetic-key")
    checks = check_environment(env, selected_models=True)
    assert "synthetic-key" not in str(checks)
    assert sum(r["ok"] for r in checks if r["name"].startswith("M13_")) == 3
