import re

from .adapters import diagnosis_leak_terms
from .models import ActionKind, DiagnosisSpec, Fact, ScoreItem, ScoreSnapshot, SessionState

_PUNCTUATION = str.maketrans({",": "，", ":": "：", ";": "；", "?": "？", "(": "（", ")": "）"})


# Only use authored labels for known versioned items. A missing answer is never a hint.
_HISTORY_DIMENSIONS = {
    **{("APPY-001", v, "f_gi"): {"f_gi#a1": "恶心", "f_gi#a2": "呕吐", "f_gi#a3": "食欲"} for v in (1, 2)},
    **{("STROKE-001", v, "f_anticoag"): {"f_anticoag#a1": "抗凝药", "f_anticoag#a2": "近期手术",
                                      "f_anticoag#a3": "近期外伤", "f_anticoag#a4": "出血病史"} for v in (1, 2)},
    **{("DKA-001", v, "f_hx"): {"f_hx#a1": "糖尿病史", "f_hx#a2": "平时用药方案"} for v in (1, 2)},
    ("CAP-001", 1, "f_dyspnea"): {"f_dyspnea#a1": "活动时是否气短", "f_dyspnea#a2": "休息时气短是否缓解"},
    ("CAP-001", 1, "f_cough"): {"f_cough#a1": "咳嗽咳痰情况", "f_cough#a2": "是否伴有胸痛"},
    ("CAP-001", 2, "f_cough"): {"f_cough#a1": "咳嗽咳痰情况", "f_cough#a2": "是否伴有胸痛"},
    ("CAP-001", 2, "f_dyspnea"): {"f_dyspnea#a1": "活动时是否气短", "f_dyspnea#a2": "休息时气短是否缓解"},
    ("CAP-001", 2, "f_hx"): {"f_hx#a1": "吸烟史", "f_hx#a2": "基础病史", "f_hx#a3": "药物过敏史"},
    ("DKA-001", 2, "f_gi"): {"f_gi#a1": "恶心呕吐情况", "f_gi#a2": "腹痛情况"},
}


def _history_dimensions(case, item_id, covered, required):
    labels = _HISTORY_DIMENSIONS.get((case.case_id, case.version, item_id))
    if not labels or labels.keys() != required:
        return None
    return ("、".join(label for key, label in labels.items() if key in covered),
            "、".join(label for key, label in labels.items() if key not in covered))


def _atom_gap_detail(case, rubric_item_id: str, covered: set[str], required: set[str]) -> str:
    from .patient_answers import fact_fragments
    fact = next((f for f in case.facts if f.fact_id == rubric_item_id), None)
    if not fact:
        return ""
    obtained = [f.content for f in fact_fragments(fact) if f.atom_id in covered & required]
    missing = required - covered
    if not obtained or not missing:
        return ""
    # Name the follow-up question without disclosing the unelicited patient answer.
    gap = ("休息时气短是否缓解" if case.case_id == "CAP-001" and case.version in (1, 2)
           and missing == {"f_dyspnea#a2"} else f"{len(missing)} 项待追问信息")
    dimensions = _history_dimensions(case, rubric_item_id, covered, required)
    if dimensions:
        gap = dimensions[1]
    return f"（已取得：{'、'.join(obtained)}；仍缺：{gap}）"


# Directional follow-up wording for partially-covered ask items, keyed by
# (case_id, case_version, item_id). Version-scoped so a historical case version keeps its own
# wording; key = the STILL-MISSING atom. The wording names what was obtained and which
# dimension to ask next — never the patient's unelicited answer, which stays in the case file.
_ATOM_FOLLOW_UPS: dict[tuple[str, int, str], dict[str, str]] = {
    ("APPY-001", 2, "f_onset"): {
        # a1 = 起病时间（"大约24小时前开始的"）, a3 = 诱因（"没有明显诱因"）
        "f_onset#a1": "起病诱因已取得，仍需追问起病时间（如什么时候开始、持续多久）",
        "f_onset#a3": "起病时间已取得，仍需追问起病诱因（如受伤、受凉或饮食等诱因方向）",
    },
}


def _atom_follow_up(case, rubric_item_id: str, covered: set[str], required: set[str]) -> str | None:
    """A directional follow-up suggestion for one partially covered ask item.

    Returns wording like「起病时间已取得，仍需追问起病诱因」 — it says what was obtained
    and which dimension to ask next, never the patient's still-hidden answer. Cases without
    an explicit mapping fall back to the atom-gap detail in the reason (no invented wording).
    """
    dimensions = _history_dimensions(case, rubric_item_id, covered, required)
    if dimensions and all(dimensions):
        return f"{dimensions[0]}已取得，仍需追问{dimensions[1]}"
    mapping = _ATOM_FOLLOW_UPS.get((case.case_id, case.version, rubric_item_id))
    if not mapping:
        return None
    missing = required - covered
    obtained = required & covered
    if not missing or not obtained:
        return None
    for atom_id, wording in mapping.items():
        if atom_id in missing:
            return wording
    return None


def _normalize(text: str) -> str:
    return "".join(text.casefold().split())


def student_score_snapshot(snapshot: ScoreSnapshot, case) -> ScoreSnapshot:
    """Filter feedback text without rewriting sealed scores or historical records."""
    forbidden = diagnosis_leak_terms(case) | {"api_key", "secret", "turn_token", "traceback", "sentinel"}
    items = []
    for item in snapshot.items:
        updates = {}
        for field, fallback in (("reason", "请结合本次训练证据复核评分。"),
                                ("improvement", "请根据病史与检查给出明确结论，并请教师复核依据。")):
            if any(term in _normalize(getattr(item, field)) for term in forbidden):
                updates[field] = fallback
        items.append(item.model_copy(update=updates))
    return snapshot.model_copy(update={"items": items})


def _normalize_statement(text: str) -> str:
    return _normalize(text).translate(_PUNCTUATION)


def _diagnosis_match(spec: DiagnosisSpec, diagnosis: str) -> tuple[bool, bool]:
    """Return (hit, needs_review) for a submitted diagnosis against a case's diagnosis spec."""
    normalized = _normalize_statement(diagnosis)
    if not normalized:
        return False, False
    names = [_normalize_statement(name) for name in spec.names if name.strip()]
    if not names:
        return False, False
    target = "(?:" + "|".join(re.escape(name) for name in names) + ")"
    if not re.search(rf"(?<![a-z]){target}(?![a-z])", normalized):
        return False, False

    # Automatic credit is deliberately limited to auditable, positive forms.
    # Other free-text formulations remain reviewable rather than becoming a
    # hidden keyword classifier.
    positive_patterns = [
        rf"^{target}$",
        rf"^(?:明确诊断|诊断为|确诊|明确为){target}$",
        rf"^{target}已确诊$",
    ]
    placeholder = re.escape("{name}")
    for template in spec.extra_positive:
        escaped = re.escape(_normalize_statement(template))
        positive_patterns.append("^" + escaped.replace(placeholder, target) + "$")
    if any(re.fullmatch(pattern, normalized) for pattern in positive_patterns):
        return True, False

    negative_patterns = (
        rf"^不是{target}$",
        rf"^非{target}$",
        rf"^未见{target}$",
        rf"^{target}(?:不成立|已否定|未被证实|未证实|已排除)$",
        rf"^(?:不考虑|不支持|否认){target}$",
        rf"^(?:排除诊断|排除)[：]{target}$",
    )
    if any(re.fullmatch(pattern, normalized) for pattern in negative_patterns):
        return False, False

    # Any non-whitelisted composite or historical statement is reviewable.
    return False, True


def _released_reports(event, case) -> dict[str, str]:
    keys = _exam_result_keys(event)
    reports = {exam.exam_id: exam.result or "" for exam in case.exams if exam.exam_id in keys}
    reports.update(event.result.get("released_reports", {}))
    if event.action == ActionKind.ORDER_EXAM and event.result.get("practice_report"):
        reports[event.payload["exam_id"]] = event.result["practice_report"]
    return reports


def _event_visible_parts(event, case) -> list[str]:
    keys = _event_keys(event)
    parts = [fact.content for fact in case.facts if fact.fact_id in keys]
    if event.action == ActionKind.ASK:
        parts.append(str(event.result.get("answer", "")))
    parts.extend(_released_reports(event, case).values())
    return parts


def _event_supports_text(event, text: str, case) -> bool:
    candidate = _normalize(text)
    if sum(char.isalnum() for char in candidate) < 2:
        return False
    return any(
        part and candidate in _normalize(part)
        for part in _event_visible_parts(event, case)
    )


def _exam_result_keys(event) -> set[str]:
    if event.action in {ActionKind.WAIT, ActionKind.EXECUTE_TREATMENT, ActionKind.ASK}:
        return set(event.result.get("ready_exam_ids", []))
    if event.action == ActionKind.ORDER_EXAM and event.result.get("state") == "ready":
        return {event.payload["exam_id"]}
    return set()


def _event_keys(event) -> set[str]:
    """Fact ids and exam ids that the student actually learned from this event."""
    if event.action == ActionKind.ASK:
        return set(event.payload.get("matched_fact_ids", [])) | _exam_result_keys(event)
    if event.action in {ActionKind.WAIT, ActionKind.EXECUTE_TREATMENT}:
        return _exam_result_keys(event) | set(event.fact_ids_revealed)
    return _exam_result_keys(event)


def _matching_keys(event, text, case) -> set[str]:
    candidate = _normalize(text)
    information_length = sum(char.isalnum() for char in candidate)
    if information_length < 2:
        return set()
    available = _event_keys(event)
    parts = [(f.fact_id, f.content) for f in case.facts]
    parts.extend(_released_reports(event, case).items())
    return {key for key, content in parts if key in available and content
            and (candidate == _normalize(content) or information_length >= 4 and candidate in _normalize(content))}


_EVIDENCE_SEPARATORS = re.compile(r"[、；;，,。\n]+")


def _evidence_pieces(texts, cited, case) -> list[str]:
    """Split one evidence box listing several facts ("A、B") when every part maps to cited evidence.

    Text that already matches, or whose parts do not all match, is kept whole so that partial or
    vague wording still goes to teacher review instead of earning credit piecemeal.
    """
    pieces: list[str] = []
    for text in texts:
        if any(_matching_keys(event, text, case) for event in cited):
            pieces.append(text)
            continue
        parts = [part.strip() for part in _EVIDENCE_SEPARATORS.split(text) if part.strip()]
        if len(parts) > 1 and all(any(_matching_keys(event, part, case) for event in cited) for part in parts):
            pieces.extend(parts)
        else:
            pieces.append(text)
    return pieces


def _score_differential(rubric, candidate, events, event_ids, case, *, review_direction=False):
    """Rule-based differential scoring. Returns (score, hit, review, evidence, reason, improvement)."""
    rule = rubric.differential
    if candidate is None:
        return 0.0, False, False, [], "未提交该鉴别诊断候选", rubric.improvement or f"建议把「{rubric.description}」所指的候选纳入鉴别，并写明支持与反对证据。"
    cited_ids = candidate.get("evidence_event_ids") or []
    cited = [event for event in events if event.event_id in cited_ids]
    invalid = [event_id for event_id in cited_ids if event_id not in event_ids]
    verified: dict[str, set[str]] = {"correct_supporting": set(), "correct_opposing": set()}
    reversed_texts: list[str] = []
    uncertain_texts: list[str] = []
    used_events: set[str] = set()
    support_keys, oppose_keys = set(rule.supporting_keys), set(rule.opposing_keys)
    for role, texts in (
        ("supporting", candidate.get("supporting_evidence", [])),
        ("opposing", candidate.get("opposing_evidence", [])),
    ):
        for text in _evidence_pieces(texts, cited, case):
            matched = [event for event in cited if _matching_keys(event, text, case)]
            keys = set().union(*(_matching_keys(event, text, case) for event in matched)) if matched else set()
            on_side = keys & (support_keys if role == "supporting" else oppose_keys)
            other_side = keys & (oppose_keys if role == "supporting" else support_keys)
            if on_side and other_side:
                uncertain_texts.append(text)
            elif on_side:
                verified[f"correct_{role}"].update(on_side)
                used_events.update(event.event_id for event in matched if _matching_keys(event, text, case) & on_side)
            elif other_side:
                reversed_texts.append(text)
            else:
                uncertain_texts.append(text)
    got_support = min(len(verified["correct_supporting"]), rule.min_supporting)
    got_oppose = min(len(verified["correct_opposing"]), rule.min_opposing)
    required = rule.min_supporting + rule.min_opposing
    fraction = (got_support + got_oppose) / required if required else 0.0
    score = rubric.weight * fraction
    full = (required > 0 and got_support + got_oppose == required
            and not reversed_texts and not uncertain_texts and not invalid)
    notes: list[str] = []
    advice: list[str] = []
    if got_support < rule.min_supporting:
        notes.append(f"有效支持证据 {len(verified['correct_supporting'])}/{rule.min_supporting}")
        advice.append("补充一条来自已获得问诊或检查结果、且确实支持该候选的证据")
    if got_oppose < rule.min_opposing:
        notes.append(f"有效反对证据 {len(verified['correct_opposing'])}/{rule.min_opposing}")
        advice.append("补充一条来自已获得问诊或检查结果、且确实反对该候选的证据")
    if reversed_texts:
        notes.append("支持/反对方向与病例规则相反")
        advice.append("核对证据的方向：把反对该候选的结果写进「反对证据」，反之写进「支持证据」")
    if invalid:
        notes.append("部分引用的事件不存在或不在封存范围内")
        advice.append("只引用回放中封存前已发生且已取得结果的事件ID")
    if not cited and not invalid:
        notes.append("未引用任何证据事件")
        advice.append("在证据事件中选择已取得结果的问诊或检查事件")
    review = bool(uncertain_texts or invalid or (review_direction and reversed_texts))
    if review_direction and reversed_texts:
        notes.append("需教师复核推理方向")
    if uncertain_texts:
        notes.append("部分证据文字无法与病例规则自动对应，需教师复核")
    if invalid:
        notes.append("当前分数仅计有效证据，须教师复核后定分")
    reason = "已找到符合病例规则的支持/反对证据" if full else "；".join(notes) or "证据不足"
    improvement = "" if full else (rubric.improvement or "；".join(advice) or "补充可核对的证据")
    evidence = [e.event_id for e in cited if e.event_id in used_events] if used_events else [e for e in cited_ids if e in event_ids]
    return score, full, review, evidence, reason, improvement


def _default_improvement(rubric) -> str:
    if rubric.improvement:
        return rubric.improvement
    return {
        "ask_event": f"建议询问：{rubric.description}",
        "exam_order": f"建议开立：{rubric.description}",
        "diagnosis": "请给出明确、单一的诊断结论，避免使用否定、疑问或不确定的表述。",
        "treatment_execution": f"需在确认后实际执行：{rubric.description}（仅计划不计入执行）",
        "ddx_evidence": f"请补充：{rubric.description}，并引用已取得结果的事件。",
    }.get(rubric.evidence_type, f"建议改进：{rubric.description}")


STEWARDSHIP_ITEM = "exam_stewardship"
STEWARDSHIP_PENALTY = 0.25


def _exam_stewardship(events, case, *, excess=None) -> ScoreItem:
    """Penalise orders the case does not call for: the student chose from the full catalogue."""
    from . import exam_catalog

    case_ids = {e.exam_id for e in case.exams if e.configured}
    case_names = {e.exam_id: e.standard_name for e in case.exams}
    acceptable = set(getattr(case, "acceptable_exams", []) or [])

    def entry_of(exam_id: str):
        return exam_catalog.find(exam_id) or exam_catalog.entry_for_name(case_names.get(exam_id, ""))

    practice = any("practice_report" in e.result for e in events)

    if excess is not None:
        practice = True
    if practice:
        acceptable.update(exam_catalog.adjuncts(case))

    def tolerated(exam_id: str) -> bool:
        if exam_id in case_ids:
            return True
        entry = entry_of(exam_id)
        return entry is not None and ((entry.baseline and not practice) or entry.name in acceptable
                                      or any(a in acceptable for a in entry.aliases))

    orders = [e for e in events if e.action == ActionKind.ORDER_EXAM]
    extra = [e for e in orders if not tolerated(e.payload.get("exam_id", ""))]
    if excess is not None:
        excess.extend(extra)
    names = []
    cost = 0

    for event in orders:
        entry = entry_of(event.payload.get("exam_id", ""))
        if entry is not None:
            cost += entry.cost
    for event in extra:
        entry = entry_of(event.payload.get("exam_id", ""))
        names.append(entry.name if entry else event.payload.get("exam_id", ""))
    score = max(0.0, 1.0 - STEWARDSHIP_PENALTY * len(extra))
    meaningful = any(e.payload["exam_id"] in case_ids for e in orders)
    if practice and not meaningful:
        score = 0.0
    if not orders:
        reason, improvement = "未开立任何检查", "根据问诊结果有针对性地开立检查。"
        score = 0.0
    elif practice and not meaningful:
        reason = "未开立病例目标检查，检查合理性不得分" + ("；无关检查：" + "、".join(names) if names else "")
        improvement = "结合主诉与鉴别诊断选择有针对性的检查。"
    elif extra:
        reason = f"开立了与本病例无关的检查 {len(extra)} 项：{'、'.join(names)}"
        improvement = "开单前先明确想验证或排除的诊断，只开能改变处理决策的检查，避免增加费用和等待时间。"
    else:
        reason, improvement = "未开立与本病例无关的检查（已按病例目标核对）", ""
    optional = [entry_of(e.payload["exam_id"]).name for e in orders
                if e.payload["exam_id"] not in case_ids and tolerated(e.payload["exam_id"])]
    if practice and optional:
        reason += "；辅助或排除性检查不扣分：" + "、".join(optional)
    if practice and extra and meaningful:
        reason += f"；合理性扣 {1 - score:g} 分（每项 0.25，最多 1 分）"
    return ScoreItem(item_id=STEWARDSHIP_ITEM, stage="检查选择", hit=score == 1.0, score=score,
                     max_score=1.0, evidence_event_ids=[e.event_id for e in (orders if practice else extra or orders)],
                     reason=f"{reason}（目录价合计约 {cost} 元）", improvement=improvement)


def score_session(state: SessionState, case) -> ScoreSnapshot:
    from .clinical_practice import current
    guided = current(case)
    revised = guided and state.practice_revision >= 1
    seal_seq = state.seal_seq if state.seal_seq is not None else len(state.events)
    events = state.events[:seal_seq]
    event_ids = {event.event_id for event in events}
    items: list[ScoreItem] = []
    extras = []
    stewardship = _exam_stewardship(events, case, excess=extras if guided else None)
    needs_review = any(e.result.get("review_question") for e in events)

    for rubric in case.rubric:
        evidence: list[str] = []
        hit = False
        score_override: float | None = None
        improvement: str | None = None
        reason = "未找到满足时点和证据类型的事件"
        if rubric.evidence_type == "ask_event":
            if rubric.required_atom_ids:
                from .patient_answers import atom_keys, fact_fragments
                fact = next(f for f in case.facts if f.fact_id == rubric.item_id)
                required = {f.atom_id for f in fact_fragments(fact)
                            if atom_keys(f.atom_id).intersection(rubric.required_atom_ids)}
                evidence, covered = [], set()
                for event in events:
                    if event.action != ActionKind.ASK:
                        continue
                    answered = set(event.result.get("answer_atom_ids", []))
                    # Pre-atom events recorded full disclosure only; an explicit empty atom list is not legacy.
                    if "answer_atom_ids" not in event.result and rubric.item_id in event.payload.get("matched_fact_ids", []):
                        answered = required
                    gained = {key for key in required - covered if atom_keys(key) & answered}
                    if gained:
                        evidence.append(event.event_id)
                        covered |= gained
                hit = required <= covered
                if not hit and covered:
                    detail = _atom_gap_detail(case, rubric.item_id, covered, required)
                    reason = f"已取得 {len(covered)}/{len(required)} 项量表要求的问答，尚未问齐{detail}"
                    # Partial coverage gets a directional follow-up: what was obtained and
                    # which dimension to ask next — never the patient's unelicited answer.
                    follow_up = _atom_follow_up(case, rubric.item_id, covered, required)
                    if follow_up:
                        improvement = follow_up
            else:
                evidence = [
                    event.event_id
                    for event in events
                    if event.action == ActionKind.ASK
                    and rubric.item_id in event.payload.get("matched_fact_ids", [])
                ]
                hit = bool(evidence)
                # Legacy items still require whole-fact evidence. Explain a partial
                # answer using authored dimensions without awarding partial credit.
                labels = _HISTORY_DIMENSIONS.get((case.case_id, case.version, rubric.item_id))
                if labels and not hit:
                    covered = {atom for event in events if event.action == ActionKind.ASK
                               for atom in event.result.get("answer_atom_ids", []) if atom in labels}
                    if covered and covered != labels.keys():
                        obtained, missing = _history_dimensions(case, rubric.item_id, covered, labels.keys())
                        reason = f"已了解{obtained}，尚未问齐{missing}"
                        improvement = f"请继续追问{missing}"
                        if case.case_id == "DKA-001" and rubric.item_id == "f_hx" and any(
                            e.action == ActionKind.ASK and "f_insulin#a2" in e.result.get("answer_atom_ids", [])
                            for e in events
                        ):
                            reason += "；近期用药中断已问到，与平时用药方案分开核对"
        elif rubric.evidence_type == "exam_order":
            matching_events = [
                event.event_id
                for event in events
                if event.action == ActionKind.ORDER_EXAM
                and event.payload.get("exam_id") == rubric.item_id
            ]
            if rubric.ordering_constraint == "first_exam_before_wait":
                first_order = next(
                    (event for event in events if event.action == ActionKind.ORDER_EXAM),
                    None,
                )
                prior_wait = any(
                    event.action == ActionKind.WAIT
                    and int(event.payload.get("minutes", 0)) > 0
                    for event in events
                    if first_order is None or event.seq < first_order.seq
                )
                hit = bool(matching_events) and bool(first_order) and (
                    first_order.payload.get("exam_id") == rubric.item_id
                ) and not prior_wait
                evidence = matching_events if hit else []
                if matching_events and not hit:
                    reason = "检查开立顺序不满足病例配置的优先条件"
                    improvement = rubric.improvement or f"该检查应优先于其他检查和等待开立：{rubric.description}"
            else:
                evidence = matching_events
                hit = bool(evidence)
        elif rubric.evidence_type == "ddx_evidence":
            candidate = next(
                (
                    c
                    for c in (state.differential_submission or {}).get("candidates", [])
                    if c.get("candidate_id") == rubric.item_id
                ),
                None,
            )
            if rubric.differential is not None:
                score_override, hit, review, evidence, reason, improvement = _score_differential(
                    rubric, candidate, events, event_ids, case, review_direction=revised
                )
                needs_review = needs_review or review
            elif candidate is not None:
                evidence = candidate.get("evidence_event_ids") or []
                texts = candidate.get("supporting_evidence", []) + candidate.get("opposing_evidence", [])
                cited_events = [event for event in events if event.event_id in evidence]
                valid_citations = (
                    bool(evidence)
                    and set(evidence).issubset(event_ids)
                    and bool(cited_events)
                    and bool(texts)
                )
                text_matches = valid_citations and all(
                    any(_event_supports_text(event, text, case) for event in cited_events)
                    for text in texts
                )
                if valid_citations:
                    needs_review = True
                    reason = (
                        "证据引用有效但医学支持/反对关系未配置可审计规则，需人工复核"
                        if text_matches
                        else "证据存在但无法可靠确认与该鉴别诊断的关联性，需人工复核"
                    )
        elif rubric.evidence_type == "diagnosis":
            diagnosis = str((state.diagnosis_submission or {}).get("diagnosis", "")).strip()
            hit, uncertain = _diagnosis_match(rubric.diagnosis, diagnosis)
            if uncertain:
                needs_review = True
                reason = "诊断表述不确定，需人工复核"
            elif not hit and diagnosis:
                reason = "提交的诊断与病例的诊断结论不符或表述为否定"
            elif not diagnosis:
                reason = "未提交诊断"
            if hit:
                evidence = [event.event_id for event in events if event.action == ActionKind.SUBMIT_DIAGNOSIS]
        elif rubric.evidence_type == "treatment_execution":
            accepted = {rubric.item_id}
            if (case.case_id.startswith("SP-") and case.version in (3, 4, 5, 6) and not case.source_case_id
                    and rubric.item_id == "assess"):
                accepted.add("consult")
                if guided and case.version == 6:
                    accepted.add("handoff")
            evidence = [
                event.event_id
                for event in events
                if event.action == ActionKind.EXECUTE_TREATMENT
                and event.payload.get("treatment_id") in accepted
                and event.executed
            ]
            hit = bool(evidence)
            if hit and rubric.required_prior_exam_ids:
                first_execution = next(event for event in events if event.event_id == evidence[0])
                required = set(rubric.required_prior_exam_ids)
                prior_results = [event for event in events if event.seq < first_execution.seq and event.executed
                                 and required.intersection(_exam_result_keys(event))]
                obtained = set().union(*(_exam_result_keys(event) for event in prior_results))
                prior_ids = {event.event_id for event in prior_results}
                evidence = [event.event_id for event in events
                            if event.event_id in evidence or event.event_id in prior_ids]
                if required - obtained:
                    hit = False
                    needs_review = True
                    reason = "首次执行处置前未取得病例量表要求的全部检查结果，需教师复核"
                    improvement = rubric.improvement or "请核对处置首次执行前已回报的检查证据；事后补检查或再次执行不补回事前证据。"
            if not evidence and any(
                event.action == ActionKind.PLAN_TREATMENT and event.payload.get("treatment_id") in accepted
                for event in events
            ):
                reason = "仅提交了计划，未确认执行"

        if revised and rubric.evidence_type == "ask_event" and hit:
            # A generic invitation may legitimately elicit a fact, but is not
            # evidence of a targeted follow-up. Later specific questions count.
            observed = [e for e in events if e.event_id in evidence
                        and e.result.get("answer") and not e.result.get("fallback")
                        and rubric.item_id in e.result.get("fact_ids", [])]
            if not observed:
                hit, evidence, needs_review = False, [], True
                reason = "未找到相符的患者回答，需教师复核"
            elif rubric.item_id == "f_followup" and all(e.result.get("open_prompt") for e in observed):
                hit, score_override = False, rubric.weight / 2
                reason = "开放追问获得了线索，尚未针对该线索核实。"
                improvement = rubric.improvement or rubric.description
        if hit:
            reason = "已找到符合条件的事件证据" if rubric.evidence_type != "ddx_evidence" or rubric.differential is None else reason
        if (case.case_id.startswith("SP-") and case.version in {2, 3, 4, 5, 6} and
                rubric.evidence_type == "treatment_execution" and hit):
            earlier = [e for e in events if e.rule_id in {"deferred", "premature_closure", "late",
                       "late_after_exam", "review_due", "result_due", "unsafe_discharge"}
                       or (case.version in (3, 4, 5, 6) and e.action == ActionKind.EXECUTE_TREATMENT and e.executed
                           and e.payload.get("treatment_id") in {"defer", "dismiss", "symptom_only"})]
            if earlier:
                corrected = [e for e in events if e.event_id in evidence and e.seq > earlier[-1].seq]
                score_override = rubric.weight / 2 if corrected else 0
                evidence = [e.event_id for e in events if e in earlier or e.event_id in evidence]
                hit = False
                reason = "已补做针对性评估；此前有延误或提前结束评估，保留一半处置分。"
                if not corrected:
                    reason = "执行评估后又中止处置，未见后续纠正。"
                improvement = "核对首次处置与异常出现的先后顺序，及时评估并记录复查计划。"
        if guided and rubric.evidence_type == "treatment_execution":
            decisions = [e for e in events if e.action == ActionKind.EXECUTE_TREATMENT and e.executed]
            custom = [e for e in decisions if e.payload.get("treatment_id") == "propose"]
            if custom:
                needs_review = True
                evidence.extend(e.event_id for e in custom if e.event_id not in evidence)
            if custom and not any(e.payload["treatment_id"] in accepted for e in decisions):
                reason, improvement = "自拟处置已记录，待教师判断。", "复核自拟方案、依据及复评计划。"
            if any(e.payload["treatment_id"] in accepted for e in decisions):
                last = next(e for e in reversed(decisions) if e.payload["treatment_id"] in accepted)
                keys = {"f_detail", "f_followup", "f_context"}
                if case.version == 6:
                    keys.update({"story_0", "story_1"})
                prior = [e for e in events if e.seq < last.seq and keys & _event_keys(e)]
                if state.practice_revision >= 2:
                    prior = [e for e in prior if not e.result.get("open_prompt")
                             and not e.result.get("fallback") and e.result.get("answer")]
                # A targeted result can substitute for history only if the learner
                # actually used it in the differential before intervening.
                history = list(prior)
                supported = False
                if revised and (not prior or state.practice_revision >= 2) and len(extras) < 4:
                    # Only the last differential recorded BEFORE the intervention
                    # can establish this route. A reversed citation is not proof.
                    decision = next((e for e in reversed(events) if e.seq < last.seq
                                     and e.action == ActionKind.SUBMIT_DIFFERENTIAL), None)
                    if decision:
                        earlier = [e for e in events if e.seq < decision.seq]
                        rule = next(r for r in case.rubric if r.item_id == "alternative")
                        candidate = next((c for c in decision.payload.get("candidates", [])
                                          if c.get("candidate_id") == rule.item_id), None)
                        if _score_differential(rule, candidate, earlier, {e.event_id for e in earlier}, case)[1]:
                            supported = True
                            if not prior:
                                prior = [decision]
                            elif state.practice_revision >= 2:
                                evidence.append(decision.event_id)
                if not revised and not prior and len(extras) < 4:
                    reports = {e.event_id for e in events if "ex_focus" in _exam_result_keys(e)}
                    prior = [e for e in events if e.action == ActionKind.SUBMIT_DIFFERENTIAL and e.seq < last.seq
                             and any(reports.intersection(c.get("evidence_event_ids", []))
                                     and any(_event_supports_text(r, t, case)
                                             for r in events if r.event_id in reports and r.seq < e.seq
                                             for t in c.get("opposing_evidence", []) + c.get("supporting_evidence", []))
                                     for c in e.payload.get("candidates", []))]
                if not prior:
                    hit, score_override = False, 0
                    reason = "处置依据待复核：未主动核实关键线索，也未在鉴别中正确引用目标检查。"
                    if last.payload.get("parameters", {}).get("rationale"):
                        reason = "已记录处置理由，缺少可自动验证的前置证据，待教师复核。"
                    improvement = "紧急处置可先行，请说明依据供教师复核。"
                    needs_review = True
                else:
                    evidence = list(dict.fromkeys([prior[0].event_id, *evidence]))
                    if hit and any(e.seq < prior[0].seq and e.payload["treatment_id"] in accepted for e in decisions):
                        hit, score_override, needs_review = False, rubric.weight / 2, True
                        reason = "先执行后补充依据并再次评估，首次处置时点待复核。"
                        improvement = "说明首次紧急处置的理由和复评过程。"
                if state.practice_revision >= 2 and hit and (not supported or state.practice_revision >= 3):
                    risk = [e for e in events if e.seq < last.seq and e.action == ActionKind.ASK
                            and e.result.get("answer") and not e.result.get("fallback")
                            and not e.result.get("open_prompt")
                            and {"f_allergy", "f_meds", "f_past"} & _event_keys(e)]
                    evidence = list(dict.fromkeys([*evidence, *(e.event_id for e in risk)]))
                    if not supported or not history or not risk:
                        hit, needs_review = False, True
                        missing = [label for available, label in (
                            (history, "主动问诊线索"), (risk, "用药、过敏或基础病风险"),
                            (supported, "方向正确的鉴别依据")) if not available]
                        score_override = rubric.weight * (0.5 if risk or supported else 0.25)
                        reason = "处置前尚缺" + "、".join(missing) + "，暂计部分分，待教师复核。"
                        improvement = "结合当时所获线索与风险说明处置和复评计划。紧急处置可先行。"
                rationale = last.payload.get("parameters", {}).get("rationale", "").strip()
                if state.practice_revision >= 3 and re.search(
                        r"(?:^|[，。；,;\s])(?:也|一律|完全)?(?:不管检查结果|不考虑风险|无需复评|不用复评|忽略风险)(?:$|[，。；,;\s])",
                        rationale):
                    hit, needs_review = False, True
                    score_override = 0
                    reason = "处置理由明确排除检查、风险或复评，暂不计分，待教师核对原话及情境。"
                    improvement = "解释当时的风险判断、紧急程度和复评安排。"
                if state.practice_revision >= 2 and hit and rationale:
                    # Structured evidence establishes the provisional score only.
                    # Never endorse a free-text plan (including a contradictory one).
                    needs_review = True
                    reason = "已核对处置前的鉴别依据；另附的处置理由待教师复核。"
        if guided and rubric.evidence_type == "ddx_evidence":
            other = next((c for c in (state.differential_submission or {}).get("candidates", [])
                          if c.get("candidate_id") == "contrast"), None)
            if other:
                cited = [e for e in events if e.event_id in other.get("evidence_event_ids", [])]
                texts = other.get("supporting_evidence", []) + other.get("opposing_evidence", [])
                if texts and cited and set(other["evidence_event_ids"]) <= event_ids and all(any(_event_supports_text(e, t, case) for e in cited) for t in texts):
                    needs_review = True
                    evidence.extend(e.event_id for e in cited if e.event_id not in evidence)
                    if not hit:
                        reason = "已引用其他鉴别方向的证据，待教师复核其相关性与方向。"
        score = score_override if score_override is not None else (rubric.weight if hit else 0.0)
        if improvement is None:
            improvement = "" if hit else _default_improvement(rubric)
        items.append(
            ScoreItem(
                item_id=rubric.item_id,
                stage=rubric.stage,
                hit=hit,
                score=score,
                max_score=rubric.weight,
                evidence_event_ids=evidence,
                reason=reason,
                improvement=improvement,
            )
        )

    if guided and (case.version == 6 or revised):
        # A diagnosis guessed before evidence is a hypothesis. Reconsideration after
        # obtaining evidence is permitted; a late order alone cannot change the grade.
        diagnosis = next(i for i in items if i.item_id == "diagnosis")
        if diagnosis.hit:
            final = next(e for e in reversed(events) if e.action == ActionKind.SUBMIT_DIAGNOSIS)
            supporting = [e for e in events if e.seq < final.seq and
                          ({"f_detail", "f_context", "f_followup", "story_0", "story_1", "ex_focus"} & _event_keys(e))]
            if not supporting:
                diagnosis.score = diagnosis.max_score / 2
                diagnosis.hit = False
                diagnosis.reason = "诊断名称吻合，但提交前没有取得关键病史或目标报告，保留一半分值。"
                diagnosis.improvement = "取得证据后重新提交诊断；紧急情形可请教师复核。"
                needs_review = True
            else:
                diagnosis.evidence_event_ids.insert(0, supporting[-1].event_id)
        treatment = next(i for i in items if i.item_id == "assess")
        from .exam_catalog import latest_rescue
        rescue_seq = latest_rescue(state)
        rescue = next((e for e in events if e.seq == rescue_seq and e.rule_id == "rescue"), None)
        if rescue and treatment.score:
            observed = next((e for e in events if e.rule_id == "observed" and e.seq > rescue.seq), None)
            if not observed or state.clinical_state.value != "stabilized":
                treatment.score = min(treatment.score, treatment.max_score / 4)
                treatment.hit = False
                treatment.reason = "已启动补救，尚未完成本轮复查与床旁复评。"
                treatment.improvement = "按本次病情变化获取新报告，并再次评估。"
            else:
                treatment.evidence_event_ids.extend(e.event_id for e in events if rescue.seq < e.seq <= observed.seq
                                                    and (e == observed or _exam_result_keys(e)))
                treatment.reason = "已补救并完成复查与复评；保留此前延误或不当处置记录。"

    if guided:
        if extras:
            focus = next(i for i in items if i.item_id == "ex_focus")
            penalty = min(focus.score, 0.5 * len(extras))
            if penalty:
                focus.score -= penalty
                focus.hit = False
                focus.reason = f"目标检查已开，但另有 {len(extras)} 项非目标检查，选择分扣 {penalty:g}。"
                focus.improvement = "结合主诉和鉴别目标说明每一项检查的用途。"
                focus.evidence_event_ids.extend(e.event_id for e in extras)
            if len(extras) >= 4:
                needs_review = True
    items.append(stewardship)

    return ScoreSnapshot(
        session_id=state.session_id,
        seal_seq=seal_seq,
        total_score=sum(item.score for item in items),
        max_score=sum(item.max_score for item in items),
        status="needs_review" if needs_review else "complete",
        items=items,
    )
