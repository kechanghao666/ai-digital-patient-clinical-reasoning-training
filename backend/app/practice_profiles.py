"""Versioned stable social histories and non-acute follow-up in synthetic cases only."""
from hashlib import sha256
import re


def profile(case):
    def choose(key, *items):
        index = int.from_bytes(sha256(f"{case.case_id}/{key}".encode()).digest()[:4], "big")
        return items[index % len(items)]

    facts = {f.fact_id: f for f in case.facts}
    updates = {}
    proxy = "家属代述" in case.title
    match = re.search(r"(\d+)岁", case.target_population)
    age = int(match[1]) if match else None
    child = age is None or age < 18

    def set_line(key, value):
        updates[key] = facts[key].model_copy(update={"content": value})

    if "我不清楚家里有没有人得过类似的病" in facts["f_family"].content:
        relative = choose("relative", "妈妈", "爸爸", "外婆", "爷爷")
        if proxy:
            line = choose("proxy", "家里人没提起过类似的事。", "我只了解家里一边的情况，另一边还得问。",
                          "亲戚里有些人很久没联系了，我不能确定。")
        elif child:
            line = choose("child", "这个我得问问大人。", "没听家里人说过跟我一样的事。", "我只知道家里有人常去看病。")
        else:
            history = choose("history", "有血压高的毛病", "以前查过血脂偏高", "有过敏性鼻炎", "以前动过手术",
                             "一直在吃降压药", "有血糖高的毛病", "以前得过胆结石", "有偏头痛")
            line = choose("certainty", f"我{relative}{history}，别人的情况我不太清楚。",
                          f"只记得我{relative}{history}，具体病历没见过。",
                          f"我{relative}{history}。是不是跟我这次有关，我也说不准。")
        set_line("f_family", line)
    if facts["f_life"].content in {"我平时和家人住在一起。", "孩子平时由家里人照顾。"}:
        if proxy or child:
            line = choose("care", "平时一家人住，家里人轮着照顾。", "平时跟家里人住，吃饭时间比较固定。",
                          "家里人白天忙，晚上才聚在一起。", "住得离医院远，每次来都得提前安排。")
        else:
            rhythm = choose("rhythm", "平时起得早", "睡觉时间不太固定", "三餐大多在家吃",
                            "平时坐着的时间长", "平常出门主要靠步行", "吃饭经常不定时")
            support = choose("support", "有事能叫家里人帮忙", "复诊得先约好人陪我来", "白天家里往往没人",
                             "家里人晚上才有空", "平时的事一般自己安排", "出门要换两趟车")
            line = f"我{rhythm}，{support}。"
        set_line("f_life", line)

    if "course_4" in facts:
        who = "家属：" if proxy else ""
        issue = choose("follow", "如果又出现这种情况，什么程度要赶紧回来？",
                       "回去后要记下哪些变化？", "什么时候需要再来复查？", "哪些情况不能在家等？")
        # Ask about the relevant follow-up dimension without asserting a
        # finding, giving treatment instructions or quoting undisclosed history.
        for pattern, prompt in (
            ("视力|眼|看不清", "看东西的变化要怎么记？"),
            ("耳|听力|听不", "听东西跟平时不一样时，要留意什么？"),
            ("皮疹|皮肤|发红|起疹", "要拍照记下范围的变化吗？"),
            ("牙|咀嚼|口腔", "吃东西时的感觉还要记下来吗？"),
            ("关节|走路|活动|膝|腰", "平时活动起来怎么样，复查时要跟您说吗？"),
            ("出血|月经|流血", "要把每次的时间和量记下来吗？"),
            ("咳|喘|呼吸", "白天和晚上的情况要分开记吗？"),
            ("尿|大便|腹泻", "一天有多少次也要记吗？"),
            ("疼|痛", "再疼的时候要记下持续多久吗？"),
            ("睡|失眠", "要记下每天睡了多久吗？"),
        ):
            if re.search(pattern, case.chief_complaint):
                issue = prompt
                break
        # Refer only to the public complaint, or ask for guidance. Never volunteer
        # a hidden symptom, diagnosis or unreported test result at reassessment.
        complaint = case.chief_complaint.removeprefix("家属代述：").rstrip("。")
        set_line("course_1", f"{who}刚才说的“{complaint}”，还是老样子，还不知道下一步怎么办。")
        set_line("course_2", f"{who}刚才说的情况还在。检查的事能跟我讲讲吗？{issue}")
        set_line("course_3", f"{who}关于“{complaint}”，回去要注意什么？{issue}")
        follow = choose("observe", "下次复查时，之前的记录用带来吗？", "要是中间有变化，能提前回来吗？",
                        "观察到什么时候再来跟您说？", "复诊时要说清楚哪些变化？")
        set_line("course_4", f"{who}这会儿没觉得有新的变化。{follow}")
    revised = case.model_copy(update={"facts": [updates.get(f.fact_id, f) for f in case.facts]})
    revised._profile_revision = 2
    return revised


def longitudinal_profile(case):
    """Revision 3: a stable patient's agenda, including later follow-up."""
    values = {f.fact_id: f.content for f in case.facts}
    changes = {}
    key = int(sha256(case.case_id.encode()).hexdigest()[:8], 16)
    proxy = "家属代述" in case.title
    who = "家属：" if proxy else ""
    if "course_4" in values:
        # Retain the case-specific observation target and avoid claiming either
        # response to therapy or a new symptom that the scenario never authored.
        question = values["course_2"].split("？", 1)[-1]
        changes["course_4"] = who + "这会儿没觉得有新的变化。" + (
            "想把您说的记下来，", "我想再确认一下，", "还有个问题，", "有件事我没弄明白，",
        )[key % 4] + question
        changes["course_3"] = who + (
            "回去以后，我怕自己记不清。",
            "要是又不舒服，我怕耽搁了。",
            "您刚才说的，我想再核对一下。",
        )[key % 3] + "平时得注意什么？" + values["course_4"].split("。")[-1]
    result = case.model_copy(update={"facts": [
        f.model_copy(update={"content": changes[f.fact_id]}) if f.fact_id in changes else f
        for f in case.facts
    ]})
    result._profile_revision = 3
    return result
