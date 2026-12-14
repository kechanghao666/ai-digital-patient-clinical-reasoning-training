"""Predeclared synthetic scope checks, separate from the full-fact benchmark."""
import json
from pathlib import Path

import pytest

from app import main
from app.integration.runtime import IntegrationRuntime
from app.patient_answers import fact_fragments
from test_cases_config import Api
from test_integration import settings_for

SPEC = Path(__file__).parents[1] / "evaluation/dialogue_scope_20261214.json"


@pytest.mark.parametrize("case,question,expected", [
    ("CASE-003", "胸口疼不疼", "没有胸痛。"),
    ("CASE-001", "有没有发烧", "没有发烧。"),
    ("CASE-002", "有没有咳嗽", "没有咳嗽。"),
    ("CASE-003", "有没有咳嗽", "没有咳嗽。"),
    ("CASE-004", "有没有拉肚子", "没有拉肚子。"),
    ("CASE-005", "头晕不晕", "没有头晕。"),
])
def test_negative_list_reveals_only_requested_symptom(tmp_path, monkeypatch, case, question, expected):
    api = Api(tmp_path, monkeypatch)
    monkeypatch.setattr(main, "RUNTIME", IntegrationRuntime(settings_for(tmp_path, mode="simulator")))
    sid = api.start(case)
    path = f"/api/sessions/{sid}/ask"
    payload = {"question": question, "request_id": "negative-item-01"}
    for _ in range(2):
        assert api.client.post(path, headers=api.headers, json=payload).json()["answer"] == expected
    events = api.repository.get(sid, "demo-cfg").events
    assert len(events) == 1 and len(events[0].result["answer_atom_ids"]) == 1
    assert not events[0].payload.get("matched_fact_ids")


def test_cross_group_negative_only_completes_after_followup(tmp_path, monkeypatch):
    api = Api(tmp_path, monkeypatch)
    monkeypatch.setattr(main, "RUNTIME", IntegrationRuntime(settings_for(tmp_path, mode="simulator")))
    sid = api.start("CASE-002")
    for i, (question, expected) in enumerate([
        ("有没有心慌胸闷", "没有胸闷，没有心慌。"),
        ("有没有咳嗽头晕", "没有咳嗽，没有头晕。"),
    ]):
        reply = api.client.post(f"/api/sessions/{sid}/ask", headers=api.headers,
                                json={"question": question, "request_id": f"negative-cross-{i}"})
        assert reply.json()["answer"] == expected
        event = api.repository.get(sid, "demo-cfg").events[-1]
        assert ("f_ros" in event.payload.get("matched_fact_ids", [])) == bool(i)


def test_grouped_negative_legacy_and_family_scope():
    from app.patient_answers import atom_keys, select_answer_fragments
    from app.models import Fact
    fact = Fact.model_construct(fact_id="f_neg", field="伴随症状", content="没有头痛头晕", disclosure_triggers=["头痛", "头晕"])
    keys = [f.atom_id for f in fact_fragments(fact)]
    assert keys == ["f_neg#a1.1", "f_neg#a1.2"]
    assert all("f_neg#a1" in atom_keys(key) for key in keys)
    assert not select_answer_fragments("你妈妈有没有头痛？", [fact])
    assert [f.atom_id for f in select_answer_fragments("有没有头痛头晕？", [fact])] == keys


SESSIONS = json.loads(SPEC.read_text(encoding="utf8"))["sessions"]


@pytest.mark.parametrize("scenario", SESSIONS, ids=lambda row: row["case"])
def test_dialogue_scope_and_replay(tmp_path, monkeypatch, scenario):
    api = Api(tmp_path, monkeypatch)
    monkeypatch.setattr(main, "RUNTIME", IntegrationRuntime(settings_for(tmp_path, mode="simulator")))
    mismatches = []
    for attempt in range(3):
        sid = api.start(scenario["case"])
        endpoint = f"/api/sessions/{sid}/ask"
        for i, (question, expected) in enumerate(scenario["turns"], 1):
            payload = {"question": question, "request_id": f"turn-{i}"}
            response = api.client.post(endpoint, headers=api.headers, json=payload)
            assert response.is_success, response.text
            answer = response.json()["answer"]
            replay = api.client.post(endpoint, headers=api.headers, json=payload).json()
            assert replay["timing"]["replayed"] and replay["answer"] == answer
            state = api.repository.get(sid, "demo-cfg")
            assert len(state.events) == i and state.case_version == scenario["version"]
            event = state.events[-1].result
            assert answer and event["answer"] == answer
            case = api.store.get(state.case_id, state.case_version)
            atoms = {a.atom_id: a.content for fact in case.facts for a in fact_fragments(fact)}
            actual = event["answer_atom_ids"]
            assert all(atoms[key] in answer for key in actual)
            if sorted(actual) != sorted(expected):
                mismatches.append((attempt, question, expected, actual, answer))
    assert not mismatches, mismatches


@pytest.mark.parametrize("case_id,question,expected", [
    ("CASE-004", "躺着会不会喘得厉害", []),
    ("CASE-002", "疼起来是什么感觉，一阵一阵的吗", ["f_pain_character#a1"]),
])
def test_narrow_question_does_not_add_nearby_details(tmp_path, monkeypatch, case_id, question, expected):
    api = Api(tmp_path, monkeypatch)
    monkeypatch.setattr(main, "RUNTIME", IntegrationRuntime(settings_for(tmp_path, mode="simulator")))
    sid = api.start(case_id)
    api.ask(sid, question)
    assert api.repository.get(sid, "demo-cfg").events[-1].result["answer_atom_ids"] == expected


def test_followup_rest_relief_does_not_repeat_previous_activity_symptom(tmp_path, monkeypatch):
    api = Api(tmp_path, monkeypatch)
    monkeypatch.setattr(main, "RUNTIME", IntegrationRuntime(settings_for(tmp_path, mode="simulator")))
    sid = api.start("CASE-004")
    api.ask(sid, "活动以后会气短吗？")
    api.ask(sid, "那休息后气短有没有缓解呢？")
    state = api.repository.get(sid, "demo-cfg")
    event = state.events[-1]
    assert event.result["answer_atom_ids"] == ["f_dyspnea#a2"]
    assert event.result["answer"] == "休息时好一点。"
