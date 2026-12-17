"""Readability, priority and temporal consistency of the synthetic challenge editions."""
import pytest

from app import exam_catalog as catalog
from app.adapters import render_selected_answer
from app.case_authoring import check_case
from app.case_store import CaseStore
from app.immersive import COMPANIONS, CORE, COURSE, LINKED, PROFILES
from app.models import ActionKind as A, ExamState
from app.patient_voice import conversational_turn
from app.state_machine import StateMachine
from app.storage import SessionRepository
from app.student_views import _order_classification, report_rows
from test_cases_config import ROOT


@pytest.fixture(scope="module")
def store():
    return CaseStore(ROOT / "cases", extended=True)


@pytest.mark.parametrize("key", ["SP-0603", "SP-5003", "SP-5009", "SP-0709"])
def test_normal_finding_not_abnormal_because_it_matters(store, tmp_path, key):
    repo = SessionRepository(tmp_path / "normal.db")
    machine = StateMachine(store, repo)
    for version in (4, 5, 6):
        case = store.get(key, version)
        state = store.new_session(case, "demo-normal")
        repo.create(state)
        name = "血酮体或尿酮体" if key == "SP-0709" else case.exams[0].standard_name
        machine.apply(state, "sample", A.ORDER_EXAM, {"exam_id": catalog.entry_for_name(name).catalog_id, "instant": True})
        assert _order_classification(case, state.orders[-1], instant=True) == "normal"


@pytest.mark.parametrize(("key", "name", "values"), [
    ("SP-0709", "快速血糖", ["18.4", "21.6", "16.8"]),
    ("SP-0709", "血酮体或尿酮体", ["0.2", "3.4", "2.8"]),
    ("SP-3003", "电解质", ["2.6", "2.3", "3.1"]),
    ("SP-28", "血乳酸", ["5.8", "6.7", "4.3"]),
])
def test_serial_chemistry_keeps_original_samples(store, tmp_path, key, name, values):
    case = store.get(key, 6)
    repo = SessionRepository(tmp_path / "samples.db")
    machine = StateMachine(store, repo)
    state = store.new_session(case, "demo-samples")
    repo.create(state)
    for i, decision in enumerate((None, "defer", "handoff")):
        if decision:
            machine.apply(state, decision, A.EXECUTE_TREATMENT,
                          {"treatment_id": decision, "confirm_execution": True})
            assert catalog.can_repeat(case, state, state.orders[-1])
        payload = {"exam_id": catalog.entry_for_name(name).catalog_id, "instant": True}
        machine.apply(state, str(i), A.ORDER_EXAM, payload)
        assert not catalog.can_repeat(case, state, state.orders[-1])
    saved = repo.get(state.session_id, state.owner_id)
    assert len(saved.orders) == 3
    for i, order in enumerate(saved.orders):
        assert values[i] in report_rows(case, order)[0]["value"]
        expected = "normal" if name == "血酮体或尿酮体" and not i else "abnormal"
        assert _order_classification(case, order, instant=True) == expected
        if key == "SP-3003":
            assert report_rows(case, order)[0]["flag"] == "低"


def test_disclosure_topics(store):
    for key in [*CORE, *PROFILES]:
        case = store.get(key, 6)
        state = store.new_session(case, "demo")
        for fact in case.facts:
            if fact.fact_id not in {"f_context", "f_followup"} and not fact.fact_id.startswith("story_"):
                continue
            for phrase in fact.disclosure_triggers:
                query, visible, _ = conversational_turn(case, state, phrase + "？")
                fragments, _ = render_selected_answer(visible, [f.fact_id for f in visible], query, set())
                assert [f.fact_id for f in fragments] == [fact.fact_id], (key, phrase)


def test_catalog_projection(store, tmp_path, monkeypatch):
    # Exercise the actual order path on fresh sessions without 10,412 disk commits.
    # The cycle and delay tests separately reload the persisted samples.
    repo = SessionRepository(tmp_path / "catalog.db")
    monkeypatch.setattr(repo, "save", lambda *a, **kw: None)
    machine = StateMachine(store, repo)
    keys = set(CORE) | set(PROFILES)
    assert len(keys) == 137 and len(catalog.CATALOG) == 76
    assert keys <= set(catalog.RELATED) | set(COMPANIONS) | set(LINKED)
    assert set(COURSE) == set(catalog.AFTER_DECLINE) == set(catalog.AFTER_RESCUE)
    for key in keys:
        case = store.get(key, 6)
        assert store.has_challenge(store.get(key))
        assert not [i for i in check_case(case) if i.level == "error"]
        primary = {e.standard_name for e in case.exams}
        if key in COMPANIONS:
            name = COMPANIONS[key][0]
            assert catalog.entry_for_name(name) and name not in primary
        for entry in catalog.CATALOG:
            original = catalog.case_exam_for(case, entry)
            state = store.new_session(case, "demo-sample")
            action = machine.apply(state, "order", A.ORDER_EXAM, {"exam_id": entry.catalog_id, "instant": True})
            order, = state.orders
            result = order.result
            assert result and result != catalog.GENERIC_RESULT, (key, entry.name)
            assert order.state == ExamState.READY and action.response["practice_report"] == result
            if original:
                assert order.exam_id == original.exam_id and result == original.result
            else:
                assert result == catalog.practice_report(case, entry)
            classification = _order_classification(case, order, instant=True)
            assert classification in {"normal", "abnormal", "undeterminable"}
            rows = report_rows(case, order)
            assert rows and all(row["value"] for row in rows)
            if classification == "normal":
                assert not any(r.get("flag") in {"高", "低"} for r in rows), (key, entry.name, result)


@pytest.mark.parametrize("key", CORE)
def test_core_recheck_after_delay(store, tmp_path, key):
    case = store.get(key, 6)
    original = store.get(key)
    assert original.version == CORE[key][0] and case.rubric == original.rubric
    assert all(not f.fact_id.startswith("story_") for f in original.facts)
    repo = SessionRepository(tmp_path / "delay.db")
    state = store.new_session(case, "demo-delay")
    repo.create(state)
    machine = StateMachine(store, repo)

    def act(action, **params):
        machine.apply(state, str(len(state.events)), action, params)

    name = next(iter(LINKED[key]))
    exam_id = catalog.entry_for_name(name).catalog_id
    act(A.ORDER_EXAM, exam_id=exam_id, instant=True)
    initial = state.orders[0].result
    act(A.ORDER_EXAM, exam_id=case.rules[0].delay_anchor_exam, instant=True)
    assert not catalog.can_repeat(case, state, state.orders[0])
    act(A.WAIT, minutes=case.rules[0].delay_minutes)
    assert catalog.can_repeat(case, state, state.orders[0])
    act(A.ORDER_EXAM, exam_id=exam_id, instant=True)
    assert not catalog.can_repeat(case, state, state.orders[-1])
    act(A.SEAL)
    saved = repo.get(state.session_id, state.owner_id)
    assert saved.orders[0].result == initial != saved.orders[-1].result
    assert saved.orders[-1].result == LINKED[key][name][1]


def test_challenge_trusted_tools_with_scripted_northbound(store, tmp_path, monkeypatch):
    """No tenant traffic: run single/compact against a separate tool-side case store."""
    from app import main
    from app.department_catalog_data import DEPARTMENT_NAMES, SUBSPECIALTY_NAMES
    from app.department_config import save_department_config
    from test_integration import Env, FEEDBACK_STAGES, ok_response, token_of

    env = Env(tmp_path, monkeypatch, patient_protocol="single", feedback_protocol="compact")
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    save_department_config(tmp_path / "department-catalog.json", set(DEPARTMENT_NAMES), set(SUBSPECIALTY_NAMES), "demo")
    monkeypatch.setattr(main, "CASE_STORE", store)
    monkeypatch.setattr(main, "MACHINE", StateMachine(store, env.repository))
    env.service.cases = CaseStore(ROOT / "cases", extended=True)

    def patient(_, body, service):
        assert service.submit_fact_selection(token_of(body), ["story_0"])["ok"]
        return ok_response()

    def feedback(_, body, service):
        items = [dict(stage=stage, comment="复核本环节记录。", improvement="补充可核对的依据。")
                 for stage in FEEDBACK_STAGES]
        assert service.submit_feedback(token_of(body), items, True)["accepted_items"] == 5
        return ok_response()

    for key in [*CORE, *PROFILES]:
        case = store.get(key, 6)
        topic = next(f for f in case.facts if f.fact_id == "story_0")
        session = env.client.post("/api/sessions", headers=env.headers,
                                  params={"case_id": case.public_id, "challenge": True}).raise_for_status().json()
        sid = session["session_id"]
        env.agent = patient
        answer = env.ask(sid, topic.disclosure_triggers[0], "ask").raise_for_status().json()
        assert answer["answer"] and env.stored_events(sid)[-1].result["fact_ids"] == ["story_0"]
        env.client.post(f"/api/sessions/{sid}/seal", headers=env.headers, json={"request_id": "seal"}).raise_for_status()
        env.agent = feedback
        url = f"/api/sessions/{sid}/feedback"
        draft = env.client.post(url, headers=env.headers, json={"request_id": "review"}).raise_for_status().json()
        assert draft["items"] == [] and draft == env.client.get(url, headers=env.headers).json()
        assert len(env.runtime.feedback_store.get(sid, "demo-integration")["items"]) == 5
    assert len(env.runs) == 2 * 137
