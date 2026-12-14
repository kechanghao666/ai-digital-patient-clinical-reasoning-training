"""Synthetic rule mechanics only. No clinical decisions or case files are changed."""
import pytest
from app.models import CaseDefinition
from test_cases_config import Api, load


@pytest.mark.parametrize("case_id", ["STEMI-001", "APPY-001", "STROKE-001", "CAP-001", "DKA-001"])
@pytest.mark.parametrize("scenario", ["missing", "ordered", "incorrect", "timely", "alternative", "late"])
def test_synthetic_transitions(case_id, scenario, tmp_path, monkeypatch):
    api = Api(tmp_path, monkeypatch)
    case = api.store.get(case_id)
    anchor = case.rules[0].delay_anchor_exam
    other = next(e.exam_id for e in case.exams if e.configured and e.exam_id != anchor)
    data = case.model_dump()
    data["treatments"].extend(dict(treatment_id=k, name=k, trigger=k) for k in ("exception", "error", "rescue"))
    data["rules"] = [
        dict(rule_id=key, from_state=before, anchor_event=trigger, delay_minutes=minutes,
             exclusions=["exception"], effect=dict(to_state=after, message="合成演练 " + key))
        for key, before, trigger, minutes, after in [
            ("omission", "initial", "missing_exam:" + anchor, 7, "deteriorating"),
            ("wrong_exam", "initial", "order_exam:" + other, 0, "deteriorating"),
            ("wrong_action", "initial", "error", 0, "deteriorating"),
            ("correction", "deteriorating", "rescue", 0, "stabilized"),
        ]
    ]
    synthetic = CaseDefinition.model_validate(data)
    monkeypatch.setitem(api.store._cases, (case_id, case.version), synthetic)
    sid = api.start(case_id)

    def act(kind, **payload):
        request = dict(request_id=api.rid(), action=kind, payload=payload)
        url = f"/api/sessions/{sid}/action"
        first = api.client.post(url, headers=api.headers, json=request)
        assert first.status_code == 200, first.text
        repeat = api.client.post(url, headers=api.headers, json=request)
        assert repeat.json()["event"]["event_id"] == first.json()["event"]["event_id"]
        return first.json()["response"]

    def execute(key):
        return act("execute_treatment", treatment_id=key, confirm_execution=True)

    assert not act("wait", minutes=6)["clinical_updates"]
    expected = []
    if scenario == "timely":
        act("order_exam", exam_id=anchor)
        act("wait", minutes=1)
    elif scenario == "alternative":
        execute("exception")
        act("order_exam", exam_id=other)
        act("wait", minutes=2)
    elif scenario == "ordered":
        assert act("order_exam", exam_id=other)["clinical_updates"] == ["合成演练 wrong_exam"]
        expected = [("order_exam", "wrong_exam", 6)]
    elif scenario == "incorrect":
        act("plan_treatment", treatment_id="error")
        assert api.state(sid)["clinical_state"] == "initial"
        execute("error")
        expected = [("execute_treatment", "wrong_action", 6)]
    else:
        act("plan_treatment", treatment_id="exception")
        act("wait", minutes=1)
        expected = [("wait", "omission", 7)]
        if scenario == "late":
            act("order_exam", exam_id=anchor)
            assert api.state(sid)["clinical_state"] == "deteriorating"
            execute("rescue")
            expected.append(("execute_treatment", "correction", 7))
    assert not act("wait", minutes=1)["clinical_updates"]
    api.seal_and_score(sid)
    saved = api.repository.get(sid, "demo-cfg")
    assert [(e.action.value, e.rule_id, e.sim_time) for e in saved.events if e.rule_id] == expected
    assert len(saved.events) == len({e.request_id for e in saved.events})
    student = api.state(sid)
    assert student["clinical_updates"] == ["合成演练 " + key for _, key, _ in expected]
    assert student["clinical_state"] == ("stabilized" if scenario == "late" else "deteriorating" if expected else "initial")

    response = api.client.post(f"/api/sessions/{sid}/feedback", headers=api.headers,
                               json={"request_id": "feedback"})
    assert response.status_code == 200, response.text
    feedback = {row["stage"]: row for row in response.json()["items"]}
    for stage in ("检查选择", "治疗"):
        assert "治疗处置未及时执行" not in feedback[stage]["comment"]
    for event in saved.events:
        if not event.rule_id:
            continue
        stage = "检查选择" if event.rule_id in {"omission", "wrong_exam"} else "治疗"
        other_stage = "治疗" if stage == "检查选择" else "检查选择"
        assert event.event_id in feedback[stage]["evidence_event_ids"]
        assert f"事件 #{event.seq}（模拟 {event.sim_time} 分钟）" in feedback[stage]["comment"]
        assert event.rule_id in feedback[stage]["comment"]
        assert event.rule_id not in feedback[other_stage]["comment"]
    if scenario == "late":
        assert "稳定" in feedback["治疗"]["comment"]



@pytest.mark.parametrize("anchor,minutes", [("missing_exam:ex_us", 0), ("order_exam:ex_us", 1),
                                            ("missing_exam:absent", 2), ("order_exam:absent", 0)])
def test_invalid_exam_anchor(anchor, minutes):
    data = load("appendicitis_case_v2.json")
    data["rules"][0].update(anchor_event=anchor, delay_minutes=minutes, delay_anchor_exam=None,
                            delay_exclusion_treatments=[])
    with pytest.raises(ValueError, match="configured exam|omission deadline"):
        CaseDefinition.model_validate(data)
