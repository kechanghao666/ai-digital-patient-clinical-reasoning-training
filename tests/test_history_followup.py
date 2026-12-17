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


def test_location_history_requires_both_phases(ask):
    first = ask("002", "肚子一开始在哪儿疼？")
    assert "肚脐" in first["answer"] and "右下腹" not in first["answer"]
    assert not first["fact_ids"]
    later = ask("002", "后来挪地方了吗？")
    assert "右下腹" in later["answer"] and "肚脐" not in later["answer"]
    assert later["fact_ids"] == ["f_pain_migration"]
    ask("002", "有没有拉肚子？")
    assert not ask("002", "后来换地方了吗？")["answer_atom_ids"]


def test_ambiguous_movement_requires_clarification(ask):
    answer = ask("001", "走到别的地方还疼吗？")
    assert "还是" in answer["answer"] and not answer["answer_atom_ids"]
    assert not answer.get("fallback")


@pytest.mark.parametrize("case, question, expected, exclude", [
    ("002", "一咳肚子会更疼吗？", "咳嗽", "没有咳嗽"),
    ("003", "啥时候开始说话含糊的？", "9点半", "右手"),
    ("004", "有没有咳出过血？", "没有咯血", "黄绿"),
    ("004", "发病以后吃了抗菌药没？", "没用过抗生素", "退烧"),
    ("005", "平常靠什么控制血糖？", "胰岛素", "血糖仪"),
    ("005", "近一个月轻了几斤？", "三四斤", "头痛"),
])
def test_distinguish_condition_from_its_measurement(ask, case, question, expected, exclude):
    result = ask(case, question)
    assert result["answer_atom_ids"]
    assert expected in result["answer"] and exclude not in result["answer"]


def test_pain_description_and_daily_smoking_do_not_imply_other_topics(ask):
    pain = ask("001", "胸口是不是像有块大石头压着一样？")
    assert pain["fact_ids"] == ["f_pain_character"] and "压榨" in pain["answer"]
    daily = ask("001", "一天大概抽多少烟呢？")
    assert "一包" in daily["answer"] and "20年" not in daily["answer"]
    assert not daily["fact_ids"]


def test_relative_stroke_does_not_disclose_personal_history(ask):
    event = ask("003", "亲属里有得过脑卒中的吗？")
    assert "哥哥" in event["answer"] and "右手" not in event["answer"]
    assert event["fact_ids"] == ["f_family"]
