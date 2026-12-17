from __future__ import annotations

import os
import math
from dataclasses import dataclass, field
from pathlib import Path

from .selected_models import teacher_environment

ROOT = Path(__file__).resolve().parents[3]
LEVELS = ("none", "low", "high")


def runtime_mode(env):
    mode = env.get("NEXENT_MODE", "").strip().lower() or "auto"
    if mode not in {"auto", "nexent", "spark", "simulator"}:
        raise ValueError("NEXENT_MODE must be auto, nexent, spark or simulator")
    if mode != "auto":
        return mode
    # Once a tenant key is configured never silently turn an outage into simulation.
    if env.get("NEXENT_API_KEY", "").strip():
        return "nexent"
    return "spark" if env.get("SPARK_CHAT_API_KEY", "").strip() else "simulator"


def effort_agents_from_env(env):
    """Published patient/feedback pairs for tenants using role-level overrides."""
    pairs = []
    for level in LEVELS:
        prefix = "NEXENT_SPARK_" + level.upper()
        patient = env.get(prefix + "_PATIENT_AGENT", "").strip()
        feedback = env.get(prefix + "_FEEDBACK_AGENT", "").strip()
        if patient or feedback:
            pairs.append((level, patient, feedback))
    return tuple(pairs)


def validate_effort_agents(pairs, id_levels, patient, feedback):
    used = set()
    levels = set(id_levels)
    for level, p, f in pairs:
        if (level not in LEVELS or level in levels or not p or not f or p == f
                or p == feedback or f == patient or p in used or f in used
                or not p.isprintable() or not f.isprintable()):
            raise ValueError("Each effort requires either a model ID or a distinct patient/feedback agent pair")
        used.update((p, f))
        levels.add(level)


def data_directory() -> Path:
    return (ROOT / Path(os.getenv("APP_DATA_DIR") or "backend/data").expanduser()).resolve()


def _float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number") from exc
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a finite positive number")
    return value


@dataclass(frozen=True)
class IntegrationSettings:
    """Server-side integration settings. Values are read from the process environment only."""

    mode: str
    nexent_base_url: str
    nexent_api_key: str
    patient_agent_name: str
    feedback_agent_name: str
    connect_timeout_s: float
    first_event_timeout_s: float
    total_timeout_s: float
    turn_ttl_s: float
    mcp_service_token: str
    integration_db_path: Path
    knowledge_dir: Path
    feedback_protocol: str = "review_tool"
    # dual: get_turn_context -> submit_fact_selection; single: one submit_fact_selection with the
    # turn's authorised candidates provided inline in the query.
    patient_protocol: str = "dual"
    patient_agent_single: str = ""
    # Optional text-embedding service for teacher-side semantic teaching-basis search.
    # Empty values disable the feature; keys stay in the protected process environment.
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    embedding_model: str = ""
    # Optional rerank service for the teacher-side basis shortlist; same trust level as the
    # embedding settings: empty values disable the feature, keys stay in the process environment.
    rerank_base_url: str = ""
    rerank_api_key: str = ""
    rerank_model: str = ""
    # Optional OCR service for teacher-side checklist text drafts; same trust level as the other
    # model settings: empty values disable the feature, keys stay in the process environment.
    ocr_base_url: str = ""
    ocr_api_key: str = ""
    ocr_model: str = ""
    # Each ID is a separately configured Nexent profile of the same Spark model.
    effort_profiles: tuple[tuple[str, int], ...] = ()
    chat_model_id: int | None = None
    spark_key: str = field(default="", repr=False)
    effort_agents: tuple[tuple[str, str, str], ...] = ()
    patient_timeout_s: float = 15.0

    @classmethod
    def from_env(cls) -> "IntegrationSettings":
        teacher = teacher_environment(os.environ)
        return cls(
            mode=runtime_mode(os.environ),
            spark_key=os.getenv("SPARK_CHAT_API_KEY", "").strip(),
            nexent_base_url=os.getenv("NEXENT_BASE_URL", "").strip().rstrip("/"),
            nexent_api_key=os.getenv("NEXENT_API_KEY", ""),
            patient_agent_name=os.getenv("NEXENT_PATIENT_AGENT", os.getenv("NEXENT_AGENT_NAME", "")).strip(),
            feedback_agent_name=os.getenv("NEXENT_FEEDBACK_AGENT", "").strip(),
            connect_timeout_s=_float("NEXENT_CONNECT_TIMEOUT_S", 5.0),
            first_event_timeout_s=_float("NEXENT_FIRST_EVENT_TIMEOUT_S", 20.0),
            total_timeout_s=_float("NEXENT_TOTAL_TIMEOUT_S", 55.0),
            patient_timeout_s=_float("NEXENT_PATIENT_TIMEOUT_S", 15.0),
            turn_ttl_s=_float("TURN_TTL_S", 120.0),
            mcp_service_token=os.getenv("MCP_SERVICE_TOKEN", ""),
            integration_db_path=Path(
                os.getenv("INTEGRATION_DB_PATH", str(data_directory() / "integration.db"))
            ),
            knowledge_dir=Path(os.getenv("KNOWLEDGE_DIR", str(ROOT / "knowledge"))),
            feedback_protocol=os.getenv("NEXENT_FEEDBACK_PROTOCOL", "review_tool").strip(),
            patient_protocol=os.getenv("NEXENT_PATIENT_PROTOCOL", "dual").strip().lower() or "dual",
            patient_agent_single=os.getenv("NEXENT_PATIENT_AGENT_SINGLE", "").strip(),
            embedding_base_url=teacher.get("EMBEDDING_BASE_URL", "").strip().rstrip("/"),
            embedding_api_key=teacher.get("EMBEDDING_API_KEY", ""),
            embedding_model=teacher.get("EMBEDDING_MODEL", "").strip(),
            rerank_base_url=teacher.get("RERANK_BASE_URL", "").strip().rstrip("/"),
            rerank_api_key=teacher.get("RERANK_API_KEY", ""),
            rerank_model=teacher.get("RERANK_MODEL", "").strip(),
            ocr_base_url=teacher.get("OCR_BASE_URL", "").strip().rstrip("/"),
            ocr_api_key=teacher.get("OCR_API_KEY", ""),
            ocr_model=teacher.get("OCR_MODEL", "").strip(),
            chat_model_id=int(os.environ["NEXENT_CHAT_MODEL_ID"]) if os.getenv("NEXENT_CHAT_MODEL_ID") else None,
            effort_agents=effort_agents_from_env(os.environ),
            effort_profiles=tuple((level, int(value)) for level in LEVELS
                                  if (value := os.getenv("NEXENT_SPARK_" + level.upper() + "_ID"))),
        )

    def __post_init__(self):
        validate_effort_agents(self.effort_agents, dict(self.effort_profiles),
                               self.effective_patient_agent, self.feedback_agent_name)
        if self.chat_model_id is not None and (type(self.chat_model_id) is not int or self.chat_model_id < 1):
            raise ValueError("NEXENT_CHAT_MODEL_ID must be a positive tenant model ID")
        if self.effort_profiles and (
            len(dict(self.effort_profiles)) != len(self.effort_profiles)
            or len({i for _, i in self.effort_profiles}) != len(self.effort_profiles)
            or any(k not in ("none", "low", "high") or type(i) is not int or i <= 0
                   for k, i in self.effort_profiles)
        ):
            raise ValueError("Use distinct positive Nexent model IDs for Spark effort profiles")
        if self.feedback_protocol not in {"review_tool", "compact"}:
            raise ValueError("NEXENT_FEEDBACK_PROTOCOL must be review_tool or compact")
        if self.patient_protocol not in {"dual", "single"}:
            raise ValueError("NEXENT_PATIENT_PROTOCOL must be dual or single")
        for name in ("connect_timeout_s", "first_event_timeout_s", "total_timeout_s", "patient_timeout_s", "turn_ttl_s"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be a finite positive number")
        for field in ("integration_db_path", "knowledge_dir"):
            path = Path(getattr(self, field)).expanduser()
            object.__setattr__(self, field, (ROOT / path).resolve())

    @property
    def uses_nexent(self) -> bool:
        return self.mode == "nexent"

    @property
    def effective_patient_agent(self) -> str:
        if self.patient_protocol == "single" and self.patient_agent_single:
            return self.patient_agent_single
        return self.patient_agent_name

    def patient_mode(self):
        return self.role_mode("patient")

    def role_mode(self, role):
        if self.mode == "spark":
            return "spark" if self.spark_key else "incomplete"
        if not self.uses_nexent:
            return "simulator"
        configured = (self.nexent_base_url, self.nexent_api_key,
                      self.agent_for(role, self.default_effort()))
        return "nexent" if all(value.strip() for value in configured) else "incomplete"

    def requested_model_id(self, effort: str | None) -> int | None:
        if not self.uses_nexent:
            return None
        return self.chat_model_id if effort is None else dict(self.effort_profiles).get(effort)

    def default_effort(self) -> str | None:
        if self.mode == "spark":
            return "none"
        return "none" if self.chat_model_id is None and "none" in self.efforts() else None

    def efforts(self) -> list[str]:
        configured = set(dict(self.effort_profiles)) | {row[0] for row in self.effort_agents}
        return [level for level in LEVELS if self.uses_nexent and level in configured]

    def agent_for(self, role: str, effort: str | None) -> str:
        if role not in ("patient", "feedback"):
            raise ValueError("Unknown teaching role")
        if self.mode == "spark":
            from .selected_models import CHAT
            return CHAT
        for level, patient, feedback in self.effort_agents:
            if self.uses_nexent and level == effort:
                return patient if role == "patient" else feedback
        return self.effective_patient_agent if role == "patient" else self.feedback_agent_name

    @property
    def embedding_enabled(self) -> bool:
        return bool(self.embedding_base_url and self.embedding_api_key and self.embedding_model)

    @property
    def rerank_enabled(self) -> bool:
        return bool(self.rerank_base_url and self.rerank_api_key and self.rerank_model)

    @property
    def ocr_enabled(self) -> bool:
        return bool(self.ocr_base_url and self.ocr_api_key and self.ocr_model)
