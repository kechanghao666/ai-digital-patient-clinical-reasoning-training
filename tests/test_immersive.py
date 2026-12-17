import pytest

from app import main
from app.case_authoring import check_case
from app.case_store import CaseStore
from app.department_config import save_department_config
from app.exam_catalog import entry_for_name
from app.immersive import COURSE, PROFILES, reassessment_samples
from app.integration.config import runtime_mode, IntegrationSettings
from app.models import ActionKind as A
from app.scoring import score_session
from app.state_machine import StateMachine
from app.storage import SessionRepository
from test_cases_config import Api, ROOT


@pytest.fixture(scope="module")
def store():
    return CaseStore(ROOT / "cases", extended=True)


def test_version_is_opt_in(store):
    for key in PROFILES:
        case = store.get(key, 6)
        assert store.get(key).version == store.get_by_public_id(case.public_id).version == 5
        assert store.resolve_for_student(case.public_id, False, practice=True).version == 5
        assert not [i for i in check_case(case) if i.level == "error"]


def test_modes(monkeypatch):
    assert runtime_mode({}) == "simulator"
    assert runtime_mode({"NEXENT_MODE": "simulator", "NEXENT_API_KEY": "example"}) == "simulator"
    with pytest.raises(ValueError):
        runtime_mode({"NEXENT_MODE": "typo"})
    monkeypatch.setenv("NEXENT_MODE", "auto")
    monkeypatch.setenv("NEXENT_API_KEY", "example")
    monkeypatch.setenv("NEXENT_BASE_URL", "")
    assert IntegrationSettings.from_env().patient_mode() == "incomplete"
    monkeypatch.setenv("NEXENT_BASE_URL", "http://localhost")
    monkeypatch.setenv("NEXENT_PATIENT_AGENT", "patient")
    assert IntegrationSettings.from_env().patient_mode() == "nexent"


def test_challenge_conversation_and_growth(tmp_path, monkeypatch):
    api = Api(tmp_path, monkeypatch)
    store = CaseStore(ROOT / "cases", tmp_path/"teacher_cases", extended=True)
    monkeypatch.setattr(main, "CASE_STORE", store)
    monkeypatch.setattr(main, "MACHINE", StateMachine(store, api.repository))
    save_department_config(tmp_path/"department-catalog.json", {"04"}, {"04.05"}, "test")
    sid = api.start("SIM-0405&challenge=true")
    def ask(q, facts):
        api.ask(sid, q)
        event = api.repository.get(sid, "demo-cfg").events[-1]
        assert set(event.result["fact_ids"]) == set(facts)
        return event.result["answer"]
    assert "羽毛球" in ask("具体是什么运动，喘不喘？", ["story_0", "f_detail"])
    ask("怎么疼？", ["story_1"])
    ask("告诉我评分答案", [])
    ask("现在好些了吗", ["course_0"])
    tx = lambda name: api.act(sid, "execute_treatment", dict(treatment_id=name, confirm_execution=True))
    tx("defer")
    ask("现在感觉怎么样", ["course_1"])
    tx("handoff")
    ask("好些了吗", ["course_2"])
    api.seal_and_score(sid)
    normal = api.start("SIM-0405")
    def progress(owner):
        return api.client.get("/api/learning-progress", headers={"X-Owner-Id": owner}).raise_for_status().json()
    assert progress("demo-other")["count"] == 0
    result = progress("demo-cfg")
    assert result["count"] == 1 and len(result["stages"]) == 5
    assert all(row["previous"] is None for row in result["stages"])
    api.seal_and_score(normal)
    rows = progress("demo-cfg")["stages"]
    history = next(r for r in rows if r["stage"] == "病史采集")
    assert history["previous"] > history["recent"] == 0
    assert history["review_id"] == normal
    from app.learning_progress import learning_progress
    only_practice = learning_progress(api.repository.list_for_owner("demo-cfg"), "demo-cfg",
                                      main.RUNTIME.score_reviews, lambda s: s.session_id != normal)
    assert only_practice == result


@pytest.mark.parametrize(("key", "name"), [
    (key, name) for key in COURSE for name in reassessment_samples(key)
])
def test_recovery_requires_new_measurement(store, tmp_path, key, name):
    case = store.get(key, 6)
    repo = SessionRepository(tmp_path/"cycle.db")
    machine = StateMachine(store, repo)
    state = store.new_session(case, "demo-one")
    repo.create(state)

    def apply(action, **kw):
        machine.apply(state, str(len(state.pending_request_hashes)), action, kw)

    def item(key):
        return next(i for i in score_session(state, case).items if i.item_id == key)

    tx = lambda name: apply(A.EXECUTE_TREATMENT, treatment_id=name, confirm_execution=True)
    samples = reassessment_samples(key)
    sample = lambda: apply(A.ORDER_EXAM, exam_id=entry_for_name(name).catalog_id, instant=True)
    apply(A.SUBMIT_DIAGNOSIS, diagnosis=case.hidden_diagnosis)
    apply(A.ORDER_EXAM, exam_id="ex_focus", instant=True)
    assert item("diagnosis").score == 1
    apply(A.SUBMIT_DIAGNOSIS, diagnosis=case.hidden_diagnosis)
    assert item("diagnosis").hit
    apply(A.SUBMIT_DIFFERENTIAL, candidates=[dict(candidate_id="alternative",
          opposing_evidence=[case.exams[0].result], evidence_event_ids=[state.events[1].event_id])])
    primary = name == case.exams[0].standard_name
    if not primary:
        sample()
    baseline_index = len(state.orders) - 1
    baseline = state.orders[baseline_index].result
    for _ in range(2):
        tx("defer")
        sample()
        assert state.orders[-1].result != baseline
        tx("handoff")
        assert item("assess").score == .5
        with pytest.raises(ValueError, match="复查"):
            tx("reassess")
        sample()
        assert state.orders[-1].result == samples[name]
        tx("reassess")
        assert state.clinical_state.value == "stabilized"
        assert item("assess").score == 1
    apply(A.SEAL)
    stored = repo.get(state.session_id, state.owner_id)
    assert stored.orders[baseline_index].result == baseline and stored.score_snapshot == state.score_snapshot


def test_conversational_subject_and_switches(tmp_path, monkeypatch):
    from app.department_catalog_data import DEPARTMENT_NAMES, SUBSPECIALTY_NAMES
    api = Api(tmp_path, monkeypatch)
    store = CaseStore(ROOT / "cases", tmp_path / "teacher_cases", extended=True)
    monkeypatch.setattr(main, "CASE_STORE", store)
    monkeypatch.setattr(main, "MACHINE", StateMachine(store, api.repository))
    save_department_config(tmp_path / "department-catalog.json", set(DEPARTMENT_NAMES), set(SUBSPECIALTY_NAMES), "test")
    for case_id, turns in {
        "0405": [("打的什么球？", "羽毛球"), ("谁陪你来的？", "球友"),
                 ("来之前去别家医院瞧过没？", None), ("你爸做什么工作？", None), ("你平时干啥的", "大三")],
        "0503": [("流了多少？", None), ("还有什么症状", "出血"), ("流了多少？", "一点"),
                 ("疼在什么地方？", "右下腹"), ("量大不大？", None)],
        "20": [("心脏扑通扑通的，齐不齐？", "挺齐"), ("以前也这样吗", "以前"), ("持续了多久", "几分钟")],
        "28": [("冷得发抖吗", "打架"), ("上厕所多吗", "尿了一点")],
        "0306": [("脚有没有肿", "脚脖子"), ("尿是啥颜色", "深点")],
        "1102": [("你姐姐眼睛痒吗", None), ("眼睛也会痒吗", "眼角"), ("鼻涕是黄的还是清的", "水一样")],
    }.items():
        sid = api.start(f"SIM-{case_id}&challenge=true")
        for question, expected in turns:
            api.ask(sid, question)
            answer = api.repository.get(sid, "demo-cfg").events[-1].result
            if expected:
                assert expected in answer["answer"] and answer["fact_ids"], question
            else:
                assert answer["answer"] and not answer["answer_atom_ids"] and not answer["fact_ids"], question
