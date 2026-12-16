import pytest
from app import main
from app.case_authoring import check_case
from app.case_store import CaseStore
from app.clinical_practice import CONTEXT
from app.department_config import save_department_config
from app.exam_catalog import CATALOG, AFTER_RESCUE, entry_for_name, practice_report
from app.models import ActionKind as A
from app.scoring import score_session
from app.state_machine import StateMachine
from app.storage import SessionRepository
from app.student_views import safe_options, project_state
from test_cases_config import Api, ROOT


@pytest.fixture(scope="module")
def store():
    return CaseStore(ROOT / "cases", extended=True)


def test_levels_and_orders(store):
    first = set()
    values = set()
    assert len(CONTEXT) == 132
    for key in CONTEXT:
        base, hard = (store.get("SP-"+key, v) for v in (5, 4))
        assert base.hidden_diagnosis == hard.hidden_diagnosis
        assert base.chief_complaint != hard.chief_complaint
        assert len(hard.rubric) > len(base.rubric)
        for case in (base, hard):
            assert not [i for i in check_case(case) if i.level == "error"]
            assert len(case.facts) >= 15
            assert len(set(d.label for d in case.differential_options)) >= 2
            choices = safe_options(case, "session-1")
            assert choices == safe_options(case, "session-1")
            first.add(choices["treatments"][0]["treatment_id"])
            values.add(practice_report(case, entry_for_name("电解质")))
    assert len(first) >= 5 and len(values) > 80


def test_production_practice(tmp_path, monkeypatch):
    api = Api(tmp_path, monkeypatch, env="production")
    from app.accounts import AccountStore
    from test_accounts import PASSWORD, login
    accounts = AccountStore(tmp_path / "accounts.db")
    monkeypatch.setattr(main, "ACCOUNTS", accounts)
    accounts.create("alice", PASSWORD, "student", "student")
    api.headers, student = login(api)
    library = CaseStore(ROOT / "cases", tmp_path / "teacher_cases", extended=True)
    monkeypatch.setattr(main, "CASE_STORE", library)
    monkeypatch.delenv("APP_SYNTHETIC_PRACTICE", raising=False)
    save_department_config(tmp_path/"department-catalog.json", {"04"}, {"04.05"}, "test")
    def listed():
        return api.client.get("/api/cases", headers=api.headers).raise_for_status().json()
    assert not listed()
    monkeypatch.setenv("APP_SYNTHETIC_PRACTICE", "1")
    assert [r["public_id"] for r in listed()] == ["SIM-0405"]
    assert listed()[0]["advanced"]
    for version in (4, 5):
        sid = api.start("SIM-0405" + ("&advanced=true" if version == 4 else ""))
        assert api.repository.get(sid, student["id"]).case_version == version
    assert not library.list_public(False)
    for key in ("CASE-001", "SIM-0404"):
        assert api.client.post("/api/sessions?case_id="+key, headers=api.headers).status_code in (404,409)


def test_shotgun_and_order_of_evidence(store, tmp_path):
    repo = SessionRepository(tmp_path/"score.db")
    machine = StateMachine(store, repo)
    case = store.get("SP-0405")
    target = entry_for_name(case.exams[0].standard_name)
    for entries, expected in [([], 0), ([target], 3), (CATALOG, 0)]:
        state = store.new_session(case, "demo-test")
        repo.create(state)
        for entry in entries:
            machine.apply(state, entry.catalog_id, A.ORDER_EXAM, dict(exam_id=entry.catalog_id, instant=True))
        machine.apply(state, "care", A.EXECUTE_TREATMENT, dict(treatment_id="assess",confirm_execution=True))
        score = score_session(state, case)
        print(len(entries), state.sim_time_minutes, score.total_score)
        assert score.total_score == expected
        assert state.sim_time_minutes >= len(entries)
        if not entries:
            machine.apply(state, "wait", A.WAIT, {"minutes":180})
            assert state.events[-1].rule_id == "late"


def test_custom_and_alternative(tmp_path, store):
    repo = SessionRepository(tmp_path/"manual.db")
    machine = StateMachine(store, repo)
    case = store.get("SP-0405")
    state = store.new_session(case, "demo-test")
    repo.create(state)
    plan = dict(treatment_id="propose", confirm_execution=True)
    with pytest.raises(ValueError, match="自拟"):
        machine.apply(state, "invalid", A.EXECUTE_TREATMENT, plan)
    machine.apply(state, "exam", A.ORDER_EXAM, dict(exam_id="ex_focus", instant=True))
    machine.apply(state, "ddx", A.SUBMIT_DIFFERENTIAL, dict(candidates=[
        dict(candidate_id="contrast", opposing_evidence=[case.exams[0].result],
             evidence_event_ids=[state.events[0].event_id])]))
    machine.apply(state, "tx", A.EXECUTE_TREATMENT, dict(plan, parameters={"rationale":"结合影像请专科协助评估，复查血氧"}))
    machine.apply(state, "seal", A.SEAL, {})
    saved = repo.get(state.session_id, state.owner_id)
    from app.integration.tools import _event_digest
    assert _event_digest(saved.events[2], case)["rationale"] == project_state(saved, case)["submissions"]["treatment"]["parameters"]["rationale"]
    assert saved.score_snapshot.status == "needs_review"
    assert "复查血氧" in project_state(saved, case)["submissions"]["treatment"]["parameters"]["rationale"]
    for item in saved.score_snapshot.items:
        if item.item_id in {"assess", "alternative"}:
            assert item.evidence_event_ids and "教师" in item.reason and item.score == 0


def test_delay_rescue(store, tmp_path):
    repo = SessionRepository(tmp_path/"rescue.db")
    machine = StateMachine(store, repo)
    for key, samples in AFTER_RESCUE.items():
        for v in (4,5):
            case = store.get(key, v)
            state = store.new_session(case, "demo-test")
            repo.create(state)
            def tx(name):
                machine.apply(state, name, A.EXECUTE_TREATMENT, dict(treatment_id=name,confirm_execution=True))
            tx("assess")
            machine.apply(state, "wait", A.WAIT, {"minutes":180})
            assert state.clinical_state.value == "deteriorating"
            tx("consult")
            name = next(iter(samples))
            machine.apply(state, "sample", A.ORDER_EXAM, dict(exam_id=entry_for_name(name).catalog_id, instant=True))
            assert state.orders[-1].result == samples[name]
            from app.integration.tools import _event_digest
            report = _event_digest(state.events[-1], case)
            assert report["exam_results"] == [{"name":name, "result":samples[name]}]
            tx("reassess")
            assert state.clinical_state.value == "stabilized"
            tx("dismiss")
            assert state.clinical_state.value == "deteriorating"
            machine.apply(state, "restart", A.EXECUTE_TREATMENT, dict(treatment_id="consult", confirm_execution=True))
            with pytest.raises(ValueError, match="复查"):
                machine.apply(state, "stale", A.EXECUTE_TREATMENT, dict(treatment_id="reassess", confirm_execution=True))
            machine.apply(state, "fresh", A.ORDER_EXAM, dict(exam_id=entry_for_name(name).catalog_id, instant=True))
            machine.apply(state, "repeat", A.EXECUTE_TREATMENT, dict(treatment_id="reassess", confirm_execution=True))
            assert state.clinical_state.value == "stabilized"


def test_followup_chain_and_replay(store, tmp_path):
    repo = SessionRepository(tmp_path / "followup.db")
    machine = StateMachine(store, repo)
    checked = 0
    for code in CONTEXT:
        case = store.get("SP-" + code)
        if any(rule.rule_id == "rescue" for rule in case.rules):
            continue
        checked += 1
        state = store.new_session(case, "demo-test")
        repo.create(state)
        assess = dict(treatment_id="assess", confirm_execution=True)
        machine.apply(state, "early", A.EXECUTE_TREATMENT, assess)
        target = entry_for_name(case.exams[0].standard_name)
        machine.apply(state, "order", A.ORDER_EXAM, dict(exam_id=target.catalog_id, instant=True))
        machine.apply(state, "stop", A.EXECUTE_TREATMENT, dict(treatment_id="dismiss", confirm_execution=True))
        machine.apply(state, "correct", A.EXECUTE_TREATMENT, assess)
        machine.apply(state, "observe", A.WAIT, {"minutes": 10})
        machine.apply(state, "observe", A.WAIT, {"minutes": 10})
        saved = repo.get(state.session_id, "demo-test")
        assert [e.result["followup_stage"] for e in saved.events if "followup_stage" in e.result] == [
            "awaiting_result", "review_due", "incomplete", "corrected", "observing"]
        assert "随访观察" in project_state(saved, case)["latest_updates"][-1]
        assert saved.clinical_state.value == "initial"
    assert checked == 114


def test_linked_reports_and_exceptions(store):
    from app.clinical_practice import observations
    for code in CONTEXT:
        case = store.get("SP-" + code)
        for entry in CATALOG:
            result = practice_report(case, entry)
            assert result and result == practice_report(case, entry)
    case = store.get("SP-0405")
    assert "98%" in observations(case, "血氧饱和度")
    assert "95 mmHg" in observations(case, "血气分析")
    assert "降低" in practice_report(case, entry_for_name("血气分析"), declining=True)
    assert "72 mmHg" in practice_report(case, entry_for_name("血气分析"), rescued=True)
    for key in ("SP-0502", "SP-0503", "SP-0602"):
        assert observations(store.get(key), "血常规") is None
    assert observations(case.model_copy(update={"target_population": "8岁女"}), "血气分析") is None


def test_specialty_mcp_binding(tmp_path, monkeypatch):
    from app.integration.config import IntegrationSettings
    from app.integration.turns import PATIENT
    from app.mcp_server import build_service
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("INTEGRATION_DB_PATH", str(tmp_path / "integration.db"))
    service = build_service(IntegrationSettings.from_env())
    for version in (4, 5):
        case = service.cases.get("SP-0405", version)
        state = service.cases.new_session(case, "demo-test")
        service.repository.create(state)
        turn, handle = service.turns.issue(kind=PATIENT, owner_id="demo-test", session_id=state.session_id,
            case_id=case.case_id, case_version=version, request_id="ask", state_version=state.state_version,
            question="哪里不舒服", candidate_fact_ids=["f_cc"])
        result = service.get_turn_context(handle)
        assert result["candidates"] == [{"fact_id": "f_cc", "content": next(
            f.content for f in case.facts if f.fact_id == "f_cc")}]
        assert service.submit_fact_selection(handle, ["f_cc"])["ok"]
        assert service.turns.get(turn.turn_id).submission


def test_demeanor_tracks_conversation_without_changing_facts(tmp_path, monkeypatch):
    store = CaseStore(ROOT / "cases", tmp_path / "teacher_cases", extended=True)
    api = Api(tmp_path, monkeypatch)
    monkeypatch.setattr(main, "CASE_STORE", store)
    monkeypatch.setattr(main, "MACHINE", StateMachine(store, api.repository))
    save_department_config(tmp_path / "department-catalog.json", {"04"}, {"04.05"}, "test")
    sid = api.start("SIM-0405")
    def ask(session_id, question):
        api.ask(session_id, question)
        return api.repository.get(session_id, "demo-cfg").events[-1].result
    first = ask(sid, "哪里不舒服")
    again = ask(sid, "哪里不舒服")
    assert again["demeanor"] == "略有疑惑"
    assert again["fact_ids"] == first["fact_ids"]
    assert ask(sid, "快点说，以前得过什么病")["demeanor"] == "回答迟疑"
    assert ask(sid, "我理解，慢慢说，有过敏史吗")["demeanor"] == "语气缓和"
    assert ask(sid, "吃什么药")["demeanor"] == "语气缓和"
    assert ask(api.start("SIM-0405"), "哪里不舒服")["demeanor"] == first["demeanor"]
