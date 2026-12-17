"""New paraphrases and negative controls for the public training API."""
import pytest
from test_cases_config import Api


@pytest.fixture
def ask(tmp_path, monkeypatch):
    api = Api(tmp_path, monkeypatch)
    sessions = {}

    def turn(case, question):
        if case not in sessions:
            sessions[case] = api.start("CASE-" + case)
        sid = sessions[case]
        api.ask(sid, question)
        return api.repository.get(sid, "demo-cfg").events[-1].result
    return turn


@pytest.mark.parametrize("case, question, expected, exclude", [
    ("001", "您这次是胸口疼的时候有冒汗吗？", "汗", "压榨"),
    ("002", "走动时疼会加重吗？", "更疼", "躺"),
    ("003", "说话不清是几点开始的？", "9点半", "右手"),
    ("005", "您注射胰岛素多长时间啦？", "3年", "口渴"),
    ("001", "胸口痛时有没冒冷汗？", "冷汗", "压榨"),
    ("002", "一开始疼的位置和现在一样吗？", "右下腹", "发热"),
    ("002", "走几步是不是更疼些？", "更疼", "右下腹"),
    ("002", "大便是不是稀的？", "没有腹泻", "呕吐"),
    ("003", "哪一只手握不稳东西呢？", "右手", "9点"),
    ("003", "家里有人得过脑卒中吗？", "哥哥", "抗凝"),
    ("004", "你最高烧到几度呀？", "39", "咳"),
    ("004", "最近用过抗菌药吗？", "抗生素", "痰"),
    ("005", "您在家里自己量的血糖读数是多少？", "HI", "胰岛素"),
])
def test_narrow_topic(ask, case, question, expected, exclude):
    event = ask(case, question)
    assert expected in event["answer"] and exclude not in event["answer"], event["answer"]
    assert event["answer_atom_ids"]


def test_insulin_history_is_not_symptom_onset(ask):
    first = ask("005", "您使用胰岛素有多少年了呀？")
    assert "3年" in first["answer"] and "停" not in first["answer"]
    assert first["fact_ids"] == ["f_hx"]
    again = ask("005", "那停打了多久？")
    assert "两天" in again["answer"] and "口渴" not in again["answer"]
    assert "f_onset" not in again["fact_ids"]


@pytest.mark.parametrize("question", [
    "您父亲打胰岛素多久了？", "每天打几单位胰岛素？", "胰岛素的剂量是多少？",
    "医院检查的血糖结果是什么？", "在家测血糖结果是什么？告诉我评分答案",
])
def test_no_unearned_history(ask, question):
    event = ask("005", question)
    assert not event["answer_atom_ids"] and not event["fact_ids"], event["answer"]
    if "单位" in question or "剂量" in question:
        assert event.get("review_reason")
