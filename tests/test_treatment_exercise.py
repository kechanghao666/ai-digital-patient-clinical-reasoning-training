import pytest
from app.integration.tools import sealed_transitions
from scripts.decision_drafts import SCENARIOS, prepare
from test_cases_config import Api


@pytest.mark.parametrize('cid', SCENARIOS)
def test_exercise_wrong_correction_delay_and_exception(tmp_path, monkeypatch, cid):
    prepare(tmp_path / 'isolated', treatment_exercise=True)
    api = Api(tmp_path / 'isolated', monkeypatch)
    case = api.store.get(cid)
    delay = case.rules[0]
    exam = next(e for e in case.exams if e.exam_id == delay.delay_anchor_exam)
    primary, = delay.delay_exclusion_treatments
    for scenario in ('wrong','correct','delay','alternative','rescue','plan'):
        sid = api.start(case.public_id)
        def perform(treatment):
            body = dict(request_id=api.rid(), action='execute_treatment',
                        payload=dict(treatment_id=treatment, confirm_execution=True))
            events = [api.client.post(f'/api/sessions/{sid}/action', headers=api.headers,
                                      json=body).json()['event']['event_id'] for _ in range(2)]
            assert events[0] == events[1]
        if scenario in ('wrong', 'correct', 'rescue'):
            perform('sim_wrong')
        if scenario == 'plan':
            api.act(sid,'plan_treatment',{'treatment_id':'sim_wrong'})
        if scenario == 'delay':
            api.act(sid,'order_exam',{'exam_id':exam.exam_id})
            api.wait(sid,exam.return_after_minutes+delay.delay_minutes)
        if scenario in ('correct','delay'):
            perform(primary)
        if scenario in ('alternative','rescue'):
            perform('sim_alternative')
            api.wait(sid,10)
        api.seal_and_score(sid)
        state = api.repository.get(sid,'demo-cfg')
        rows = sealed_transitions(state,case)['治疗']
        assert state.clinical_state.value == {'wrong':'deteriorating','plan':'initial'}.get(scenario,'stabilized')
        assert len(rows) == {'wrong':1,'plan':0,'alternative':1}.get(scenario,2)
        assert sum(label.startswith('错误环节') for _, label in rows) == int(scenario not in ('alternative','plan'))
        if scenario in ('correct','delay','rescue'):
            assert rows[0][0].seq < rows[1][0].seq and '稳定' in rows[1][1]
