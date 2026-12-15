import pytest

from test_cases_config import Api


@pytest.mark.parametrize("case,question,required,forbidden", [
    ("APPY-001", "走路或者咳嗽时会更痛吗？", "更明显", ["蜷", "持续性"]),
    ("APPY-001", "请问您活动和咳嗽的时候会更痛吗？", "更明显", ["蜷", "持续性", "没有咳嗽"]),
    ("STROKE-001", "发病时间具体是几点？", "9点半", ["吃早饭"]),
    ("STROKE-001", "发病时您在做什么？", "吃早饭", []),
    ("CAP-001", "咳的痰是什么颜色？", "黄绿色", ["胸口痛"]),
    ("DKA-001", "最近有没有停用胰岛素，停了多久？", "停了两天", ["口渴", "恶心", "发烧"]),
    ("DKA-001", "家里测的血糖是多少？", "HI", ["家里人"]),
    ("DKA-001", "您平时一直打胰岛素吗？", "一直打", ["停", "感冒"]),
    ("DKA-001", "您胰岛素停了多久？", "停了两天", ["发烧", "一直打"]),
    ("CAP-001", "您的痰里有血丝吗？", "血丝", ["黄绿色", "胸口痛"]),
    ("APPY-001", "您觉得恶心吗？", "恶心", ["吐过一次"]),
    ("APPY-001", "您有恶心呕吐吗？", "吐过一次", ["食欲"]),
    ("APPY-001", "小便有没有疼？", "没有尿痛", ["血尿", "小便正常"]),
    ("APPY-001", "排尿时有血尿吗？", "没有血尿", ["尿痛"]),
    ("DKA-001", "家里人有糖尿病吗？", "没有糖尿病", ["HI"]),
])
def test_focused_history_answer(tmp_path, monkeypatch, case, question, required, forbidden):
    api = Api(tmp_path, monkeypatch)
    sid = api.start(case)
    event_id = api.ask(sid, question)
    saved = api.repository.get(sid, "demo-cfg")
    answer = next(e.result["answer"] for e in saved.events if e.event_id == event_id)
    assert required in answer
    assert not any(part in answer for part in forbidden), answer
