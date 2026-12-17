import json

import httpx
import pytest

from app.integration.turns import TurnStore
from scripts.check_specialty_rounds import failure_summary
from scripts.local_nexent import MCP_URL, fetch_settings


@pytest.mark.parametrize("issue", ["wrong_url", "read_only", "not_copyable", "unpublished", None])
def test_local_config_checks_own_roles_and_service(issue):
    roles = dict(NEXENT_PATIENT_AGENT_SINGLE="p", NEXENT_FEEDBACK_AGENT="f",
                 NEXENT_PATIENT_PROTOCOL="single", NEXENT_FEEDBACK_PROTOCOL="compact")
    service = dict(remote_mcp_server_name="digital_patient_trusted", enabled=True,
                   remote_mcp_server=MCP_URL if issue != "wrong_url" else "http://example.invalid/mcp",
                   permission="EDIT" if issue != "read_only" else "READ",
                   custom_headers={"Authorization": "Bearer " + "x" * 24})

    def handle(request):
        if request.url.path == "/user/signin":
            return httpx.Response(200, json={"data": {"user": {"id": "test-owner"}}})
        assert request.method == "GET"
        if request.url.path == "/agent/published_list":
            return httpx.Response(200, json=[{"name": "p", "is_available": True},
                                             {"name": "f", "is_available": issue != "unpublished"}])
        if request.url.path == "/mcp/list":
            return httpx.Response(200, json={"remote_mcp_server_list": [service]})
        assert request.url.path == "/user/tokens" and request.url.params["user_id"] == "test-owner"
        return httpx.Response(200, json={"data": [{"can_copy": issue != "not_copyable", "access_key": "example"}]})

    with httpx.Client(base_url="http://test", transport=httpx.MockTransport(handle)) as client:
        if issue:
            with pytest.raises(SystemExit):
                fetch_settings(client, roles, ("demo", "test"))
        else:
            config = fetch_settings(client, roles, ("demo", "test"))
            assert config["NEXENT_MODE"] == "nexent" and config["MCP_SERVICE_TOKEN"] == "x" * 24


def test_failure_report_never_borrows_a_previous_turn_or_exports_payload(tmp_path):
    store = TurnStore(tmp_path / "trace.db")
    turn, _ = store.issue(kind="patient", owner_id="test", session_id="s", case_id="c", case_version=6,
                          request_id="ask-1", state_version=1, question="private", candidate_fact_ids=[])
    store.record_boundary(turn.turn_id, "nexent_run_failed",
                          json.dumps({"kind": "timeout", "elapsed_ms": 1500, "detail": "private"}))
    store.cancel(turn.turn_id, "run_failed")
    assert failure_summary(store, "s", "feedback") == {"issued": False}
    assert failure_summary(store, "s", "ask-2") == {"issued": False}
    report = failure_summary(store, "s", "ask-1")
    assert report["kind"] == "timeout" and report["elapsed_ms"] == 1500
    assert "private" not in json.dumps(report)
