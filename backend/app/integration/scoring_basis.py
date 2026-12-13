"""Item-level scoring-basis view for the teacher case editor.

The knowledge library used by the feedback chain stays untouched. This module
joins the case rubric with a separate, version-bound scoring-basis manifest so a
teacher can inspect every rubric item, its source locator, applicable conditions,
known exceptions and pending clinical questions.

Status ladder (weakest to strongest evidence, never inflated):
``version_not_covered`` / ``missing`` / ``generic_only`` -> ``candidate_literature``
/ ``existing_draft`` -> ``source_located``. An item only counts as "located" when
the basis itself declares ``source_quality=located`` and every referenced source
carries a concrete locator (section, table, figure or recommendation).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..models import CaseDefinition
from .knowledge import KnowledgeStore, STAGES

MANIFEST_RELATIVE_PATH = Path("scoring_basis") / "manifest.json"

VALID_SOURCE_QUALITIES = {"located", "candidate_literature", "existing_draft"}


def _load_manifest(knowledge: KnowledgeStore) -> dict[str, Any] | None:
    path = knowledge.directory / MANIFEST_RELATIVE_PATH
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _source_map(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["source_id"]: item for item in manifest.get("sources", [])}


def _basis_map(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["basis_id"]: item for item in manifest.get("basis", [])}


def _source_records(
    source_ids: list[str],
    sources: dict[str, dict[str, Any]],
    relation: str,
    located_references: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    records = []
    for source_id in source_ids:
        source = sources.get(source_id)
        if source is None:
            continue
        reference = (located_references or {}).get(source_id, "")
        records.append({
            "source_id": source_id,
            "title": source["title"],
            "version_or_date": source["version_or_date"],
            "locator": source["locator"],
            "located_reference": reference,
            "url": source["url"],
            "relation": relation,
        })
    return records


def _applies_to(new_basis: dict[str, Any], case: CaseDefinition, stage: str) -> str | None:
    declared = new_basis.get("applies_to")
    if not isinstance(declared, dict):
        return "依据条目未声明适用病例、版本或环节"
    if case.case_id not in declared.get("cases", []):
        return "依据条目声明不适用于当前病例"
    versions = declared.get("versions", {}).get(case.case_id, [])
    if not isinstance(versions, list) or case.version not in versions:
        return "依据条目声明不适用于当前版本"
    stages = declared.get("stages", [])
    if not isinstance(stages, list) or stage not in stages:
        return "依据条目声明不适用于当前环节"
    return None


def _record_for_basis(
    basis_id: str,
    case: CaseDefinition,
    stage: str,
    item_id: str,
    knowledge: KnowledgeStore,
    manifest: dict[str, Any],
    sources: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any] | None, str | None]:
    new_basis = _basis_map(manifest).get(basis_id)
    if new_basis is not None:
        mismatch = _applies_to(new_basis, case, stage)
        if mismatch is not None:
            return None, mismatch
        quality = new_basis.get("source_quality", "candidate_literature")
        if not isinstance(quality, str) or quality not in VALID_SOURCE_QUALITIES:
            return None, f"来源质量未识别：{quality}"
        source_ids = new_basis.get("source_ids", [])
        source_records = _source_records(source_ids, sources, "original")
        if not source_records or len(source_records) != len(source_ids):
            return None, "来源ID无法解析或来源未登记"
        if quality == "located":
            references = new_basis.get("located_references", {})
            if (
                not isinstance(references, dict)
                or any(not isinstance(references.get(sid), str) or not references[sid].strip()
                       for sid in source_ids)
            ):
                return None, "来源声明已定位但缺少具体章节、表图或推荐条目"
            if new_basis["applies_to"].get("item_id") != item_id:
                return None, "已定位依据未明确适用于当前评分项"
            source_records = _source_records(
                source_ids, sources, "original", references
            )
        return {
            "basis_id": basis_id,
            "title": new_basis["title"],
            "kind": "clinical",
            "support": new_basis["support"],
            "conditions": new_basis["conditions"],
            "exceptions": new_basis["exceptions"],
            "sources": source_records,
            "source_quality": quality,
            "source_resolved": True,
            "review_status": new_basis.get("review_status", "draft_unreviewed"),
            "clinical_review_status": new_basis.get("clinical_review_status", "pending"),
            "pending_questions": list(new_basis.get("pending_questions", [])),
            "revision": new_basis.get("revision", 1),
            "file": "",
        }, None

    entry = knowledge.entries.get(basis_id)
    if entry is None:
        return None, "来源ID无法解析或依据不存在"
    if not entry.applies_to(case.case_id, case.version):
        return None, "依据条目声明不适用于当前病例或版本"
    if entry.kind == "clinical" and stage not in entry.stages:
        return None, "依据条目声明不适用于当前环节"
    original_ids = manifest.get("existing_basis_sources", {}).get(basis_id, [])
    candidate_ids = manifest.get("existing_basis_candidate_sources", {}).get(basis_id, [])
    source_records = _source_records(original_ids, sources, "original")
    if entry.kind == "clinical" and (not original_ids or len(source_records) != len(original_ids)):
        return None, "原始文献未登记完整"
    source_records.extend(_source_records(candidate_ids, sources, "candidate"))
    return {
        "basis_id": basis_id,
        "title": entry.title,
        "kind": entry.kind,
        "support": entry.text,
        "conditions": (
            f"适用于 {'、'.join(entry.applies_to_cases)}；"
            f"版本 {entry.applies_to_versions or '按病例'}；条款待临床审核。"
        ),
        "exceptions": "原文中的适用条件和例外待审核人补充；本项不自行增加阈值。",
        "sources": source_records,
        "source_quality": "existing_draft",
        "source_resolved": True,
        "review_status": knowledge.status,
        "clinical_review_status": "pending" if entry.kind == "clinical" else "not_applicable",
        "pending_questions": (
            ["本项依据为既有草稿，需临床审核适用条件与例外。"]
            if entry.kind == "clinical" else []
        ),
        "revision": entry.revision,
        "file": knowledge.files.get(basis_id, ""),
    }, None


def _item_status(records: list[dict[str, Any]], version_covered: bool) -> str:
    if not version_covered:
        return "version_not_covered"
    clinical = [record for record in records if record["kind"] == "clinical"]
    if not clinical:
        if records:
            return "generic_only"
        return "missing"
    qualities = {record["source_quality"] for record in clinical}
    if qualities == {"located"}:
        return "source_located"
    if qualities == {"candidate_literature"}:
        return "candidate_literature"
    if qualities == {"existing_draft"}:
        return "existing_draft"
    if qualities <= VALID_SOURCE_QUALITIES:
        return "partial"
    return "missing"


def _stage_status(item_statuses: list[str]) -> str:
    if not item_statuses:
        return "missing"
    statuses = set(item_statuses)
    if len(statuses) == 1:
        return next(iter(statuses))
    supported = {"source_located", "candidate_literature", "existing_draft", "partial"}
    # A mix of quality levels is "partially covered": locating one item must not
    # label its sibling items or the whole stage with the stronger status.
    if statuses & supported:
        return "partial"
    return "missing"


def _empty_summary(item_count: int) -> dict[str, Any]:
    return {
        "stage_count": 0,
        "item_count": item_count,
        "items_with_clinical_source": 0,
        "items_with_specific_location": 0,
        "items_with_candidate_literature": 0,
        "items_existing_draft": 0,
        "items_missing": item_count,
        "stages_with_specific_basis": 0,
        "stages_pending_clinical_review": 0,
    }


def build_score_basis(case: CaseDefinition, knowledge: KnowledgeStore) -> dict[str, Any]:
    manifest = _load_manifest(knowledge)
    if manifest is None:
        return {
            "status": "unavailable",
            "notice": "未找到评分依据清单。",
            "summary": _empty_summary(len(case.rubric)),
            "stages": [],
            "sources": [],
        }

    sources = _source_map(manifest)
    item_notes = manifest.get("item_notes", {})
    case_config = manifest.get("case_versions", {}).get(case.case_id)
    version_covered = bool(case_config and case.version in case_config.get("versions", []))
    stage_configs = case_config.get("stages", {}) if version_covered else {}
    stages: list[dict[str, Any]] = []
    item_count = 0
    items_with_clinical_source = 0
    items_with_specific_location = 0
    items_with_candidate_literature = 0
    items_existing_draft = 0
    items_missing = 0
    stages_with_specific_basis = 0

    for stage in STAGES:
        stage_config = stage_configs.get(stage, {})
        stage_items: list[dict[str, Any]] = []
        stage_pending: list[str] = []
        for rubric_item in [item for item in case.rubric if item.stage == stage]:
            item_count += 1
            item_map = stage_config.get("items", {})
            if rubric_item.item_id in item_map:
                basis_ids = item_map[rubric_item.item_id]
                missing_reason = None
            else:
                basis_ids = []
                missing_reason = "无显式评分项映射"
            records: list[dict[str, Any]] = []
            for basis_id in basis_ids:
                record, reason = _record_for_basis(
                    basis_id, case, stage, rubric_item.item_id, knowledge, manifest, sources
                )
                if record is None:
                    missing_reason = reason
                else:
                    records.append(record)
            note = item_notes.get(case.case_id, {}).get(str(case.version), {}).get(
                rubric_item.item_id, {}
            )
            if note:
                for record in records:
                    record["support"] = note.get("support", record["support"])
                    record["teaching_setting"] = note.get("teaching_setting", "")
            status = _item_status(records, version_covered)
            if status in {"source_located", "candidate_literature", "existing_draft", "partial"}:
                items_with_clinical_source += 1
                if status == "source_located":
                    items_with_specific_location += 1
                elif status == "candidate_literature":
                    items_with_candidate_literature += 1
                elif status == "existing_draft":
                    items_existing_draft += 1
            else:
                items_missing += 1
            pending = [
                question for record in records
                for question in record.get("pending_questions", [])
            ]
            stage_pending.extend(question for question in pending if question not in stage_pending)
            stage_items.append({
                "item_id": rubric_item.item_id,
                "description": rubric_item.description,
                "weight": rubric_item.weight,
                "status": status,
                "source_quality": sorted({
                    record.get("source_quality", "unknown") for record in records
                }),
                "missing_reason": missing_reason if status not in {
                    "source_located", "candidate_literature", "existing_draft", "partial",
                } else None,
                "basis": records,
                "pending_questions": pending,
            })
        stage_status = _stage_status([item["status"] for item in stage_items])
        # Partially covered stages still have case-specific evidence; the mix is
        # reported through the stage status itself, not by dropping the count.
        if stage_status in {"source_located", "candidate_literature", "existing_draft", "partial"}:
            stages_with_specific_basis += 1
        stages.append({
            "stage": stage,
            "status": stage_status,
            "items": stage_items,
            "pending_questions": stage_pending,
        })

    return {
        "status": manifest.get("status", "draft_unreviewed"),
        "version": manifest.get("version"),
        "notice": manifest.get("notice", ""),
        "summary": {
            "stage_count": len(STAGES),
            "item_count": item_count,
            "items_with_clinical_source": items_with_clinical_source,
            "items_with_specific_location": items_with_specific_location,
            "items_with_candidate_literature": items_with_candidate_literature,
            "items_existing_draft": items_existing_draft,
            "items_missing": items_missing,
            "stages_with_specific_basis": stages_with_specific_basis,
            "stages_pending_clinical_review": sum(
                1 for stage in stages
                if stage["status"] in {
                    "source_located", "candidate_literature", "existing_draft", "partial",
                }
            ),
        },
        "stages": stages,
        "sources": list(sources.values()),
    }
