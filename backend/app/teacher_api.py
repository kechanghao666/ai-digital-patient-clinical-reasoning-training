from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
import sqlite3
from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .accounts import AccountStore, ReviewerQualificationError
from .case_authoring import Issue, check_case, has_errors, schema_errors
from .case_store import CaseStore, CaseStoreError
from .department_catalog import catalog_for_teacher, get_parent_department, map_legacy_specialty
from .department_config import (
    DepartmentConfigError,
    config_path_for_case_store,
    load_department_config,
)
from .department_coverage import build_department_coverage
from .integration.case_training import CaseTrainingStore, TrainingNotStoppedError
from .integration.knowledge import KnowledgeStore
from .integration.scoring_basis import build_score_basis
from .models import CaseDefinition, ReviewStatus
from .storage import ConcurrentUpdateError


class PublishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    review_date: str
    confirm_medical_review: bool = Field(strict=True)


class StopTrainingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=1, max_length=500)
    request_id: str = Field(min_length=1, max_length=100)


class RollbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=1, max_length=500)
    request_id: str = Field(min_length=1, max_length=100)


def _parse_case(raw: Any) -> CaseDefinition:
    if not isinstance(raw, dict):
        raise HTTPException(status_code=422, detail={"issues": [{"level": "error", "code": "schema", "message": "病例必须是JSON对象"}]})
    try:
        from .legacy import apply_legacy_profile

        return CaseDefinition.model_validate(apply_legacy_profile(raw))
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail={"issues": schema_errors(exc)}) from exc


def _issues(issues: list[Issue]) -> list[dict[str, str]]:
    return [issue.as_dict() for issue in issues]


def _summary(case: CaseDefinition) -> dict[str, Any]:
    return {
        "case_id": case.case_id,
        "version": case.version,
        "public_id": case.public_id,
        "review_status": case.review_status.value,
        "authored_by": case.authored_by,
        "source_case_id": case.source_case_id,
        "source_version": case.source_version,
    }


SOURCE_BASIS_NOTICE = (
    "副本不会自动继承来源病例的教学依据。来源依据仅供核对；须经教学/医学审核确认后，"
    "在知识库条目的 applies_to 中显式登记副本病例编号与版本，才会用于反馈和评分依据。"
)


def _source_basis_mapping(case: CaseDefinition, knowledge: KnowledgeStore) -> dict[str, Any] | None:
    """Read-only comparison of a copy's teaching basis against its source version.

    Nothing is inherited or written: each source entry reports whether it is explicitly
    registered for the copy, so a teacher can see which basis still needs a reviewed mapping.
    """
    if not case.source_case_id or case.source_version is None:
        return None
    source_entries = knowledge.for_case(case.source_case_id, case.source_version)
    own = {entry.basis_id for entry in knowledge.for_case(case.case_id, case.version)}
    entries = [
        {"basis_id": entry.basis_id, "title": entry.title, "kind": entry.kind,
         "stages": list(entry.stages), "content_hash": entry.content_hash,
         "registered_for_copy": entry.basis_id in own}
        for entry in source_entries
    ]
    return {
        "source_case_id": case.source_case_id,
        "source_version": case.source_version,
        "entries": entries,
        "unmapped_basis_ids": [item["basis_id"] for item in entries if not item["registered_for_copy"]],
        "auto_inherited": False,
        "notice": SOURCE_BASIS_NOTICE,
    }


def build_router(get_store: Callable[[], CaseStore], current_teacher: Callable[..., str],
                 get_knowledge: Callable[[], KnowledgeStore],
                 get_training: Callable[[], CaseTrainingStore],
                 get_accounts: Callable[[], AccountStore]) -> APIRouter:
    router = APIRouter(prefix="/api/teacher", tags=["teacher"])

    def checked_issues(
        case: CaseDefinition,
        for_publish: bool = False,
        require_classification: bool = False,
        require_enabled: bool = False,
    ) -> list[Issue]:
        config = None
        department_code = case.department_code
        subspecialty_code = case.subspecialty_code
        if (require_classification or require_enabled) and not department_code and not subspecialty_code:
            department_code, subspecialty_code = map_legacy_specialty(case.specialty)
        if require_classification or require_enabled:
            try:
                config = load_department_config(config_path_for_case_store(get_store()))
            except DepartmentConfigError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
        require_subspecialty = None
        if require_classification and config is not None:
            require_subspecialty = bool(
                department_code
                and any(get_parent_department(code) == department_code for code in config.enabled_subspecialties)
            )
        issues = check_case(
            case,
            for_publish=for_publish,
            require_classification=require_classification,
            require_subspecialty=require_subspecialty,
        )
        if require_enabled and config is not None:
            if not department_code or department_code not in config.enabled_departments:
                issues.append(Issue("error", "department_not_enabled", "所选科室未由部署管理员启用"))
            if subspecialty_code and subspecialty_code not in config.enabled_subspecialties:
                issues.append(Issue("error", "subspecialty_not_enabled", "所选亚专科未由部署管理员启用"))
        missing = get_knowledge().coverage(case.case_id, case.version)["missing_clinical_stages"]
        if missing:
            issues.append(Issue("warning", "missing_clinical_basis",
                                "缺少适用于当前病例的专科临床依据：" + "、".join(missing) + "；通用反馈规范不能替代。"))
        return issues

    @router.get("/reviewer-qualifications")
    def reviewer_qualifications(teacher_id: str = Depends(current_teacher)) -> dict[str, Any]:
        try:
            account = get_accounts().get(teacher_id)
        except KeyError:
            return {"account_linked": False, "records": [], "server_today": date.today().isoformat()}
        except sqlite3.Error as exc:
            raise HTTPException(status_code=503, detail="审核资质暂不可读取") from exc
        try:
            records = get_accounts().reviewer_qualifications_for_account(teacher_id)
        except sqlite3.Error as exc:
            raise HTTPException(status_code=503, detail="审核资质暂不可读取") from exc
        return {
            "server_today": date.today().isoformat(),
            "account_linked": account["role"] == "teacher" and not account["disabled"],
            "account_id": teacher_id,
            "display_name": account["display_name"],
            "records": records,
        }

    @router.get("/department-catalog")
    def department_catalog(_: str = Depends(current_teacher)) -> dict[str, Any]:
        """返回部署管理员已启用的参考目录项；教师账号只能读取。

        Each enabled item carries the current case counts so an enabled but empty
        department is visibly empty rather than looking like teaching content.
        """
        try:
            config = load_department_config(config_path_for_case_store(get_store()))
        except DepartmentConfigError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        catalog = catalog_for_teacher(
            enabled_departments=set(config.enabled_departments),
            enabled_subspecialties=set(config.enabled_subspecialties),
        )
        department_cases: dict[str, set[str]] = defaultdict(set)
        department_versions: dict[str, int] = defaultdict(int)
        subspecialty_cases: dict[str, set[str]] = defaultdict(set)
        subspecialty_versions: dict[str, int] = defaultdict(int)
        for item in get_store().list_all():
            department_code = item.get("department_code")
            subspecialty_code = item.get("subspecialty_code")
            if department_code:
                department_cases[department_code].add(item["case_id"])
                department_versions[department_code] += 1
            if subspecialty_code:
                subspecialty_cases[subspecialty_code].add(item["case_id"])
                subspecialty_versions[subspecialty_code] += 1
        for department in catalog["departments"]:
            code = department["code"]
            department["case_count"] = len(department_cases[code])
            department["version_count"] = department_versions[code]
            department["has_cases"] = department["case_count"] > 0
            for child in department["subspecialties"]:
                child_code = child["code"]
                child["case_count"] = len(subspecialty_cases[child_code])
                child["version_count"] = subspecialty_versions[child_code]
                child["has_cases"] = child["case_count"] > 0
        return {**catalog, "configured": config.configured}

    @router.get("/department-coverage")
    def department_coverage(_: str = Depends(current_teacher)) -> dict[str, Any]:
        """返回只读的科室—病例覆盖清单，逐项区分目录、启用、病例、训练和审核。"""
        try:
            config = load_department_config(config_path_for_case_store(get_store()))
        except DepartmentConfigError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return build_department_coverage(
            get_store(), config, get_knowledge(), get_training().all()
        )

    @router.get("/cases/{case_id}/versions/{version}/teaching-basis")
    def basis_coverage(case_id: str, version: int, _: str = Depends(current_teacher)) -> dict[str, Any]:
        try:
            case = get_store().get(case_id, version)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="病例版本不存在") from exc
        knowledge = get_knowledge()
        return {**knowledge.coverage(case.case_id, case.version),
                "entries": knowledge.coverage_details(case.case_id, case.version),
                "score_basis": build_score_basis(case, knowledge),
                "source_basis": _source_basis_mapping(case, knowledge)}

    @router.get("/cases")
    def list_cases(_: str = Depends(current_teacher)) -> list[dict[str, Any]]:
        stops = get_training().all()
        result = []
        for item in get_store().list_all():
            stop = stops.get((item["case_id"], item["version"]))
            result.append({**item,
                           "training_stopped": stop is not None,
                           "stopped_at": stop["created_at"] if stop else None,
                           "stopped_by": stop["teacher_id"] if stop else None,
                           "stop_reason": stop["reason"] if stop else None})
        return result

    @router.get("/cases/{case_id}/versions/{version}")
    def read_case(case_id: str, version: int, _: str = Depends(current_teacher)) -> dict[str, Any]:
        try:
            case = get_store().get(case_id, version)
            result = case.model_dump(mode="json")
            if not result["department_code"] and not result["subspecialty_code"]:
                from .department_catalog import map_legacy_specialty
                department, subspecialty = map_legacy_specialty(case.specialty)
                result["department_code"] = result["department_code"] or department
                result["subspecialty_code"] = result["subspecialty_code"] or subspecialty
            return result
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="病例版本不存在") from exc

    @router.get("/cases/{case_id}/versions/{version}/diff")
    def diff_case_versions(
        case_id: str,
        version: int,
        compare_version: int,
        _: str = Depends(current_teacher),
    ) -> dict[str, Any]:
        if compare_version == version:
            raise HTTPException(status_code=422, detail="请选择不同的病例版本进行比较")
        try:
            changes = get_store().diff_versions(case_id, compare_version, version)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="病例版本不存在") from exc
        return {
            "case_id": case_id,
            "from_version": compare_version,
            "to_version": version,
            "changes": changes,
        }

    @router.post("/cases/{case_id}/versions/{version}/rollback")
    def rollback_case_version(
        case_id: str,
        version: int,
        request: RollbackRequest,
        teacher_id: str = Depends(current_teacher),
    ) -> dict[str, Any]:
        try:
            rolled_back, replayed = get_store().rollback_to_version(
                case_id, version, teacher_id, request.reason, request.request_id
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="病例版本不存在") from exc
        except CaseStoreError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {
            **_summary(rolled_back),
            "rollback_from_version": version,
            "replayed": replayed,
        }

    @router.post("/cases/validate")
    def validate(raw: dict[str, Any], _: str = Depends(current_teacher)) -> dict[str, Any]:
        case = _parse_case(raw)
        store = get_store()
        is_new_case = not store.versions(case.case_id)
        issues = checked_issues(
            case,
            for_publish=True,
            require_classification=is_new_case,
            require_enabled=is_new_case,
        )
        try:
            store.check_identifiers(case)
        except CaseStoreError as exc:
            issues.append(Issue("error", "identifier_conflict", str(exc)))
        try:
            store.check_source(case)
        except CaseStoreError as exc:
            issues.append(Issue("error", "source_reference", str(exc)))
        return {"valid": not has_errors(issues), "issues": _issues(issues)}

    @router.put("/cases/{case_id}")
    def save(case_id: str, raw: dict[str, Any], teacher_id: str = Depends(current_teacher)) -> dict[str, Any]:
        store = get_store()
        if raw.get("case_id") != case_id:
            raise HTTPException(status_code=422, detail={"issues": [{"level": "error", "code": "case_id", "message": "路径与病例中的 case_id 不一致"}]})
        raw = dict(raw)
        raw.setdefault("public_id", store.next_public_id())
        raw.setdefault("version", 1)
        raw.update(review_status="draft", reviewer=None, review_date=None,
                   reviewer_account_id=None, reviewer_qualification_id=None)
        case = _parse_case(raw)
        versions = store.versions(case.case_id)
        is_new_case = not versions
        same_classification = bool(versions) and (
            (case.department_code, case.subspecialty_code)
            == (versions[-1].department_code, versions[-1].subspecialty_code)
        )
        issues = checked_issues(
            case,
            require_classification=is_new_case,
            require_enabled=is_new_case or not same_classification,
        )
        if has_errors(issues):
            raise HTTPException(status_code=422, detail={"issues": _issues(issues)})
        try:
            stored = store.save_draft(case, teacher_id)
        except CaseStoreError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {**_summary(stored), "issues": _issues(checked_issues(stored))}

    def _transition(
        case_id: str, version: int, target: ReviewStatus, actor_id: str, **extra: Any
    ) -> dict[str, Any]:
        store = get_store()
        try:
            current = store.get(case_id, version)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="病例版本不存在") from exc
        issues: list[Issue] = []
        if target in {ReviewStatus.VALIDATED, ReviewStatus.UNDER_REVIEW, ReviewStatus.PUBLISHED}:
            issues = checked_issues(
                current,
                for_publish=True,
                require_classification=current.authored_by is not None,
                require_enabled=current.authored_by is not None,
            )
            if has_errors(issues):
                raise HTTPException(status_code=422, detail={"issues": _issues(issues)})
        try:
            updated = store.transition(case_id, version, target, actor_id=actor_id, **extra)
        except CaseStoreError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {**_summary(updated), "issues": _issues(issues)}

    @router.post("/cases/{case_id}/versions/{version}/validate")
    def mark_validated(case_id: str, version: int, actor_id: str = Depends(current_teacher)) -> dict[str, Any]:
        return _transition(case_id, version, ReviewStatus.VALIDATED, actor_id)

    @router.post("/cases/{case_id}/versions/{version}/submit-review")
    def submit_review(case_id: str, version: int, actor_id: str = Depends(current_teacher)) -> dict[str, Any]:
        return _transition(case_id, version, ReviewStatus.UNDER_REVIEW, actor_id)

    @router.post("/cases/{case_id}/versions/{version}/withdraw")
    def withdraw(case_id: str, version: int, actor_id: str = Depends(current_teacher)) -> dict[str, Any]:
        return _transition(case_id, version, ReviewStatus.DRAFT, actor_id)

    @router.post("/cases/{case_id}/versions/{version}/publish")
    def publish(case_id: str, version: int, request: PublishRequest,
                actor_id: str = Depends(current_teacher)) -> dict[str, Any]:
        if not request.confirm_medical_review:
            raise HTTPException(status_code=422, detail="发布须确认已完成真实的医学审核")
        try:
            reviewed_on = date.fromisoformat(request.review_date)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="review_date 须为 YYYY-MM-DD") from exc
        if reviewed_on.isoformat() != request.review_date:
            raise HTTPException(status_code=422, detail="review_date 须为 YYYY-MM-DD")
        if reviewed_on > date.today():
            raise HTTPException(status_code=422, detail="审核日期不能晚于今天")
        store = get_store()
        try:
            case = store.get(case_id, version)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="病例版本不存在") from exc
        if not store.is_teacher_case(case_id, version):
            raise HTTPException(status_code=409, detail="只有教师病例副本可以发布")
        department_code, subspecialty_code = case.department_code, case.subspecialty_code
        if not department_code and not subspecialty_code:
            department_code, subspecialty_code = map_legacy_specialty(case.specialty)
        try:
            with get_accounts().verified_reviewer_for_publication(
                actor_id, department_code, subspecialty_code, request.review_date
            ) as reviewer:
                return _transition(
                    case_id, version, ReviewStatus.PUBLISHED, actor_id,
                    reviewer=reviewer["display_name"],
                    review_date=request.review_date,
                    reviewer_account_id=reviewer["account_id"],
                    reviewer_qualification_id=reviewer["qualification_id"],
                )
        except ReviewerQualificationError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except sqlite3.Error as exc:
            raise HTTPException(status_code=503, detail="审核资质暂不可校验，未执行发布") from exc

    @router.get("/cases/{case_id}/versions/{version}/audit")
    def case_audit(case_id: str, version: int, _: str = Depends(current_teacher)) -> list[dict[str, Any]]:
        store = get_store()
        try:
            case = store.get(case_id, version)
            events = store.audit_events(case_id, version)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="病例版本不存在") from exc
        except CaseStoreError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        stop = get_training().all().get((case_id, version))
        for past in get_training().history(case_id, version):
            events.append({
                "case_id": case_id,
                "case_version": version,
                "public_id": case.public_id,
                "action": "training_stopped" if past["action"] == "stopped" else "training_resumed",
                "actor_id": past["teacher_id"],
                "occurred_at": datetime.fromtimestamp(past["created_at"], timezone.utc)
                    .isoformat(timespec="seconds").replace("+00:00", "Z"),
                "department_code": case.department_code,
                "subspecialty_code": case.subspecialty_code,
                "reason": past["reason"],
            })
        if stop is not None:
            events.append({
                "case_id": case_id,
                "case_version": version,
                "public_id": case.public_id,
                "action": "training_stopped",
                "actor_id": stop["teacher_id"],
                "occurred_at": datetime.fromtimestamp(stop["created_at"], timezone.utc)
                    .isoformat(timespec="seconds").replace("+00:00", "Z"),
                "department_code": case.department_code,
                "subspecialty_code": case.subspecialty_code,
                "reason": stop["reason"],
            })
        public_events = (
            {key: value for key, value in event.items() if key not in {"request_id", "request_hash"}}
            for event in events
        )
        return sorted(public_events, key=lambda event: event["occurred_at"])

    @router.post("/cases/{case_id}/versions/{version}/stop")
    def stop_training(case_id: str, version: int, request: StopTrainingRequest,
                      teacher_id: str = Depends(current_teacher)) -> dict[str, Any]:
        # Stop new trainings for one published version. Does not delete the case, rewrite the
        # medical review fields, unseal scores, or change existing trainings.
        store = get_store()
        try:
            case = store.get(case_id, version)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="病例版本不存在") from exc
        if case.review_status != ReviewStatus.PUBLISHED:
            raise HTTPException(status_code=409, detail="只有已发布版本可以停止新训练")
        try:
            record = get_training().stop(case_id, version, teacher_id, request.reason, request.request_id)
        except ConcurrentUpdateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"case_id": case_id, "case_version": version, "public_id": case.public_id,
                "stopped_at": record["created_at"], "stopped_by": record["teacher_id"],
                "reason": record["reason"], "already_stopped": record["already_stopped"]}

    @router.post("/cases/{case_id}/versions/{version}/resume")
    def resume_training(case_id: str, version: int, request: StopTrainingRequest,
                        teacher_id: str = Depends(current_teacher)) -> dict[str, Any]:
        # Re-open new trainings for one stopped published version. The stop and the resume both
        # stay in the audit trail; the case file, medical review fields and scores are untouched.
        # Department enablement is still enforced separately when a training starts.
        store = get_store()
        try:
            case = store.get(case_id, version)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="病例版本不存在") from exc
        if case.review_status != ReviewStatus.PUBLISHED:
            raise HTTPException(status_code=409, detail="只有已发布版本可以恢复新训练")
        try:
            record = get_training().resume(case_id, version, teacher_id, request.reason, request.request_id)
        except ConcurrentUpdateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except TrainingNotStoppedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"case_id": case_id, "case_version": version, "public_id": case.public_id,
                "resumed_at": record["created_at"], "resumed_by": record["teacher_id"],
                "reason": record["reason"], "already_resumed": record["already_resumed"]}

    return router
