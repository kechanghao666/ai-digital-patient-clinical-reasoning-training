import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Callable, Iterable

from .legacy import apply_legacy_profile
from .models import CaseDefinition, EvolutionRule, ReviewStatus, SessionState


def _legacy_classification(specialty: str) -> tuple[str | None, str | None]:
    from .department_catalog import map_legacy_specialty

    return map_legacy_specialty(specialty)


def _classification(case: CaseDefinition) -> tuple[str | None, str | None]:
    if case.department_code or case.subspecialty_code:
        return case.department_code, case.subspecialty_code
    return _legacy_classification(case.specialty)


CASE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,39}$")


class CaseStoreError(ValueError):
    """Rejected case operation; messages are safe to show to teachers."""


def load_case_file(path: Path) -> CaseDefinition:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return CaseDefinition.model_validate(apply_legacy_profile(raw))


def _check_identifiers(case: CaseDefinition, existing: Iterable[CaseDefinition]) -> None:
    identifiers = {case.case_id, case.public_id}
    for other in existing:
        if other.case_id != case.case_id and identifiers.intersection((other.case_id, other.public_id)):
            raise CaseStoreError("病例内部编号或公开编号与其他病例冲突，请使用不同编号")


def _exam_decisions(directory: Path, cases: dict) -> dict[tuple[str, int], list[EvolutionRule]]:
    """Versioned exercises for bundled cases only. Never modify authored case content."""
    path = directory / "decisions" / "default.json"
    if not path.is_file():
        return {}
    config = json.loads(path.read_text(encoding="utf-8"))
    result = {}
    for cid, version, anchor in config["cases"]:
        case = cases[cid, version]
        delay, = [r for r in case.rules if r.delay_anchor_exam == anchor]
        if not config["diversion"] or (cid, version) in result:
            raise CaseStoreError("检查决策配置缺少检查名或重复指定病例版本")
        rules = []
        for kind, exam in (("diversion", config["diversion"]), ("omission", None)):
            rules.append(EvolutionRule(
                rule_id=f"r_{cid}_{kind}", from_state="initial",
                anchor_event=f"missing_exam:{anchor}", diversion_exam=exam,
                delay_minutes=config["minutes"], exclusions=delay.delay_exclusion_treatments,
                effect=dict(to_state="deteriorating", message="患者情况加重，请重新评估。"),
            ))
        # Validate exclusions, catalogue mapping and ids together with the existing rules.
        CaseDefinition.model_validate({**case.model_dump(), "rules": case.rules + rules})
        result[cid, version] = rules
    return result


class CaseStore:
    """Read-mostly case library.

    Fixture cases live in ``cases_dir`` and are never written. Teacher cases live in ``teacher_dir``
    as one immutable-content file per version; only status, reviewer and review date change in place.
    """

    def __init__(self, cases_dir: str | Path, teacher_dir: str | Path | None = None, *, extended: bool = False):
        self.extended = extended
        self.cases_dir = Path(cases_dir)
        self.teacher_dir = Path(teacher_dir) if teacher_dir else None
        self._cases: dict[tuple[str, int], CaseDefinition] = {}
        self._teacher_keys: set[tuple[str, int]] = set()
        # Generated versions are immutable application data, like their Python
        # rules. Keep them local to this store, never cache teacher files.
        self._exercises: dict[tuple[str, int], CaseDefinition] | None = None
        self._lock = RLock()
        self.reload()

    def reload(self) -> None:
        with self._lock:
            cases: dict[tuple[str, int], CaseDefinition] = {}
            teacher_keys: set[tuple[str, int]] = set()
            for path in sorted(self.cases_dir.glob("*.json")):
                case = load_case_file(path)
                key = (case.case_id, case.version)
                if key in cases:
                    raise CaseStoreError(f"duplicate fixture case version: {key}")
                _check_identifiers(case, cases.values())
                cases[key] = case
            if self.extended:
                from .immersive import CORE, core_challenge
                for cid, (version, *_) in CORE.items():
                    if (cid, version) in cases and (cid, 6) not in cases:
                        cases[cid, 6] = core_challenge(cases[cid, version])
                if self._exercises is None:
                    from .specialty_cases import exercises
                    generated = {}
                    owners = {}
                    from .specialty_curriculum import revise
                    from .practice_profiles import profile, longitudinal_profile
                    self._original_exercises = {}
                    self._revision_one = {}
                    self._revision_two = {}
                    for case in exercises():
                        if case.version in {4, 5, 6}:
                            self._original_exercises[case.case_id, case.version] = case
                            case = revise(case)
                            self._revision_one[case.case_id, case.version] = case
                            case = profile(case)
                            self._revision_two[case.case_id, case.version] = case
                            case = longitudinal_profile(case)
                        key = (case.case_id, case.version)
                        if key in generated:
                            raise CaseStoreError(f"duplicate exercise: {key}")
                        for identifier in (case.case_id, case.public_id):
                            if owners.setdefault(identifier, case.case_id) != case.case_id:
                                raise CaseStoreError(f"duplicate exercise identifier: {identifier}")
                        generated[key] = case
                    self._exercises = generated
                for key, case in cases.items():
                    if key in self._exercises:
                        raise CaseStoreError(f"duplicate exercise: {key}")
                    _check_identifiers(case, self._exercises.values())
                cases.update(self._exercises)
            decisions = _exam_decisions(self.cases_dir, cases)
            if self.extended:
                for cid, (version, *_) in CORE.items():
                    if (cid, version) in decisions:
                        decisions[cid, 6] = decisions[cid, version]
            if self.teacher_dir and self.teacher_dir.exists():
                for path in sorted(self.teacher_dir.glob("*.json")):
                    case = load_case_file(path)
                    key = (case.case_id, case.version)
                    if key in cases:
                        raise CaseStoreError(f"duplicate teacher case version: {key}")
                    _check_identifiers(case, cases.values())
                    cases[key] = case
                    teacher_keys.add(key)
            self._cases = cases
            self._teacher_keys = teacher_keys
            self._decisions = decisions

    def for_session(self, state: SessionState) -> CaseDefinition:
        key = (state.case_id, state.case_version)
        if self.extended and not state.practice_revision and key in self._original_exercises:
            return self._original_exercises[key]
        if self.extended and state.practice_revision == 1 and key in self._revision_one:
            return self._revision_one[key]
        if self.extended and state.practice_revision == 2 and key in self._revision_two:
            return self._revision_two[key]
        return self.get(*key)

    def new_session(self, case: CaseDefinition, owner_id: str, **options) -> SessionState:
        key = (case.case_id, case.version)
        with self._lock:
            decisions = self._decisions.get(key, [])
            return SessionState(owner_id=owner_id, case_id=case.case_id, case_version=case.version,
                                timed_interview=self.extended,
                                practice_revision=3 if self.extended and key in self._original_exercises else 0,
                                exam_decisions=[r.model_copy(deep=True) for r in decisions], **options)

    # ------------------------------------------------------------------ lookup
    def get(self, case_id: str, version: int | None = None) -> CaseDefinition:
        candidates = [case for (cid, _), case in self._cases.items() if cid == case_id]
        if not candidates:
            raise KeyError(case_id)
        if version is None:
            version = max(case.version for case in candidates if not self.challenge_case(case))
        return self._cases[(case_id, version)]

    def versions(self, case_id: str) -> list[CaseDefinition]:
        return sorted((c for (cid, _), c in self._cases.items() if cid == case_id), key=lambda c: c.version)

    def is_teacher_case(self, case_id: str, version: int) -> bool:
        return (case_id, version) in self._teacher_keys

    def get_by_public_id(self, public_id: str) -> CaseDefinition:
        matches = [case for case in self._cases.values() if case.public_id == public_id and not self.challenge_case(case)]
        if not matches:
            raise KeyError(public_id)
        return max(matches, key=lambda case: case.version)

    def challenge_case(self, case):
        if case.version != 6 or not self.extended or case.source_case_id:
            return False
        from .immersive import CORE, PROFILES
        if case.case_id in CORE:
            return case.title.endswith(" · 深度情境") and not self.is_teacher_case(case.case_id, 6)
        return case.case_id in PROFILES and self.practice_case(case)

    def has_challenge(self, case):
        from .immersive import CORE
        original = CORE[case.case_id][0] if case.case_id in CORE else 5
        variant = self._cases.get((case.case_id, 6))
        return bool(variant and case.version == original and self.challenge_case(variant))

    def resolve_for_student(self, identifier: str, include_unpublished: bool, *, practice=False) -> CaseDefinition:
        """Pick the version a new student session should use: latest published, or latest draft in dev."""
        try:
            versions = self.versions(self.get(identifier).case_id)
        except KeyError:
            versions = self.versions(self.get_by_public_id(identifier).case_id)
        allowed = {ReviewStatus.PUBLISHED} | ({ReviewStatus.DRAFT} if include_unpublished else set())
        eligible = [c for c in versions if not self.challenge_case(c)
                    and (c.review_status in allowed or (practice and self.practice_case(c)))]
        if not eligible:
            raise KeyError(identifier)
        return eligible[-1]

    def practice_case(self, case):
        from .clinical_practice import current
        return (current(case) and case.review_status == ReviewStatus.DRAFT
                and not self.is_teacher_case(case.case_id, case.version))

    def list_public(self, include_unpublished: bool = True,
                    available: Callable[[CaseDefinition], bool] | None = None, *, practice=False) -> list[dict]:
        allowed = {ReviewStatus.PUBLISHED} | ({ReviewStatus.DRAFT} if include_unpublished else set())
        latest: dict[str, CaseDefinition] = {}
        for case in self._cases.values():
            if self.challenge_case(case):
                continue
            if (case.review_status in allowed or (practice and self.practice_case(case))) and (
                case.case_id not in latest or case.version > latest[case.case_id].version
            ):
                latest[case.case_id] = case
        # Availability is checked after picking the newest allowed version. Filtering earlier
        # would silently fall back to an older published version when the newest one is stopped.
        return [
            {
                "public_id": case.public_id,
                "version": case.version,
                "title": case.title,
                "specialty": case.specialty,
                "department_code": _classification(case)[0],
                "subspecialty_code": _classification(case)[1],
                "chief_complaint": case.chief_complaint,
                "review_status": case.review_status.value,
            }
            for case in latest.values()
            if available is None or available(case)
        ]

    def list_all(self) -> list[dict]:
        return [
            {
                "case_id": case.case_id,
                "public_id": case.public_id,
                "version": case.version,
                "title": case.title,
                "specialty": case.specialty,
                "department_code": _classification(case)[0],
                "subspecialty_code": _classification(case)[1],
                "review_status": case.review_status.value,
                "source": "teacher" if (case.case_id, case.version) in self._teacher_keys else "fixture",
                "authored_by": case.authored_by,
                "reviewer": case.reviewer,
                "review_date": case.review_date,
                "reviewer_account_id": case.reviewer_account_id,
                "reviewer_qualification_id": case.reviewer_qualification_id,
                "source_case_id": case.source_case_id,
                "source_version": case.source_version,
            }
            for case in sorted(self._cases.values(), key=lambda c: (c.case_id, c.version))
        ]

    def check_source(self, case: CaseDefinition) -> None:
        """Validate a declared source and prevent lineage from changing across revisions."""
        with self._lock:
            existing = self.versions(case.case_id)
            requested = (case.source_case_id, case.source_version)
            if existing:
                recorded = (existing[-1].source_case_id, existing[-1].source_version)
                if requested != (None, None) and requested != recorded:
                    raise CaseStoreError("病例来源在创建后不可更改")
                return
            if requested == (None, None):
                return
            if requested[0] == case.case_id or (requested[0], requested[1]) not in self._cases:
                raise CaseStoreError("来源病例版本不存在或不能引用自身")

    def _case_audit_events(self, case_id: str) -> list[dict]:
        if self.teacher_dir is None:
            return []
        path = self.teacher_dir / "case-audit.jsonl"
        with self._lock:
            if not path.exists():
                return []
            events = []
            try:
                with path.open("r", encoding="utf-8") as stream:
                    for line in stream:
                        if not line.strip():
                            continue
                        event = json.loads(line)
                        if not isinstance(event, dict):
                            raise CaseStoreError("病例审计记录格式无效")
                        if event.get("case_id") == case_id:
                            events.append(event)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise CaseStoreError("病例审计记录不可读取") from exc
            return events

    def audit_events(self, case_id: str, version: int) -> list[dict]:
        return [
            event for event in self._case_audit_events(case_id)
            if event.get("case_version") == version
        ]

    # --------------------------------------------------------------- teacher writes
    def check_identifiers(self, case: CaseDefinition) -> None:
        with self._lock:
            _check_identifiers(case, self._cases.values())

    def _teacher_path(self, case_id: str, version: int) -> Path:
        if self.teacher_dir is None:
            raise CaseStoreError("teacher case storage is not configured")
        return self.teacher_dir / f"{case_id}__v{version}.json"

    def _write(self, case: CaseDefinition) -> None:
        path = self._teacher_path(case.case_id, case.version)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = case.model_dump_json(indent=2, exclude_none=False)
        handle, temp_name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, path)
        except BaseException:
            Path(temp_name).unlink(missing_ok=True)
            raise
        self._cases[(case.case_id, case.version)] = case
        self._teacher_keys.add((case.case_id, case.version))

    def _append_audit(
        self,
        case: CaseDefinition,
        action: str,
        actor_id: str,
        status_from: ReviewStatus | None = None,
        reviewer: str | None = None,
        review_date: str | None = None,
        reviewer_account_id: str | None = None,
        reviewer_qualification_id: str | None = None,
        reason: str | None = None,
        rollback_from_version: int | None = None,
        request_id: str | None = None,
        request_hash: str | None = None,
    ) -> None:
        if self.teacher_dir is None:
            raise CaseStoreError("teacher case storage is not configured")
        event = {
            "case_id": case.case_id,
            "case_version": case.version,
            "public_id": case.public_id,
            "action": action,
            "actor_id": actor_id,
            "occurred_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "status_from": status_from.value if status_from else None,
            "status_to": case.review_status.value,
            "department_code": case.department_code,
            "subspecialty_code": case.subspecialty_code,
            "source_case_id": case.source_case_id,
            "source_version": case.source_version,
        }
        if reviewer is not None:
            event["reviewer_label"] = reviewer
        if review_date is not None:
            event["review_date"] = review_date
        if reviewer_account_id is not None:
            event["reviewer_account_id"] = reviewer_account_id
        if reviewer_qualification_id is not None:
            event["reviewer_qualification_id"] = reviewer_qualification_id
        if reason is not None:
            event["reason"] = reason
        if rollback_from_version is not None:
            event["rollback_from_version"] = rollback_from_version
        if request_id is not None:
            event["request_id"] = request_id
        if request_hash is not None:
            event["request_hash"] = request_hash
        path = self.teacher_dir / "case-audit.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    def _write_with_audit(
        self,
        case: CaseDefinition,
        action: str,
        actor_id: str,
        status_from: ReviewStatus | None = None,
        reviewer: str | None = None,
        review_date: str | None = None,
        reviewer_account_id: str | None = None,
        reviewer_qualification_id: str | None = None,
        reason: str | None = None,
        rollback_from_version: int | None = None,
        request_id: str | None = None,
        request_hash: str | None = None,
    ) -> None:
        key = (case.case_id, case.version)
        previous = self._cases.get(key)
        if self.teacher_dir is None:
            raise CaseStoreError("teacher case storage is not configured")
        audit_path = self.teacher_dir / "case-audit.jsonl"
        try:
            audit_existed = audit_path.exists()
            audit_size = audit_path.stat().st_size if audit_existed else 0
        except OSError as exc:
            raise CaseStoreError("无法读取病例审计记录状态，未保存病例变更") from exc
        self._write(case)
        try:
            self._append_audit(case, action, actor_id, status_from, reviewer, review_date,
                               reviewer_account_id, reviewer_qualification_id, reason,
                               rollback_from_version, request_id, request_hash)
        except (OSError, UnicodeError) as exc:
            rollback_errors = []
            try:
                if audit_existed:
                    with audit_path.open("r+b") as stream:
                        stream.truncate(audit_size)
                        stream.flush()
                        os.fsync(stream.fileno())
                else:
                    audit_path.unlink(missing_ok=True)
            except OSError as rollback_error:
                rollback_errors.append(rollback_error)
            try:
                if previous is None:
                    self._teacher_path(*key).unlink(missing_ok=True)
                    self._cases.pop(key, None)
                    self._teacher_keys.discard(key)
                else:
                    self._write(previous)
            except (OSError, UnicodeError) as rollback_error:
                rollback_errors.append(rollback_error)
            if rollback_errors:
                raise CaseStoreError("病例审计写入失败，且病例或审计记录回滚失败；请停止操作并恢复备份") from rollback_errors[0]
            raise CaseStoreError("病例审计写入失败，病例变更已回滚") from exc

    def next_public_id(self) -> str:
        used = {identifier for c in self._cases.values() for identifier in (c.case_id, c.public_id)}
        number = 100
        while f"CASE-T{number}" in used:
            number += 1
        return f"CASE-T{number}"

    def save_draft(self, case: CaseDefinition, teacher_id: str) -> CaseDefinition:
        """Store a teacher-authored case as a draft; never touches fixtures or non-draft versions."""
        if not CASE_ID_PATTERN.match(case.case_id):
            raise CaseStoreError("case_id must be 3-40 characters of letters, digits, '-' or '_'")
        with self._lock:
            existing = self.versions(case.case_id)
            if existing and not any((case.case_id, c.version) in self._teacher_keys for c in existing):
                raise CaseStoreError("this case_id belongs to a built-in fixture case; use a new case_id")
            self.check_identifiers(case)
            self.check_source(case)
            latest = existing[-1] if existing else None
            version = (latest.version + 1) if latest else 1
            source_case_id = latest.source_case_id if latest else case.source_case_id
            source_version = latest.source_version if latest else case.source_version
            stored = case.model_copy(
                update={
                    "version": version,
                    "review_status": ReviewStatus.DRAFT,
                    "reviewer": None,
                    "review_date": None,
                    "reviewer_account_id": None,
                    "reviewer_qualification_id": None,
                    "authored_by": teacher_id,
                    "source_case_id": source_case_id,
                    "source_version": source_version,
                }
            )
            CaseDefinition.model_validate(stored.model_dump())
            self._write_with_audit(stored, "draft_saved", teacher_id)
            return stored

    def diff_versions(self, case_id: str, from_version: int, to_version: int) -> list[dict]:
        """Return content differences while excluding version and review-workflow metadata."""
        with self._lock:
            before = self.get(case_id, from_version).model_dump(mode="json")
            after = self.get(case_id, to_version).model_dump(mode="json")
        workflow_fields = {
            "version", "review_status", "reviewer", "review_date",
            "reviewer_account_id", "reviewer_qualification_id", "authored_by",
        }
        return [
            {"field": field, "before": before.get(field), "after": after.get(field)}
            for field in sorted((before.keys() | after.keys()) - workflow_fields)
            if before.get(field) != after.get(field)
        ]

    def rollback_to_version(
        self,
        case_id: str,
        source_version: int,
        teacher_id: str,
        reason: str,
        request_id: str,
    ) -> tuple[CaseDefinition, bool]:
        """Create a new draft from an older teacher version without changing history."""
        request_hash = hashlib.sha256(
            json.dumps(
                [case_id, source_version, teacher_id, reason],
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        with self._lock:
            for event in self._case_audit_events(case_id):
                if (
                    event.get("action") == "case_rollback_draft_created"
                    and event.get("actor_id") == teacher_id
                    and event.get("request_id") == request_id
                ):
                    if event.get("request_hash") != request_hash:
                        raise CaseStoreError("请求编号已用于不同的病例回退内容，请刷新后重试")
                    return self.get(case_id, int(event["case_version"])), True

            existing = self.versions(case_id)
            if not existing:
                raise KeyError(case_id)
            if not self.is_teacher_case(case_id, source_version):
                raise CaseStoreError("只能从教师病例版本创建回退草稿")
            source = self.get(case_id, source_version)
            latest = existing[-1]
            if source_version >= latest.version:
                raise CaseStoreError("只能从较早版本创建回退草稿")

            stored = source.model_copy(
                update={
                    "version": latest.version + 1,
                    "public_id": latest.public_id,
                    "review_status": ReviewStatus.DRAFT,
                    "reviewer": None,
                    "review_date": None,
                    "reviewer_account_id": None,
                    "reviewer_qualification_id": None,
                    "authored_by": teacher_id,
                    "source_case_id": latest.source_case_id,
                    "source_version": latest.source_version,
                }
            )
            CaseDefinition.model_validate(stored.model_dump())
            self._write_with_audit(
                stored,
                "case_rollback_draft_created",
                teacher_id,
                reason=reason,
                rollback_from_version=source_version,
                request_id=request_id,
                request_hash=request_hash,
            )
            return stored, False

    def transition(
        self,
        case_id: str,
        version: int,
        to_status: ReviewStatus,
        actor_id: str,
        reviewer: str | None = None,
        review_date: str | None = None,
        reviewer_account_id: str | None = None,
        reviewer_qualification_id: str | None = None,
    ) -> CaseDefinition:
        with self._lock:
            if not self.is_teacher_case(case_id, version):
                raise CaseStoreError("only teacher cases can change status")
            case = self.get(case_id, version)
            allowed = {
                ReviewStatus.DRAFT: {ReviewStatus.VALIDATED},
                ReviewStatus.VALIDATED: {ReviewStatus.UNDER_REVIEW, ReviewStatus.DRAFT},
                ReviewStatus.UNDER_REVIEW: {ReviewStatus.PUBLISHED, ReviewStatus.DRAFT},
                ReviewStatus.PUBLISHED: set(),
            }
            if to_status not in allowed[case.review_status]:
                raise CaseStoreError(f"cannot change status from {case.review_status.value} to {to_status.value}")
            update: dict = {"review_status": to_status}
            if to_status == ReviewStatus.PUBLISHED:
                if (not reviewer or not reviewer.strip() or not review_date or not review_date.strip()
                        or not reviewer_account_id or not reviewer_qualification_id):
                    raise CaseStoreError("publishing requires a bound reviewer account and qualification")
                update.update(
                    reviewer=reviewer.strip(),
                    review_date=review_date.strip(),
                    reviewer_account_id=reviewer_account_id,
                    reviewer_qualification_id=reviewer_qualification_id,
                )
            if to_status == ReviewStatus.DRAFT:
                update.update(
                    reviewer=None, review_date=None,
                    reviewer_account_id=None, reviewer_qualification_id=None,
                )
            updated = CaseDefinition.model_validate(case.model_copy(update=update).model_dump())
            action = {
                ReviewStatus.VALIDATED: "case_validated",
                ReviewStatus.UNDER_REVIEW: "case_submitted_for_review",
                ReviewStatus.PUBLISHED: "case_published",
                ReviewStatus.DRAFT: "case_withdrawn",
            }[to_status]
            self._write_with_audit(
                updated, action, actor_id, case.review_status,
                reviewer if to_status == ReviewStatus.PUBLISHED else None,
                review_date if to_status == ReviewStatus.PUBLISHED else None,
                reviewer_account_id if to_status == ReviewStatus.PUBLISHED else None,
                reviewer_qualification_id if to_status == ReviewStatus.PUBLISHED else None,
            )
            return updated
