"""Cross-check sealed events, feedback references and both score views in O9 reports."""
from __future__ import annotations


def evidence_problems(run: dict) -> list[str]:
    problems = []
    teacher = (run.get("feedback") or {}).get("teacher") or {}
    original = teacher.get("original") or {}
    snapshot = teacher.get("score_snapshot") or {}
    seal = run.get("seal_seq")
    if (not run.get("session_id") or teacher.get("session_id") != run["session_id"]
            or snapshot.get("session_id") != run["session_id"]
            or type(seal) is not int or seal < 1 or snapshot.get("seal_seq") != seal):
        return ["seal_mismatch"]
    events = teacher.get("events") or []
    student = run.get("events") or []
    if (len(events) != seal or len(student) < seal
            or any(e.get("seq") != i or not e.get("event_id") or not e.get("action")
                   or student[i - 1].get("seq") != i or student[i - 1].get("action") != e["action"]
                   for i, e in enumerate(events, 1))):
        return ["event_mismatch"]
    index = {event["event_id"]: event["seq"] for event in events}
    if len(index) != seal:
        problems.append("duplicate_event")
    if teacher.get("original_evidence_conflicts"):
        problems.append("original_evidence_conflict")
    for item in original.get("items") or []:
        refs = item.get("evidence_event_ids")
        if not isinstance(refs, list) or any(ref not in index for ref in refs):
            problems.append("feedback_reference_mismatch")
            break

    def score_rows(items):
        return {(r.get("stage"), r.get("item_id")):
                (r.get("score"), r.get("max_score"), r.get("evidence_event_ids")) for r in items}

    scores = run.get("score_items") or []
    frozen = snapshot.get("items") or []
    if (not scores or len(scores) != len(frozen) or len(score_rows(scores)) != len(scores)
            or score_rows(scores) != score_rows(frozen)):
        problems.append("score_snapshot_mismatch")
    for item in scores:
        refs = item.get("evidence_event_ids") or []
        if any(ref not in index for ref in refs) or item.get("evidence_seqs") != [index[r] for r in refs]:
            problems.append("score_reference_mismatch")
            break
    return problems
