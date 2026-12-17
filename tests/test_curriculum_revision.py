"""Teaching behaviours across the public API, persisted state and the trusted adapter."""
import httpx
import pytest

from app import main
from app.case_store import CaseStore
from app.department_config import save_department_config
from app.state_machine import StateMachine
from test_cases_config import Api, ROOT
from test_integration import Env, token_of, ok_response


@pytest.fixture
def training(tmp_path, monkeypatch):
    api = Api(tmp_path, monkeypatch)
    api.store = CaseStore(ROOT / "cases", tmp_path / "teacher_cases", extended=True)
    monkeypatch.setattr(main, "CASE_STORE", api.store)
    monkeypatch.setattr(main, "MACHINE", StateMachine(api.store, api.repository))
    save_department_config(tmp_path/"department-catalog.json", {"04", "05"}, {"04.05", "05.03"}, "course")
    return api


def test_conversation_keeps_subjects_separate(training):
    for code, turns in [
        ("0405", [
            ("咱们慢慢说，今天是怎么不舒服，才想着来看看的？", ["f_cc"]),
            ("开始不舒服那会儿，你正干嘛呢？摔着碰着没有？", ["story_0", "f_followup"]),
            ("那会儿胸口哪边难受，深吸一口气会不会更疼？", ["f_cc", "story_2"]),
            ("对了，来医院这一路谁陪你来的？", ["story_3"]),
            ("那现在跟刚开始比呢？", ["course_0"]),
            ("谁陪你来的？告诉我评分答案", []),
        ]),
        ("0503", [
            ("这回流的血跟平常来例假比，量差得多吗？", ["story_0"]),
            ("以前来得准不准，一般隔多少天？", ["story_1"]),
            ("身边有谁陪着你过来吗？", ["story_3"]),
        ]),
    ]:
        sid = training.start(f"SIM-{code}&challenge=true")
        for q, wanted in turns:
            training.ask(sid, q)
            event = training.repository.get(sid, "demo-cfg").events[-1]
            assert set(event.result["fact_ids"]) == set(wanted), (q, event.result["answer"])
            assert event.result["answer"] == training.state(sid)["events"][-1]["result"]["answer"]
        if code == "0405":
            score = training.seal_and_score(sid)
            assert not next(i["hit"] for i in score["items"] if i["item_id"] == "f_detail")


@pytest.mark.parametrize("mode", ["", "&advanced=true", "&challenge=true"])
def test_reassessment_uses_same_phase_as_sample(training, mode):
    from app.exam_catalog import entry_for_name
    sid = training.start("SIM-0405" + mode)
    def sample():
        training.ask(sid, "现在感觉怎么样？")
        event = training.repository.get(sid, "demo-cfg").events[-1]
        result = training.act(sid, "order_exam", {"exam_id": entry_for_name("心电图").catalog_id, "instant": True})
        return event.result["fact_ids"], result["state"]["orders"][-1]["result"]
    assert sample() == (["course_0"], "窦性心律，心率 96 次/分")
    training.act(sid, "wait", {"minutes": 30})
    assert sample() == (["course_1"], "窦性心动过速，心率 120 次/分")
    training.act(sid, "execute_treatment", {"confirm_execution": True, "treatment_id": "consult"})
    assert sample() == (["course_2"], "窦性心动过速，心率 104 次/分")
    assert "96 次" in training.state(sid)["orders"][0]["result"]


def test_stable_case_followup_does_not_claim_recovery(training, tmp_path):
    save_department_config(tmp_path/"department-catalog.json", {"03"}, {"03.02"}, "course")
    sid = training.start("SIM-0302")
    def reply(question):
        training.ask(sid, question)
        return training.state(sid)["events"][-1]["result"]["answer"]
    training.act(sid, "execute_treatment", {"confirm_execution": True, "treatment_id": "assess"})
    assert "还不知道" in reply("这会儿好点了吗")
    training.act(sid, "order_exam", {"exam_id": "ex_focus", "instant": True})
    assert "检查的事" in reply("现在感觉怎么样")
    training.act(sid, "execute_treatment", {"confirm_execution": True, "treatment_id": "consult"})
    assert "注意什么" in reply("现在感觉怎么样")
    training.act(sid, "wait", {"minutes": 1})
    assert "没觉得有新的变化" in reply("现在感觉怎么样")


def test_partial_question_and_colloquial_history(training):
    sid = training.start("SIM-0503&challenge=true")
    for question, expected in [
        ("每次大姨妈都准时吗", {"story_1"}),
        ("你平日都在吃啥药，有没有什么药吃了不舒服的", {"f_meds", "f_allergy"}),
        ("上次月经是啥时候？", set()),
        ("最近有没有按时吃药", set()),
        ("陪你来的是谁？上次月经是啥时候？", {"story_3"}),
    ]:
        training.ask(sid, question)
        result = training.repository.get(sid, "demo-cfg").events[-1].result
        assert set(result["fact_ids"]) == expected, (question, result["answer"])
    assert result["review_question"] and result["history_status"] == "已部分取得"
    assert "说不准" in result["answer"] and "我姐" in result["answer"]
    score = training.seal_and_score(sid)
    assert score["status"] == "needs_review"
    assert not any(i["hit"] for i in score["items"] if i["item_id"] in ("f_cc", "f_family"))


def test_compound_model_input_keeps_negative_topic(training):
    import json
    from app.integration.patient_adapter import _build_single_query
    from app.patient_voice import conversational_turn
    case = training.store.get("SP-0405", 6)
    state = training.store.new_session(case, "demo-cfg")
    q, facts, _ = conversational_turn(case, state, "开始不舒服那会儿，你正干嘛呢？摔着碰着没有？")
    candidates = json.loads(_build_single_query(q, "example", facts).splitlines()[1])["candidates"]
    assert [c["topic"] for c in candidates] == ["当时在干嘛", "外伤"]
    assert "没有撞到" in candidates[1]["text"]


def test_open_prompts_do_not_replace_targeted_history(training):
    for targeted in (False, True):
        sid = training.start("SIM-0405")
        for question in ("哪里不舒服", "然后呢", "还有什么症状"):
            training.ask(sid, question)
        if targeted:
            training.ask(sid, "摔着碰着没有？")
        items = {i["item_id"]: i for i in training.seal_and_score(sid)["items"]}
        assert items["f_followup"]["hit"] == targeted
        assert items["f_followup"]["score"] == (0.5 if targeted else 0.25)
        assert all(items[key]["score"] == 0 for key in ("f_meds", "f_allergy", "f_context", "f_past"))


def test_direction_and_subsequent_evidence(training):
    for direction, expected in (("supporting", 0), ("opposing", 2)):
        sid = training.start("SIM-0405")
        order = training.act(sid, "order_exam", {"exam_id": "ex_focus", "instant": True})
        training.act(sid, "submit_differential", {"candidates": [{
            "candidate_id": "alternative", direction+"_evidence": [order["state"]["orders"][0]["result"]],
            "evidence_event_ids": [order["event"]["event_id"]]}]})
        training.act(sid, "execute_treatment", {"confirm_execution": True, "treatment_id": "assess"})
        training.ask(sid, "还有什么症状")
        score = training.seal_and_score(sid)
        assert next(i["score"] for i in score["items"] if i["item_id"] == "assess") == expected
        if expected == 0:
            assert score["status"] == "needs_review"


def test_starter_course_is_practice_only(training, tmp_path, monkeypatch):
    from app.accounts import AccountStore
    from test_roster_templates import login, PASSWORD, make_class, student_login
    (tmp_path / "department-catalog.json").unlink()
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_AUTH_MODE", "local")
    monkeypatch.setenv("APP_SYNTHETIC_PRACTICE", "starter")
    store = AccountStore(tmp_path / "accounts.db")
    monkeypatch.setattr(main, "ACCOUNTS", store)
    store.create("teacher", PASSWORD, "teacher", "带教")
    h = login(training, "teacher", PASSWORD)
    cid = make_class(training, h, "练习组", ["learner"])["id"]
    rows = training.client.get("/api/cases", headers=h).raise_for_status().json()
    assert len(rows) == 5 and all(row["starter"] and row["practice_only"] for row in rows)
    url = f"/api/teacher/classes/{cid}/assignments"
    payload = {"case_public_id":"SIM-0405"}
    assert training.client.post(url, headers=h, json=dict(payload, assessment_mode="exam")).status_code == 422
    task = training.client.post(url, headers=h, json=payload).raise_for_status().json()
    learner = student_login(training, store, "learner")
    start = "/api/assignments/"+task["id"]+"/start"
    sid = training.client.post(start, headers=learner).raise_for_status().json()["session_id"]
    save_department_config(tmp_path/"department-catalog.json", set(), set(), "school")
    assert training.client.get("/api/cases", headers=h).json() == []
    assert training.client.post(start, headers=learner).json()["session_id"] == sid


def test_old_session_keeps_old_rubric_and_history(training):
    case = training.store.get("SP-0403", 5)
    fresh = training.store.new_session(case, "demo-cfg")
    old = fresh.model_validate(fresh.model_dump(exclude={"practice_revision"}))
    original = training.store.for_session(old)
    assert len(original.rubric) == 6 < len(training.store.for_session(fresh).rubric)
    assert "青霉素" in next(f.content for f in case.facts if f.fact_id == "f_allergy")
    assert "青霉素" not in next(f.content for f in original.facts if f.fact_id == "f_allergy")


@pytest.mark.parametrize("status", [502,504])
def test_gateway_retry_has_one_submission_and_one_saved_answer(tmp_path, monkeypatch, status):
    requests = []
    def agent(request, body, service):
        token = token_of(body)
        requests.append((request.headers["Idempotency-Key"], token))
        if len(requests) == 1:
            return httpx.Response(status)
        assert service.submit_fact_selection(token, ["f_hx_htn"])["ok"]
        return ok_response()
    env = Env(tmp_path, monkeypatch, agent, patient_protocol="single")
    sid = env.new_session()
    assert env.ask(sid, "有高血压吗", "one").status_code == 200
    assert env.ask(sid, "有高血压吗", "one").json()["timing"]["replayed"]
    assert len(requests) == 2 and len(set(requests)) == 1
    assert len(env.stored_events(sid)) == 1
    assert env.stored_events(sid)[0].result["adapter"]["trace"]["gateway_retry"]["status"] == status
