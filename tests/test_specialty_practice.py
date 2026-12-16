from app.case_authoring import check_case
from app.case_store import CaseStore
from app.department_catalog_data import DEPARTMENT_NAMES, SUBSPECIALTY_NAMES
from app.exam_catalog import CATALOG, GENERIC_RESULT, entry_for_name
from app.models import ActionKind
from app.state_machine import StateMachine
from app.storage import SessionRepository
from app.student_views import project_state
from test_cases_config import Api, ROOT


def test_catalogue_coverage_and_seal(tmp_path):
    store = CaseStore(ROOT / "cases", extended=True)
    rows = store.list_public()
    assert set(DEPARTMENT_NAMES) == {c["department_code"] for c in rows}
    assert set(SUBSPECIALTY_NAMES) == {c["subspecialty_code"] for c in rows if c["subspecialty_code"]}
    assert not store.list_public(include_unpublished=False)
    repo = SessionRepository(tmp_path / "practice.db")
    machine = StateMachine(store, repo)
    for row in rows:
        case = store.get_by_public_id(row["public_id"])
        if case.case_id.startswith("SP-"):
            assert not [i for i in check_case(case) if i.level == "error"]
        state = store.new_session(case, "demo-test")
        repo.create(state)
        target = case.exams[0]
        payload = {"exam_id": entry_for_name(target.standard_name).catalog_id, "instant": True}
        machine.apply(state, "one", ActionKind.ORDER_EXAM, payload)
        machine.apply(state, "one", ActionKind.ORDER_EXAM, payload)
        assert len(state.orders) == 1 and state.orders[0].result == target.result
        machine.apply(state, "seal", ActionKind.SEAL, {})
        saved = repo.get(state.session_id, state.owner_id)
        assert saved.sealed and saved.score_snapshot.total_score > 0
        assert len({i.stage for i in saved.score_snapshot.items}) == 5


def test_reports_immediate_and_replayed(tmp_path):
    store = CaseStore(ROOT / "cases", extended=True)
    repo = SessionRepository(tmp_path / "exams.db")
    machine = StateMachine(store, repo)
    case = store.get_by_public_id("CASE-001")
    state = store.new_session(case, "demo-test")
    repo.create(state)
    for entry in CATALOG:
        machine.apply(state, entry.catalog_id, ActionKind.ORDER_EXAM,
                      {"exam_id": entry.catalog_id, "instant": True})
    restored = project_state(repo.get(state.session_id, state.owner_id), case)
    assert restored["sim_time_minutes"] == 0
    assert next(o for o in restored["orders"] if o["exam_name"] == "心电图")["classification"] == "abnormal"
    for order, event in zip(restored["orders"], restored["events"], strict=True):
        assert order["state"] == "ready" and order["result"] not in (None, "", GENERIC_RESULT)
        assert event["result"]["exam_results"][0]["result"] == order["result"]


def test_irrelevant_only_never_earns_credit(tmp_path, monkeypatch):
    api = Api(tmp_path, monkeypatch)
    for names, expected in [(["肠镜"], 0), (["心电图"], 1), (["心电图", "肠镜"], 0.75), (["心电图", "血氧饱和度"], 1)]:
        sid = api.start("CASE-001")
        for name in names:
            answer = api.act(sid, "order_exam", {"exam_id": entry_for_name(name).catalog_id, "instant": True})
            assert answer["response"]["exam_results"][0]["result"]
        api.act(sid, "seal", {})
        state = api.repository.get(sid, "demo-cfg")
        assert state.score_snapshot.items[-1].score == expected


def test_specialty_revision_history_and_consequences(tmp_path):
    from app.specialty_cases import URGENT
    from app.adapters import render_selected_answer, authorized_answer_or_fallback
    from app.disclosure import classify_turn

    store = CaseStore(ROOT / "cases", extended=True)
    repo = SessionRepository(tmp_path / "revision.db")
    machine = StateMachine(store, repo)
    for case in store._cases.values():
        if not case.case_id.startswith("SP-") or case.version != 2:
            continue
        assert len(store.get(case.case_id, 1).facts) == 3
        state = store.new_session(case, "demo-revision")
        repo.create(state)
        for question, fact_id in [("以前得过什么病", "f_past"), ("吃什么药", "f_meds"),
                                  ("有药物过敏吗", "f_allergy"), ("家族史", "f_family"),
                                  ("心情怎么样", "f_concern")]:
            selected = classify_turn(state, question, case.facts)[0]
            assert [f.fact_id for f in selected] == [fact_id], (case.case_id, question)
            fragments, text = render_selected_answer(selected, [fact_id], question)
            answer, ids, fallback = authorized_answer_or_fallback(text, fragments, case)
            assert not fallback and ids == [fact_id] and answer == selected[0].content, (case.case_id, question, answer)
        assert all(entry_for_name(name) for name in case.acceptable_exams)
        question = case.facts[-1].disclosure_triggers[0] + "怎么样"
        selected = classify_turn(state, question, case.facts)[0]
        assert [f.fact_id for f in selected] == ["f_followup"]
        urgent = (case.subspecialty_code or case.department_code) in URGENT
        for i, choice in enumerate(["defer", "assess"]):
            result = machine.apply(state, f"act-{i}", ActionKind.EXECUTE_TREATMENT,
                                   {"treatment_id": choice, "confirm_execution": True})
            assert result.event.rule_id == ("deferred" if i == 0 else "rescue" if urgent else "assessment")
        assert state.clinical_state.value == ("deteriorating" if urgent else "initial")
        closed = store.new_session(case, "demo-revision")
        repo.create(closed)
        event = machine.apply(closed, "dismiss", ActionKind.EXECUTE_TREATMENT,
                              {"treatment_id": "dismiss", "confirm_execution": True}).event
        assert event.rule_id == "premature_closure"
        if urgent:
            for ordered in (False, True):
                state = store.new_session(case, "demo-revision")
                repo.create(state)
                if ordered:
                    machine.apply(state, "order", ActionKind.ORDER_EXAM, {"exam_id": "ex_focus", "instant": True})
                assert not machine.apply(state, "before", ActionKind.WAIT, {"minutes": 29}).event.rule_id
                event = machine.apply(state, "due", ActionKind.WAIT, {"minutes": 1}).event
                assert event.rule_id == ("late_after_exam" if ordered else "late")


def test_all_reports_and_adjuncts():
    from app.exam_catalog import RELATED, case_exam_for, practice_report
    from app.models import ExamState, OrderInstance
    from app.student_views import _order_classification, report_rows
    store = CaseStore(ROOT / "cases", extended=True)
    for row in store.list_public():
        case = store.get_by_public_id(row["public_id"])
        for entry in CATALOG:
            exam = case_exam_for(case, entry)
            value = exam.result if exam else practice_report(case, entry)
            assert value and value != GENERIC_RESULT, (case.case_id, entry.name)
            if exam:
                assert entry.name not in RELATED.get(case.case_id, {})
            order = OrderInstance(exam_id=exam.exam_id if exam else entry.catalog_id, state=ExamState.READY,
                                  result=value, ordered_sim_time=0, sample_sim_time=0, return_sim_time=0)
            rows = report_rows(case, order)
            assert rows and all(row["value"] for row in rows)
            if any(row.get("flag") in {"高", "低"} for row in rows):
                assert _order_classification(case, order, instant=True) != "normal"


def test_decline_snapshot_and_late_correction(tmp_path):
    store = CaseStore(ROOT / "cases", extended=True)
    repo = SessionRepository(tmp_path / "course.db")
    machine = StateMachine(store, repo)
    case = store.get("SP-0405", 3)
    for late in (False, True):
        state = store.new_session(case, "demo-course")
        repo.create(state)
        if late:
            machine.apply(state, "delay", ActionKind.WAIT, {"minutes": 30})
        machine.apply(state, "oxygen", ActionKind.ORDER_EXAM,
                      {"exam_id": entry_for_name("血氧饱和度").catalog_id, "instant": True})
        machine.apply(state, "care", ActionKind.EXECUTE_TREATMENT,
                      {"treatment_id": "assess", "confirm_execution": True})
        machine.apply(state, "seal", ActionKind.SEAL, {})
        saved = repo.get(state.session_id, state.owner_id)
        assert ("88%" if late else "98%") in saved.orders[0].result
        care = next(i for i in saved.score_snapshot.items if i.item_id == "assess")
        assert care.score == (1 if late else 2)
        assert len(care.evidence_event_ids) == (2 if late else 1)


def test_all_acute_observations_and_recovery(tmp_path):
    import pytest
    from app.exam_catalog import AFTER_DECLINE, AFTER_RESCUE
    from app.specialty_cases import URGENT

    store = CaseStore(ROOT / "cases", extended=True)
    repo = SessionRepository(tmp_path / "acute.db")
    machine = StateMachine(store, repo)
    assert set(AFTER_DECLINE) == set(AFTER_RESCUE) == {"SP-" + code.replace(".", "") for code in URGENT}
    for key, changed in AFTER_DECLINE.items():
        case = store.get(key, 3)
        assert changed.keys() == AFTER_RESCUE[key].keys()
        for name, abnormal in changed.items():
            state = store.new_session(case, "demo-course")
            repo.create(state)
            order = {"exam_id": entry_for_name(name).catalog_id, "instant": True}

            def execute(choice):
                machine.apply(state, choice, ActionKind.EXECUTE_TREATMENT,
                              {"treatment_id": choice, "confirm_execution": True})

            machine.apply(state, "first", ActionKind.ORDER_EXAM, order)
            first = state.orders[0].result
            assert first != abnormal
            machine.apply(state, "wait", ActionKind.WAIT, {"minutes": 30})
            assert project_state(state, case)["orders"][0]["can_repeat"]
            machine.apply(state, "second", ActionKind.ORDER_EXAM, order)
            machine.apply(state, "second", ActionKind.ORDER_EXAM, order)
            with pytest.raises(ValueError, match="already ordered"):
                machine.apply(state, "duplicate", ActionKind.ORDER_EXAM, order)
            execute("consult")
            with pytest.raises(ValueError, match="复查"):
                execute("reassess")
            machine.apply(state, "third", ActionKind.ORDER_EXAM, order)
            execute("reassess")
            machine.apply(state, "seal", ActionKind.SEAL, {})
            saved = repo.get(state.session_id, state.owner_id)
            assert saved.clinical_state.value == "stabilized"
            assert [o.result for o in saved.orders] == [first, abnormal, AFTER_RESCUE[key][name]]
            assert [e.result["practice_report"] for e in saved.events if e.action == ActionKind.ORDER_EXAM] == [
                first, abnormal, AFTER_RESCUE[key][name]]
            assert next(i for i in saved.score_snapshot.items if i.item_id == "assess").score == 1


def test_specialty_alternative_and_wrong_disposition(tmp_path):
    from app.disclosure import classify_turn
    from app.specialty_cases import IMPACT
    from app.scoring import score_session
    store = CaseStore(ROOT / "cases", extended=True)
    repo = SessionRepository(tmp_path / "decisions.db")
    machine = StateMachine(store, repo)
    assert len(set(IMPACT.values())) == 132
    for code, impact in IMPACT.items():
        case = store.get("SP-" + code.replace(".", ""), 3)
        assert case.version == 3
        state = store.new_session(case, "demo-check")
        repo.create(state)
        facts, _ = classify_turn(state, "影响日常生活吗", case.facts)
        assert [f.content for f in facts] == [impact + "。"]
        for n, choice in enumerate(["consult", "symptom_only", "assess"]):
            machine.apply(state, choice, ActionKind.EXECUTE_TREATMENT,
                          {"treatment_id": choice, "confirm_execution": True})
            if n < 2:
                score = next(i for i in score_session(state, case).items if i.item_id == "assess")
                assert score.score == (2 if n == 0 else 0)
            if n == 1:
                assert state.events[-1].rule_id == "unsafe_discharge"
        machine.apply(state, "seal", ActionKind.SEAL, {})
        assert next(i for i in state.score_snapshot.items if i.item_id == "assess").score == 1


def test_report_context_and_units():
    from app.exam_catalog import practice_report
    from app.models import ExamState, OrderInstance
    from app.student_views import report_rows
    store = CaseStore(ROOT / "cases", extended=True)
    child = store.get("SP-0703")
    assert "3.2" in practice_report(child, entry_for_name("电解质"))
    for key, name, flags in [("SP-1603", "肝功能", ["高"] * 3),
                             ("SP-01", "血气分析", ["范围内"] * 4),
                             ("SP-0703", "电解质", [None, None])]:
        case = store.get(key)
        entry = entry_for_name(name)
        order = OrderInstance(exam_id=entry.catalog_id, ordered_sim_time=0, sample_sim_time=0, return_sim_time=0,
                              state=ExamState.READY, result=practice_report(case, entry))
        assert [r.get("flag") for r in report_rows(case, order)] == flags


def test_consecutive_followups_and_history_switch():
    from app.adapters import authorized_answer_or_fallback, render_selected_answer
    from app.disclosure import classify_turn
    from app.models import Event

    store = CaseStore(ROOT / "cases", extended=True)
    turns = [("哪里不舒服", "f_cc"), ("然后呢", "f_followup"), ("还有呢", "f_impact"),
             ("以前身体怎么样", "f_past"), ("在吃啥药", "f_meds"), ("药物过敏吗", "f_allergy"),
             ("家族史", "f_family"), ("最怕什么", "f_concern")]
    for case in store._cases.values():
        if case.version != 3 or not case.case_id.startswith("SP-"):
            continue
        state = store.new_session(case, "demo-dialogue")
        for seq, (question, target) in enumerate(turns, start=1):
            facts = classify_turn(state, question, case.facts)[0]
            ids = [fact.fact_id for fact in facts]
            assert ids == [target], (case.case_id, question)
            fragments, text = render_selected_answer(facts, ids, question)
            answer, actual, fallback = authorized_answer_or_fallback(text, fragments, case)
            assert not fallback and actual == ids and answer == facts[0].content, (case.case_id, question)
            state.events.append(Event(request_id=str(seq), seq=seq, actor="student", action=ActionKind.ASK,
                                      payload={"matched_fact_ids": actual}, result={"answer": answer},
                                      sim_time=0, state_before={}, state_after={}))
