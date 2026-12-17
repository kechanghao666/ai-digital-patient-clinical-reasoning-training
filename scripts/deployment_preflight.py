"""Read-only deployment configuration checks; never prints credentials or mutates data."""
from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Mapping
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]

import sys
sys.path.insert(0, str(ROOT / "backend"))
try:
    from app.integration.config import LEVELS, runtime_mode, effort_agents_from_env, validate_effort_agents
    from app.integration.selected_models import CHAT, TEACHER_MODELS, teacher_environment
finally:
    sys.path.pop(0)


def resolved_path(raw: str, default: Path) -> Path:
    value = Path(raw).expanduser() if raw else default
    return (ROOT / value).resolve()


def check_environment(env: Mapping[str, str], *, strict_production: bool = True, selected_models: bool = False) -> list[dict]:
    env = teacher_environment(env)
    checks: list[dict] = []

    def add(name: str, ok: bool, detail: str, level: str = "error") -> None:
        checks.append({"name": name, "ok": bool(ok), "level": level if not ok else "ok", "detail": detail})

    app_env = env.get("APP_ENV", "production").strip().lower()
    auth_mode = env.get("APP_AUTH_MODE", "demo" if app_env == "development" else "local")
    add("app_environment", app_env == "production" or (not strict_production and app_env == "development"),
        "production required" if strict_production else "development accepted for this preflight")
    add("authentication", auth_mode == "local", "local account authentication required; demo identity is not allowed")
    try:
        mode = runtime_mode(env)
    except ValueError:
        mode = "invalid"
    direct = mode == "spark" and not selected_models
    if direct:
        add("model_mode", True, "Direct Spark; no Nexent acceptance implied")
        add("spark_chat_key", bool(env.get("SPARK_CHAT_API_KEY", "").strip()), "SPARK_CHAT_API_KEY required")
        patient_agent = ""
    else:
        add("model_mode", mode == "nexent",
            "Use nexent or auto with a tenant key; simulator does not call the model platform")

        base_url = env.get("NEXENT_BASE_URL", "").strip()
        try:
            parsed = urlsplit(base_url)
            safe_url = (parsed.scheme in {"http", "https"} and bool(parsed.hostname) and not parsed.username
                        and not parsed.password and not parsed.query and not parsed.fragment
                        and parsed.port != 0 and not any(c.isspace() for c in base_url)
                        and not re.search(r"/nb/v1/?$", parsed.path))
        except ValueError:
            safe_url = False
        add("nexent_base_url", safe_url,
            "HTTP(S) base URL without credentials/query; omit the /nb/v1 API suffix")
        add("nexent_api_key", bool(env.get("NEXENT_API_KEY", "").strip()), "configured" if env.get("NEXENT_API_KEY", "").strip() else "missing")
        patient_protocol = env.get("NEXENT_PATIENT_PROTOCOL", "dual").strip().lower() or "dual"
        add("patient_protocol", patient_protocol in {"single", "dual"}, "single or dual")
        patient_agent = env.get("NEXENT_PATIENT_AGENT", env.get("NEXENT_AGENT_NAME", "")).strip()
        if patient_protocol == "single":
            patient_agent = env.get("NEXENT_PATIENT_AGENT_SINGLE", "").strip() or patient_agent
        add("patient_agent", bool(patient_agent), "published patient agent name required")
        feedback_protocol = env.get("NEXENT_FEEDBACK_PROTOCOL", "review_tool").strip()
        add("feedback_protocol", feedback_protocol in {"review_tool", "compact"}, "review_tool or compact")
        add("feedback_agent", bool(env.get("NEXENT_FEEDBACK_AGENT", "").strip()),
            "published feedback agent name required")

        token = env.get("MCP_SERVICE_TOKEN", "")
        add("mcp_service_token", len(token.strip()) >= 16 and token == token.strip(),
            "at least 16 characters without surrounding whitespace; value is never displayed")
        try:
            port = int(env.get("MCP_PORT", "8765"))
            transport = env.get("MCP_TRANSPORT", "streamable-http")
            add("mcp_listener", 1 <= port <= 65535 and bool(env.get("MCP_HOST", "127.0.0.1").strip())
                and transport in {"streamable-http", "sse"},
                "host and TCP port must be configured")
        except ValueError:
            add("mcp_listener", False, "MCP_PORT must be an integer from 1 to 65535")

    positive_fields = {
        "NEXENT_CONNECT_TIMEOUT_S": "5", "NEXENT_FIRST_EVENT_TIMEOUT_S": "20",
        "NEXENT_TOTAL_TIMEOUT_S": "55", "TURN_TTL_S": "120",
    }
    positive: dict[str, float] = {}
    for key, default in positive_fields.items():
        try:
            value = float(env.get(key, "").strip() or default)
            valid = value > 0 and value < float("inf")
            add(key, valid, "finite positive seconds")
            if valid:
                positive[key] = value
        except (TypeError, ValueError):
            add(key, False, "must be a finite positive number")
    if {"NEXENT_CONNECT_TIMEOUT_S", "NEXENT_FIRST_EVENT_TIMEOUT_S", "NEXENT_TOTAL_TIMEOUT_S"} <= positive.keys():
        add("timeout_order", positive["NEXENT_TOTAL_TIMEOUT_S"] >= positive["NEXENT_CONNECT_TIMEOUT_S"],
            "total request timeout must cover connection timeout")

    data_dir = resolved_path(env.get("APP_DATA_DIR", ""), ROOT / "backend/data")
    integration_db = resolved_path(env.get("INTEGRATION_DB_PATH", ""), data_dir / "integration.db")
    knowledge_dir = resolved_path(env.get("KNOWLEDGE_DIR", ""), ROOT / "knowledge")
    def directory_possible(path: Path) -> bool:
        return all(not part.exists() or part.is_dir() for part in (path, *path.parents))

    data_ok = directory_possible(data_dir)
    db_ok = (env.get("INTEGRATION_DB_PATH") != "" and directory_possible(integration_db.parent)
             and (not integration_db.exists() or integration_db.is_file())
             and data_dir != integration_db and not data_dir.is_relative_to(integration_db)
             and (not integration_db.is_relative_to(data_dir) or integration_db == data_dir / "integration.db"))
    knowledge_ok = (env.get("KNOWLEDGE_DIR") != ""
                    and (knowledge_dir / "teaching_basis" / "manifest.json").is_file())
    add("data_directory", data_ok, "path shape is valid; no files were created or changed")
    add("integration_database", db_ok, "use integration.db within APP_DATA_DIR or a separate file outside it")
    add("knowledge_directory", knowledge_ok, "knowledge directory must contain teaching_basis/manifest.json")

    optional_groups = {
        "embedding": ("EMBEDDING_BASE_URL", "EMBEDDING_API_KEY", "EMBEDDING_MODEL"),
        "rerank": ("RERANK_BASE_URL", "RERANK_API_KEY", "RERANK_MODEL"),
        "ocr": ("OCR_BASE_URL", "OCR_API_KEY", "OCR_MODEL"),
    }
    for feature, fields in optional_groups.items():
        populated = sum(bool(env.get(field, "").strip()) for field in fields)
        add(f"optional_{feature}", populated in {0, len(fields)},
            "disabled or all three endpoint, credential and model fields configured", "warning")
    effort_ids = [env.get(f"NEXENT_SPARK_{name.upper()}_ID", "") for name in LEVELS]
    pairs = effort_agents_from_env(env)
    levels = {level for level, value in zip(LEVELS, effort_ids) if value}
    try:
        validate_effort_agents(pairs, levels, patient_agent, env.get("NEXENT_FEEDBACK_AGENT", "").strip())
        selected = [int(value) for value in effort_ids if value]
        valid_ids = all(value > 0 for value in selected) and len(set(selected)) == len(selected)
    except ValueError:
        valid_ids = False
    add("effort_profiles", valid_ids, "Use distinct positive IDs or distinct published agent pairs, one route per level")
    shared = env.get("NEXENT_CHAT_MODEL_ID", "")
    valid_shared = shared.isascii() and shared.isdigit() and 0 < len(shared) < 20 and int(shared) > 0
    add("chat_model", not shared or valid_shared,
        "optional shared default must be a positive tenant model ID")
    if selected_models:
        add("M03_shared", valid_shared,
            f"Set NEXENT_CHAT_MODEL_ID for {CHAT}; verify tenant mapping separately")
        add("M10_profiles", valid_ids and len(levels) + len(pairs) == len(LEVELS),
            "Three-profile test requires NONE, LOW and HIGH model IDs or published role pairs")
        for feature, fields in optional_groups.items():
            expected = TEACHER_MODELS[fields[-1]]
            missing = [key for key in fields if not env.get(key, "").strip()]
            add("M13_" + feature, not missing and env.get(fields[-1], "").strip() == expected,
                "Missing: " + ", ".join(missing) if missing else f"Expected {expected}")
    return checks


def check_health(url: str, expected: str = "nexent") -> dict:
    try:
        with urlopen(url, timeout=3) as response:
            if response.status != 200:
                return {"name": "live_health", "ok": False, "level": "error", "detail": "health endpoint did not return HTTP 200"}
            body = json.loads(response.read(65536))
        ok = (isinstance(body, dict) and body.get("status") == "ok" and body.get("patient_adapter") == expected
              and ("role_configuration" not in body or
                   body["role_configuration"] == {"patient": expected, "feedback": expected})
              and all(isinstance(body.get(key), str) and body[key].strip()
                      for key in ("patient_agent", "feedback_agent")))
        return {"name": "live_health", "ok": ok, "level": "ok" if ok else "error",
                "detail": "running API reports expected mode and both roles" if ok else
                "health endpoint is alive but does not report the configured business path"}
    except (OSError, URLError, ValueError, TimeoutError):
        return {"name": "live_health", "ok": False, "level": "error", "detail": "health endpoint unavailable or invalid JSON"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-development", action="store_true",
                        help="allow development APP_ENV while retaining local authentication and Nexent checks")
    parser.add_argument("--health-url", help="optionally inspect a running API /health endpoint")
    parser.add_argument("--selected-models", action="store_true",
                        help="check four selected model settings and three profiles, without inference")
    args = parser.parse_args()
    checks = check_environment(os.environ, strict_production=not args.allow_development, selected_models=args.selected_models)
    if args.health_url:
        expected = "spark" if any(c["name"] == "spark_chat_key" for c in checks) else "nexent"
        checks.append(check_health(args.health_url, expected))
    print(json.dumps({"ok": all(item["ok"] or item["level"] == "warning" for item in checks),
                      "read_only": True, "checks": checks}, ensure_ascii=False, indent=2))
    return 0 if all(item["ok"] or item["level"] == "warning" for item in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
