"""Student-visible projections of saved submissions."""
from typing import Any

from .models import CaseDefinition, SessionState


def _safe_differential(candidates: Any) -> list[dict[str, Any]]:
    if not isinstance(candidates, list):
        return []
    safe = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        safe.append(
            {
                "candidate_id": str(candidate.get("candidate_id", "")),
                "supporting_evidence": [
                    str(value) for value in candidate.get("supporting_evidence", [])
                    if isinstance(value, str)
                ],
                "opposing_evidence": [
                    str(value) for value in candidate.get("opposing_evidence", [])
                    if isinstance(value, str)
                ],
                "evidence_event_ids": [
                    str(value) for value in candidate.get("evidence_event_ids", [])
                    if isinstance(value, str)
                ],
            }
        )
    return safe


def _safe_treatment(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    parameters = payload.get("parameters", {})
    return {
        "treatment_id": str(payload.get("treatment_id", "")),
        "parameters": parameters if isinstance(parameters, dict) else {},
        "confirm_execution": bool(payload.get("confirm_execution", False)),
    }


def safe_submissions(state: SessionState, case: CaseDefinition) -> dict[str, Any]:
    treatment = _safe_treatment(state.treatment_submission)
    if treatment.get("treatment_id"):
        names = {t.treatment_id: t.name for t in case.treatments}
        treatment["treatment_name"] = names.get(treatment["treatment_id"], treatment["treatment_id"])
    return {
        "diagnosis": (state.diagnosis_submission or {}).get("diagnosis"),
        "differential": _safe_differential((state.differential_submission or {}).get("candidates", [])),
        "treatment": treatment if treatment.get("treatment_id") else None,
    }
