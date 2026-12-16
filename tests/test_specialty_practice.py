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
    from app.exam_catalog import case_exam_for, practice_report
    store = CaseStore(ROOT / "cases", extended=True)
    for row in store.list_public():
        case = store.get_by_public_id(row["public_id"])
        for entry in CATALOG:
            exam = case_exam_for(case, entry)
            value = exam.result if exam else practice_report(case, entry)
            assert value and value != GENERIC_RESULT, (case.case_id, entry.name)


def test_decline_snapshot_and_late_correction(tmp_path):
    store = CaseStore(ROOT / "cases", extended=True)
    repo = SessionRepository(tmp_path / "course.db")
    machine = StateMachine(store, repo)
    case = store.get("SP-0405")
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
