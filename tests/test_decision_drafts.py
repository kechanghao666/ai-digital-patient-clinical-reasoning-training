import json
import os
from pathlib import Path

import pytest

from app.exam_catalog import entry_for_name
from app.decision_review import review_pathway
from app.models import CaseDefinition
from app.integration.tools import _with_transition_evidence, sealed_transitions
from scripts.decision_drafts import prepare, SCENARIOS
from test_cases_config import Api


@pytest.mark.parametrize("cid,source", [
    ("STEMI-001", "NG185"), ("STROKE-001", "NG128"), ("CAP-001", "NG250"),
    ("APPY-001", "WSES"), ("DKA-001", "Potassium"),
])
def test_review_distinguishes_plan_from_late_action(tmp_path, monkeypatch, cid, source):
    api = Api(tmp_path, monkeypatch)
    case = api.store.get(cid)
    delay, = case.rules
    primary, = delay.delay_exclusion_treatments
    adjunct = next(t.treatment_id for t in case.treatments if t.treatment_id != primary)
    exam = next(e for e in case.exams if e.exam_id == delay.delay_anchor_exam)
    for rescue in (True, False):
        sid = api.start(cid)
        api.act(sid, "order_exam", {"exam_id": exam.exam_id})
        api.act(sid, "plan_treatment", {"treatment_id": primary})
        api.act(sid, "execute_treatment", {"treatment_id": adjunct, "confirm_execution": True})
        delayed = api.wait(sid, exam.return_after_minutes + delay.delay_minutes)
        if rescue:
            api.act(sid, "execute_treatment", {"treatment_id": primary, "confirm_execution": True})
        api.seal_and_score(sid)
        state = api.repository.get(sid, "demo-cfg")
        before = state.model_dump_json()
        review = review_pathway(state, case)
        assert source in review["source"] and review["item_id"] == primary
        assert any(e["event_id"] == delayed for e in review["evidence"])
        assert ("已补做" in review["summary"]) == rescue
        assert ("仅有计划" in review["summary"]) != rescue
        assert state.model_dump_json() == before and state.clinical_state.value == "deteriorating"
        assert review_pathway(state, api.store.get(cid, 1)) is None


def test_stroke_pathway_before_ct_does_not_imply_thrombolysis(tmp_path, monkeypatch):
    api = Api(tmp_path, monkeypatch)
    sid = api.start("STROKE-001")
    api.act(sid, "execute_treatment", {"treatment_id": "stroke_pathway", "confirm_execution": True})
    api.act(sid, "order_exam", {"exam_id": "ex_ct_head"})
    api.wait(sid, 30)
    api.seal_and_score(sid)
    review = review_pathway(api.repository.get(sid, "demo-cfg"), api.store.get("STROKE-001"))
    assert "执行前没有" in review["summary"] and "不等于已溶栓" in review["exception"]
    assert len(review["evidence"]) == 2 and "模拟延误" not in review["summary"]


@pytest.mark.parametrize("cid", SCENARIOS)
def test_decision_drafts(tmp_path, monkeypatch, cid):
    api = Api(tmp_path, monkeypatch)
    prev = api.store.get(cid)
    sid0 = api.start(cid)
    prepare(tmp_path / "scratch")
    (tmp_path / "scratch" / "teacher_cases").rename(tmp_path / "teacher_cases")
    api.store.reload()
    case = api.store.get(cid)
    assert case.version == prev.version + 1
    assert api.repository.get(sid0, "demo-cfg").case_version == prev.version
    assert api.store.get(cid, prev.version) == prev
    run_scenarios(api, case, "DECISION_EVIDENCE_DIR")


@pytest.mark.parametrize("cid", SCENARIOS)
def test_default_exam_decisions(tmp_path, monkeypatch, cid):
    api = Api(tmp_path, monkeypatch)
    case = api.store.get(cid)
    run_scenarios(api, case, "DEFAULT_DECISION_EVIDENCE_DIR")


def run_scenarios(api, case, output_key):
    cid = case.case_id
    delay = case.rules[0]
    key = delay.delay_anchor_exam
    exam = next(e for e in case.exams if e.exam_id == key)
    unrelated = entry_for_name("肿瘤标志物").catalog_id
    rows = []
    for scenario in ("diversion", "omission", "delay", "corrected", "routine", "timely"):
        sid = api.start(case.public_id)
        def order(code):
            return api.act(sid, "order_exam", {"exam_id": code})

        if scenario in ("diversion", "corrected"):
            order(unrelated)
        if scenario in ("delay", "timely", "routine"):
            order(key)
        if scenario == "routine":
            order(entry_for_name("肾功能").catalog_id)
        minutes = exam.return_after_minutes + delay.delay_minutes if scenario in ("delay", "timely") else 10
        api.wait(sid, minutes - 1)
        assert api.state(sid)["clinical_state"] == "initial"
        if scenario == "corrected":
            order(key)
        if scenario == "timely":
            api.act(sid, "execute_treatment", {"treatment_id": delay.delay_exclusion_treatments[0],
                                                "confirm_execution": True})
        body = dict(request_id=api.rid(), action="wait", payload={"minutes": 1})
        url = f"/api/sessions/{sid}"
        first, again = [api.client.post(url + "/action", headers=api.headers, json=body).json() for _ in range(2)]
        assert first["event"]["event_id"] == again["event"]["event_id"]
        api.wait(sid, 1)
        api.seal_and_score(sid)
        state = api.repository.get(sid, "demo-cfg")
        events = [e for e in state.events if e.rule_id]
        expected = {"delay": delay.rule_id, "diversion": f"r_{cid}_diversion",
                    "omission": f"r_{cid}_omission"}.get(scenario)
        assert [e.rule_id for e in events] == ([expected] if expected else [])
        assert api.state(sid)["clinical_state"] == ("deteriorating" if expected else "initial")
        row = dict(case=cid, version=case.version, scenario=scenario, minute=minutes,
                   expected=expected, observed=[e.rule_id for e in events], replay=True)
        if expected:
            event, = events
            assert event.sim_time == minutes
            assert api.state(sid)["clinical_updates"]
            if scenario != "delay" and state.exam_decisions:
                assert exam.standard_name not in str(api.state(sid)["clinical_updates"])
            response = api.client.post(url + "/feedback", headers=api.headers, json={"request_id": "feedback"})
            assert response.status_code == 200, response.text
            items = {item["stage"]: item for item in response.json()["items"]}
            stage = "治疗" if scenario == "delay" else "检查选择"
            assert event.event_id in items[stage]["evidence_event_ids"]
            assert f"事件 #{event.seq}" in items[stage]["comment"]
            assert "错误环节" in items[stage]["comment"]
            compact = _with_transition_evidence(dict(stage=stage, comment="请复核。"), sealed_transitions(state, case))
            assert f"事件 #{event.seq}" in compact and "错误环节" in compact
            if scenario == "diversion":
                assert "肿瘤标志物" in compact and exam.standard_name in compact
            row.update(stage=stage, seq=event.seq, feedback=items[stage]["comment"], compact_template=compact)
        rows.append(row)
    if folder := os.getenv(output_key):
        with (Path(folder) / (cid + ".json")).open("x", encoding="utf8") as out:
            json.dump(rows, out, ensure_ascii=False, indent=2)
    for invalid in (exam.standard_name, "不存在", "肾功能"):
        raw = case.model_dump()
        raw["rules"] = [rule.model_dump() for rule in state.evolution_rules(case)]
        raw["rules"][1]["diversion_exam"] = invalid
        with pytest.raises(ValueError, match="non-routine"):
            CaseDefinition.model_validate(raw)


def test_pre_upgrade_session_and_new_training_keep_their_rules(tmp_path, monkeypatch):
    from app.models import SessionState
    api = Api(tmp_path, monkeypatch)
    case = api.store.get("APPY-001")
    old = SessionState.model_validate({"case_id": case.case_id, "case_version": case.version,
                                       "owner_id": "demo-cfg", "session_id": "before-upgrade"})
    api.repository.create(old)
    current = api.start(case.public_id)
    assert api.store.new_session(api.store.get(case.case_id, 1), "demo-cfg").exam_decisions == []
    api.store._decisions.clear()
    for sid in [old.session_id, current]:
        api.wait(sid, 11)
    assert api.state(old.session_id)["clinical_state"] == "initial"
    assert api.state(current)["clinical_state"] == "deteriorating"
