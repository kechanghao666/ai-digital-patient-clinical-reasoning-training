from __future__ import annotations

import asyncio
from functools import lru_cache
from urllib.parse import urlsplit
import json
import logging
import time
from dataclasses import dataclass, field
from collections.abc import Callable
from typing import Any

import httpx

from .config import IntegrationSettings

logger = logging.getLogger(__name__)


def _event_error_detail(event: dict) -> str:
    """De-identified platform error summary: only error-code style fields, truncated."""
    for key in ("error_code", "error", "code", "message", "reason", "content"):
        value = event.get(key)
        if isinstance(value, str) and value.strip():
            return f"{key}={value.strip()[:160]}"
    return "no-detail"


_PHASE_ALIASES = {
    "begin": "begin",
    "start": "begin",
    "started": "begin",
    "rollback": "rollback",
    "rolled_back": "rollback",
    "abort": "rollback",
    "reset": "rollback",
    "commit": "commit",
    "committed": "commit",
}


def _safe_attempt_id(value: Any) -> str | int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned and len(cleaned) <= 64 and not any(
            marker in cleaned.lower() for marker in ("bearer", "secret", "token", "api_key")
        ):
            return cleaned
    return None


def _safe_request_id(value: Any) -> str | None:
    """Return a bounded opaque correlation id suitable for an HTTP header and audit record."""
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 128 or any(ord(char) < 33 or ord(char) > 126 for char in cleaned):
        return None
    return cleaned


def _parse_attempt_control(event: dict[str, Any], index: int, at_ms: int) -> dict[str, Any]:
    """Extract fixed, de-identified fields for one Nexent model_attempt_control SSE event."""
    sources: list[dict[str, Any]] = [event]
    for key in ("metadata", "data", "payload", "control_data"):
        nested = event.get(key)
        if isinstance(nested, dict):
            sources.append(nested)
    raw_content = event.get("content")
    if isinstance(raw_content, dict):
        sources.append(raw_content)
    elif isinstance(raw_content, str):
        stripped = raw_content.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, dict):
                    sources.append(parsed)
            except json.JSONDecodeError:
                pass

    phase = "unknown"
    for src in sources:
        for key in ("phase", "action", "control", "stage", "status"):
            val = src.get(key)
            if isinstance(val, str) and val.strip().lower() in _PHASE_ALIASES:
                phase = _PHASE_ALIASES[val.strip().lower()]
                break
        if phase != "unknown":
            break
    if phase == "unknown" and isinstance(raw_content, str):
        token = raw_content.strip().lower()
        if token in _PHASE_ALIASES:
            phase = _PHASE_ALIASES[token]

    attempt_id: str | int | None = None
    for src in sources:
        for key in ("attempt_id", "attempt", "attempt_index"):
            candidate = _safe_attempt_id(src.get(key))
            if candidate is not None:
                attempt_id = candidate
                break
        if attempt_id is not None:
            break

    step: int | None = None
    for src in sources:
        for key in ("step", "step_index", "unit_index"):
            val = src.get(key)
            if isinstance(val, int) and not isinstance(val, bool):
                step = val
                break
        if step is not None:
            break

    return {
        "index": index,
        "phase": phase,
        "attempt_id": attempt_id,
        "step": step,
        "at_ms": at_ms,
    }


def _summarize_attempt_controls(controls: list[dict[str, Any]]) -> dict[str, int]:
    return {
        "total": len(controls),
        "begin": sum(1 for c in controls if c["phase"] == "begin"),
        "rollback": sum(1 for c in controls if c["phase"] == "rollback"),
        "commit": sum(1 for c in controls if c["phase"] == "commit"),
        "unknown": sum(1 for c in controls if c["phase"] == "unknown"),
    }


class NexentError(RuntimeError):
    """A model-safe failure; the message never includes credentials, request bodies or model output.
    ``detail`` carries a truncated platform error summary for the audit store only."""

    def __init__(
        self,
        kind: str,
        message: str,
        detail: str = "",
        *,
        event_types: dict[str, int] | None = None,
        attempt_controls: list[dict[str, Any]] | None = None,
        attempt_summary: dict[str, int] | None = None,
        first_event_ms: int | None = None,
        elapsed_ms: int | None = None,
        http_status: int | None = None,
        transport_error_type: str | None = None,
        request_id: str | None = None,
    ):
        super().__init__(message)
        self.kind = kind
        self.detail = detail
        self.event_types = dict(event_types or {})
        self.attempt_controls = list(attempt_controls or [])
        self.attempt_summary = dict(
            attempt_summary or _summarize_attempt_controls(self.attempt_controls)
        )
        self.first_event_ms = first_event_ms
        self.elapsed_ms = elapsed_ms
        self.http_status = http_status
        self.transport_error_type = transport_error_type
        self.request_id = request_id


@dataclass
class NexentRun:
    request_id: str | None
    conversation_id: int | None
    final_text: str
    event_types: dict[str, int] = field(default_factory=dict)
    attempt_controls: list[dict[str, Any]] = field(default_factory=list)
    attempt_summary: dict[str, int] = field(
        default_factory=lambda: {"total": 0, "begin": 0, "rollback": 0, "commit": 0, "unknown": 0}
    )
    first_event_ms: int | None = None
    first_final_event_ms: int | None = None
    total_ms: int = 0
    stopped: bool = False
    trusted_completion: bool = False
    # Monotonic milliseconds since this run started, at the moment this client first observed the
    # trusted local turn as submitted. MCP records separate wall-clock samples around commit.
    # None when the run ended by the model stream completing instead.
    trusted_completion_ms: int | None = None
    gateway_retry: dict[str, int] | None = None
    workspace_retry_ms: int | None = None
    selection_retry_ms: int | None = None
    client_ready_ms: int | None = None

    def missing_submission_detail(self, calls) -> str:
        """Keep timings and attempt counts when the stream ended without a trusted result."""
        return json.dumps({
            "nexent_request_id": self.request_id,
            "elapsed_ms": self.total_ms,
            "first_event_ms": self.first_event_ms,
            "first_final_event_ms": self.first_final_event_ms,
            "attempt_summary": self.attempt_summary,
            "tool_calls": len(calls),
            "successful_tool_calls": sum(bool(call["ok"]) for call in calls),
        }, separators=(",", ":"))


async def _patient_stream(response, submitted):
    """Do not wait for trailing model prose when a single-turn tool already committed.

    Wake up on real SSE data or a *local* submission; never synthesize tool calls.
    Keep at most one read in flight and close it on timeout or early exit.
    """
    lines = response.aiter_lines()
    if submitted is None:
        async for line in lines:
            yield line
        return
    pending = None
    try:
        while True:
            pending = asyncio.create_task(anext(lines))
            while not (await asyncio.wait({pending}, timeout=0.20))[0]:
                if submitted():
                    yield None
                    return
            try:
                line = pending.result()
            except StopAsyncIteration:
                return
            pending = None
            yield line
    finally:
        if pending is not None:
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)


@lru_cache(maxsize=1)
def _loopback_context():
    # HTTPX constructs a TLS context even for plain local HTTP. Share only
    # immutable trust settings, never sessions, event loops or authorisation.
    return httpx.create_ssl_context(trust_env=False)


class NexentClient:
    """Northbound SSE client. One run per call; tools make automatic retries unsafe.

    The synchronous entry point is used by worker-thread API handlers. Its private event loop
    permits cancelling network reads without leaving a background reader running.
    """

    def __init__(self, settings: IntegrationSettings, transport: httpx.AsyncBaseTransport | None = None):
        if not settings.nexent_base_url or not settings.nexent_api_key:
            raise NexentError("unavailable", "Nexent base URL or API key is not configured")
        self.settings = settings
        self._transport = transport

    def _client(self, read_timeout: float) -> httpx.AsyncClient:
        endpoint = urlsplit(self.settings.nexent_base_url)
        local_http = endpoint.scheme == "http" and endpoint.hostname in {"127.0.0.1", "::1", "localhost"}
        return httpx.AsyncClient(
            base_url=self.settings.nexent_base_url,
            trust_env=not local_http,
            verify=_loopback_context() if local_http else True,
            transport=self._transport,
            timeout=httpx.Timeout(connect=self.settings.connect_timeout_s, read=read_timeout, write=10.0, pool=5.0),
            headers={"Authorization": f"Bearer {self.settings.nexent_api_key}"},
            follow_redirects=False,
        )

    def run(
        self, *, agent_name: str, query: str, metadata: dict[str, Any] | None = None,
        audit_metadata: dict[str, Any] | None = None, idempotency_key: str | None = None,
        conversation_id: int | None = None,
        trusted_completion: Callable[[], bool] | None = None,
        preserve_submission_on_stream_failure: bool = False,
        patient_unstarted: Callable[[], bool] | None = None,
        feedback_unstarted: Callable[[], bool] | None = None,
        retry_empty_selection: Callable[[NexentRun], bool] | None = None,
    ) -> NexentRun:
        started = time.monotonic()

        def attempt() -> NexentRun:
            return asyncio.run(self._run(
                agent_name=agent_name, query=query, metadata=metadata, audit_metadata=audit_metadata,
                idempotency_key=idempotency_key, conversation_id=conversation_id, started=started,
                trusted_completion=trusted_completion,
                preserve_submission_on_stream_failure=preserve_submission_on_stream_failure,
            ))

        try:
            result = attempt()
        except NexentError as exc:
            role = (metadata or {}).get("role")
            # A gateway failure is ambiguous. Retry only on an untouched, open
            # MCP turn, with identical key and the original absolute deadline.
            idle = patient_unstarted if role == "patient" else (
                feedback_unstarted if role == "feedback" and preserve_submission_on_stream_failure else None)
            if (exc.kind == "unavailable" and exc.http_status in {502, 504}
                    and idempotency_key and conversation_id is None and not exc.event_types
                    and time.monotonic() - started < min(self.settings.first_event_timeout_s,
                                                         self.settings.total_timeout_s) * 0.75
                    and trusted_completion and not trusted_completion() and idle and idle()):
                logger.warning("nexent_%s_gateway_retry status=%s first_ms=%s", role, exc.http_status, exc.elapsed_ms)
                result = attempt()
                result.gateway_retry = {"status": exc.http_status, "elapsed_ms": exc.elapsed_ms}
                return result
            # An HTTP 200 can still end with a terminal model rollback inside
            # SSE. A stream "tool" marker alone does not prove an MCP call.
            # Retry once only when the single-selection turn is still untouched.
            if (role == "patient" and retry_empty_selection and exc.kind == "rejected"
                    and exc.http_status == 200 and exc.event_types.get("error")
                    and exc.attempt_summary.get("rollback") and not exc.event_types.get("final_answer")
                    and idempotency_key and conversation_id is None
                    and time.monotonic() - started < min(self.settings.first_event_timeout_s,
                                                         self.settings.total_timeout_s) - 1
                    and trusted_completion and not trusted_completion() and idle and idle()):
                logger.warning("nexent_empty_rollback_retry first_ms=%s", exc.elapsed_ms)
                result = attempt()
                result.selection_retry_ms = exc.elapsed_ms
                return result
            # Nexent can fail to initialise its workdir before the first model
            # attempt. Reuse the same turn, idempotency key and absolute deadlines.
            if not (
                exc.kind == "rejected" and exc.http_status == 200
                and exc.detail.startswith("content=Error in interaction: [Errno 2] No such file or directory: '/mnt/nexent/workdir/")
                and idempotency_key
                and conversation_id is None and not exc.attempt_controls
                and not any(k.startswith(("execution", "model", "tool", "final")) for k in exc.event_types)
                and time.monotonic() - started < min(1, self.settings.first_event_timeout_s)
                and trusted_completion and not trusted_completion()
                and (role == "patient" or (role == "feedback" and preserve_submission_on_stream_failure
                                          and feedback_unstarted and feedback_unstarted()))
            ):
                raise
            failed_ms = exc.elapsed_ms
            logger.warning("nexent_%s_workdir_retry first_failure_ms=%s", role, failed_ms)
            result = attempt()
            result.workspace_retry_ms = failed_ms
            return result

        # A completed stream can contain a rolled-back action and only prose.
        # Never accept that prose. Allow just one recovery under the original
        # turn and deadlines, after checking the authoritative MCP register.
        if (retry_empty_selection and (metadata or {}).get("role") == "patient"
                and idempotency_key and conversation_id is None
                and not result.trusted_completion and result.first_final_event_ms is not None
                and result.attempt_summary["rollback"] > 0
                and time.monotonic() - started < min(self.settings.first_event_timeout_s,
                                                       self.settings.total_timeout_s) - 1
                and trusted_completion and not trusted_completion()
                and retry_empty_selection(result)):
            failed_ms = result.total_ms
            result = attempt()
            result.selection_retry_ms = failed_ms
        return result

    async def _run(
        self, *, agent_name: str, query: str, metadata: dict[str, Any] | None,
        audit_metadata: dict[str, Any] | None, idempotency_key: str | None,
        conversation_id: int | None, started: float,
        trusted_completion: Callable[[], bool] | None,
        preserve_submission_on_stream_failure: bool,
    ) -> NexentRun:
        if not agent_name:
            raise NexentError("unavailable", "Nexent agent name is not configured")
        body: dict[str, Any] = {"agent_name": agent_name, "query": query, "final_answer_mode": "complete"}
        effort = (audit_metadata or {}).get("requested_effort")
        requested_model = self.settings.requested_model_id(effort)
        if effort is not None and requested_model is None:
            role = (metadata or {}).get("role")
            if (effort not in self.settings.efforts() or role not in ("patient", "feedback")
                    or agent_name != self.settings.agent_for(role, effort)):
                raise NexentError("unavailable", "Unconfigured reasoning profile")
        if requested_model is not None:
            body["model_id"] = requested_model
        if metadata:
            body["metadata"] = metadata
        correlation_id = _safe_request_id((audit_metadata or {}).get("request_id"))
        if audit_metadata:
            safe_audit_metadata = dict(audit_metadata)
            if "request_id" in safe_audit_metadata:
                if correlation_id:
                    safe_audit_metadata["request_id"] = correlation_id
                else:
                    safe_audit_metadata.pop("request_id")
            body["meta_data"] = safe_audit_metadata
        if conversation_id is not None:
            body["conversation_id"] = conversation_id
        headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
        if correlation_id:
            headers["X-Request-Id"] = correlation_id
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        budget = self.settings.total_timeout_s
        if ((metadata or {}).get("role") == "patient" and self.settings.patient_protocol == "single"
                and effort in (None, "none", "low")):
            # One deadline across attempts, including streams which keep sending
            # control events without ever submitting an authorised answer.
            budget = min(budget, self.settings.patient_timeout_s)
        deadline = started + budget
        # Reserve a small part of the same budget for advisory stop, never an extra five seconds.
        work_deadline = deadline - min(0.25, budget * 0.25)
        types: dict[str, int] = {}
        attempt_controls: list[dict[str, Any]] = []
        final_parts: list[str] = []
        final_text: str | None = None
        first_event_ms: int | None = None
        first_final_event_ms: int | None = None
        conv_id: int | None = None
        response_status: int | None = None
        failure_event: str | None = None
        failure_detail: str = ""
        completed_by_tool = False
        trusted_completion_ms: int | None = None

        def _attach_diag(err: NexentError) -> NexentError:
            err.event_types = dict(types)
            err.attempt_controls = list(attempt_controls)
            err.attempt_summary = _summarize_attempt_controls(attempt_controls)
            err.first_event_ms = first_event_ms
            err.elapsed_ms = int((time.monotonic() - started) * 1000)
            err.http_status = response_status
            err.request_id = correlation_id
            return err

        # The first-event timer below expires once the stream starts. HTTPX applies
        # read timeouts to every chunk, including quiet periods during generation.
        async with self._client(self.settings.total_timeout_s) as client:
            client_ready_ms = int((time.monotonic() - started) * 1000)
            try:
                if time.monotonic() >= work_deadline:
                    raise TimeoutError
                async with asyncio.timeout_at(work_deadline):
                    async with asyncio.timeout_at(min(work_deadline, started + self.settings.first_event_timeout_s)) as first_timer:
                        async with client.stream("POST", "/nb/v1/chat/run", json=body, headers=headers) as response:
                            response_status = response.status_code
                            conv_id = _conversation_id(response.headers)
                            if response.status_code in (401, 403):
                                raise _attach_diag(NexentError("auth", "Nexent rejected the credentials"))
                            if response.headers.get("x-stream-status", "").lower() == "conflict":
                                raise _attach_diag(NexentError("conflict", "Nexent conversation is still busy"))
                            if response.status_code == 429:
                                raise _attach_diag(NexentError("conflict", "Nexent rate limit reached"))
                            if response.status_code >= 500:
                                raise _attach_diag(NexentError("unavailable", f"Nexent server error {response.status_code}"))
                            if response.status_code >= 400:
                                raise _attach_diag(NexentError("rejected", f"Nexent rejected the request ({response.status_code})"))
                            poll = (trusted_completion if (metadata or {}).get("role") == "patient"
                                    and self.settings.patient_protocol == "single" else None)
                            async for line in _patient_stream(response, poll):
                                if line is None:
                                    completed_by_tool = True
                                    final_text = ""
                                    trusted_completion_ms = int((time.monotonic() - started) * 1000)
                                    break
                                if time.monotonic() >= work_deadline:
                                    raise TimeoutError
                                line = line.strip()
                                if not line.startswith("data:"):
                                    continue
                                payload = line[5:].strip()
                                if not payload or payload == "[DONE]":
                                    continue
                                try:
                                    event = json.loads(payload)
                                except json.JSONDecodeError:
                                    types["malformed"] = types.get("malformed", 0) + 1
                                    continue
                                if not isinstance(event, dict):
                                    types["malformed"] = types.get("malformed", 0) + 1
                                    continue
                                event_type = str(event.get("type", "unknown"))
                                types[event_type] = types.get(event_type, 0) + 1
                                event_at_ms = int((time.monotonic() - started) * 1000)
                                if first_event_ms is None:
                                    first_event_ms = event_at_ms
                                    first_timer.reschedule(None)
                                if event_type == "model_attempt_control" and len(attempt_controls) < 32:
                                    attempt_controls.append(
                                        _parse_attempt_control(event, len(attempt_controls) + 1, event_at_ms)
                                    )
                                if event_type in {"error", "run_error", "failed"}:
                                    # If the trusted MCP tool already committed before a post-tool
                                    # stream/protocol error (e.g. closing prose formatting failure),
                                    # preserve the committed submission instead of discarding it.
                                    if preserve_submission_on_stream_failure and trusted_completion and trusted_completion():
                                        completed_by_tool = True
                                        final_text = ""
                                        trusted_completion_ms = int((time.monotonic() - started) * 1000)
                                        break
                                    failure_event = event_type
                                    failure_detail = _event_error_detail(event)
                                    raise _attach_diag(NexentError("rejected", "Nexent reported a run error", failure_detail))
                                # An SSE event is only a wakeup; completion comes from the trusted local store.
                                if event_type in {"execution_logs", "execution_result"} and trusted_completion and trusted_completion():
                                    completed_by_tool = True
                                    final_text = ""
                                    trusted_completion_ms = int((time.monotonic() - started) * 1000)
                                    break
                                if event_type == "final_answer":
                                    content = event.get("content")
                                    text = content if isinstance(content, str) else ""
                                    if text and first_final_event_ms is None:
                                        first_final_event_ms = int((time.monotonic() - started) * 1000)
                                    phase = event.get("answer_phase")
                                    if phase == "delta":
                                        final_parts.append(text)
                                    elif phase == "complete":
                                        final_text = text if text else "".join(final_parts)
                                    else:
                                        final_text = text
                if (preserve_submission_on_stream_failure and not completed_by_tool
                        and final_text is None and trusted_completion and trusted_completion()):
                    completed_by_tool = True
                    final_text = ""
                    trusted_completion_ms = int((time.monotonic() - started) * 1000)
                if completed_by_tool:
                    stop_outcome = await self._best_effort_stop(client, conv_id, min(deadline, time.monotonic() + 0.25))
                    logger.info("nexent_trusted_submission_received stop_outcome=%s", stop_outcome)
            except NexentError as exc:
                _attach_diag(exc)
                logger.warning(
                    "nexent_run_rejected request_id=%s kind=%s http_status=%s error_event=%s elapsed_ms=%d "
                    "first_event_ms=%s first_final_event_ms=%s event_count=%d event_types=%s",
                    exc.request_id, exc.kind, response_status, failure_event,
                    int((time.monotonic() - started) * 1000),
                    first_event_ms, first_final_event_ms, sum(types.values()),
                    json.dumps(types, ensure_ascii=False),
                )
                raise
            except (TimeoutError, httpx.TimeoutException) as exc:
                if preserve_submission_on_stream_failure and trusted_completion and trusted_completion():
                    completed_by_tool = True
                    final_text = ""
                    trusted_completion_ms = int((time.monotonic() - started) * 1000)
                stop_outcome = await self._best_effort_stop(client, conv_id, deadline)
                if completed_by_tool:
                    logger.info("nexent_trusted_submission_received_on_timeout stop_outcome=%s", stop_outcome)
                else:
                    logger.warning("nexent_run_failed request_id=%s kind=timeout elapsed_ms=%d client_ready_ms=%d first_event_ms=%s first_final_event_ms=%s event_count=%d stop_outcome=%s",
                                   correlation_id, int((time.monotonic() - started) * 1000), client_ready_ms, first_event_ms,
                                   first_final_event_ms, sum(types.values()), stop_outcome)
                    raise _attach_diag(NexentError("timeout", "Nexent did not complete within the time limit")) from exc
            except httpx.TransportError as exc:
                if preserve_submission_on_stream_failure and trusted_completion and trusted_completion():
                    completed_by_tool = True
                    final_text = ""
                    trusted_completion_ms = int((time.monotonic() - started) * 1000)
                stop_outcome = await self._best_effort_stop(client, conv_id, deadline)
                if completed_by_tool:
                    logger.info("nexent_trusted_submission_received_on_disconnect stop_outcome=%s", stop_outcome)
                else:
                    logger.warning("nexent_run_failed request_id=%s kind=unavailable elapsed_ms=%d client_ready_ms=%d first_event_ms=%s first_final_event_ms=%s event_count=%d stop_outcome=%s",
                                   correlation_id, int((time.monotonic() - started) * 1000), client_ready_ms, first_event_ms,
                                   first_final_event_ms, sum(types.values()), stop_outcome)
                    raise _attach_diag(NexentError(
                        "unavailable", "Connection to Nexent was lost",
                        transport_error_type=type(exc).__name__,
                    )) from exc
        if not completed_by_tool and time.monotonic() >= work_deadline:
            raise _attach_diag(NexentError("timeout", "Nexent did not complete within the time limit"))
        if final_text is None and final_parts:
            final_text = "".join(final_parts)
        if final_text is None:
            raise _attach_diag(NexentError("protocol", "Nexent stream ended without a final answer"))
        return NexentRun(
            request_id=correlation_id,
            conversation_id=conv_id, final_text=final_text, event_types=types,
            attempt_controls=attempt_controls,
            attempt_summary=_summarize_attempt_controls(attempt_controls),
            client_ready_ms=client_ready_ms, first_event_ms=first_event_ms, first_final_event_ms=first_final_event_ms,
            total_ms=int((time.monotonic() - started) * 1000),
            trusted_completion=completed_by_tool,
            trusted_completion_ms=trusted_completion_ms,
        )

    async def _best_effort_stop(self, client: httpx.AsyncClient, conversation_id: int | None, deadline: float) -> str:
        remaining = deadline - time.monotonic()
        if conversation_id is None:
            return "no_conversation"
        if remaining <= 0:
            return "budget_exhausted"
        try:
            async with asyncio.timeout_at(deadline):
                response = await client.get(f"/nb/v1/chat/stop/{conversation_id}")
                return "acknowledged" if 200 <= response.status_code < 300 else "rejected"
        except (TimeoutError, httpx.TimeoutException):
            return "timeout"
        except Exception as exc:  # Stop is advisory; the caller still cancels the trusted turn token.
            logger.debug("nexent_stop_failed kind=%s", type(exc).__name__)
            return "failed"


def _conversation_id(headers: httpx.Headers) -> int | None:
    for name in ("conversation_id", "x-conversation-id"):
        raw = headers.get(name)
        if raw and raw.strip().isdigit():
            return int(raw.strip())
    return None
