"""Revision 1 of the synthetic specialty curriculum. Never alters authored cases."""
from .models import CaseDefinition

# Curated self-reports, not conclusions about causality or medication advice.
# A reaction, an intolerance, and an uncertain recollection should not sound alike.
REACTIONS = {
    "02": "以前吃阿莫西林起了一身风团，门诊让我记着这件事。",
    "0302": "有次吃布洛芬以后脸肿了，后来就没再吃过。",
    "0308": "以前吃一种止痛片起过疹子，药名得回家找。",
    "0309": "前几年输液后起过风团，当时用了好几种药，没弄清是哪种。",
    "0403": "我对青霉素过敏，住院的腕带上写过。",
    "0404": "有次吃止疼药后吐了，不知道算不算过敏。",
    "0407": "贴膏药的地方起过红疹，具体牌子记不清。",
    "0501": "做手术前护士提醒过我青霉素过敏。",
    "0702": "孩子上回吃完阿莫西林身上起了红疹，医生让我们复诊确认。",
    "0704": "小时候吃过一种糖浆后嘴唇肿了，我得问问妈妈药名。",
    "0802": "以前贴过药膏，贴的地方又红又痒。",
    "1101": "我吃头孢的时候起过风团，那天就去了急诊。",
    "1201": "青霉素过敏，以前打完针喘不上气，家里人送我去的急诊。",
    "1205": "我对阿莫西林过敏，上次吃完嘴唇肿了。",
    "1208": "上次用漱口水嘴里发麻，我不确定是不是过敏。",
    "1301": "我外用过一种药水，抹过的地方全红了，药名不记得。",
    "1601": "去年吃磺胺类药起过疹子，病历上有记。",
    "19": "上次增强检查打完针身上起了风团，药名记在检查单上。",
    "21": "我吃过一种降压药后一直咳嗽，换药以后好了。",
    "24": "有一种止痛药吃完恶心得厉害，我也不确定算不算过敏。",
    "26": "上次手术后医生说有药物过敏，给了张卡，具体药名我得看卡。",
    "3002": "以前吃复方新诺明起过红疹。",
    "3205": "小时候用青霉素起过疹子，后来没再用过。",
    "5002": "有次输液以后全身发痒，具体是哪瓶药我不知道。",
    "5016": "好多年前打针时也起过风团，当时没记住药名。",
    "52": "以前用一种抗生素出过疹子，名字记在手机上。",
}

BACKGROUND = {
    "01": ("血脂高好几年了，以前还得过痛风。", "晚上吃阿托伐他汀，有时候会忘。"),
    "0302": ("以前有过胃炎，膝关节也总疼。", "最近膝盖疼，自己吃了几次止疼片，名字记不清。"),
    "0310": ("血压高十多年了，晚上小便次数也多。", "早上吃降压药，睡前还吃坦索罗辛，最近换过剂量。"),
    "0402": ("我有房颤，还一直有高血压。", "一直吃华法林，昨天晚上也吃了。"),
    "0403": ("体检查过骨质疏松，血压也有点高。", "每天吃氨氯地平，钙片倒是想起来才吃。"),
    "10": ("血压高了很多年，膝盖也有老毛病。", "血压药是氨氯地平，每天早上吃。"),
    "1206": ("以前得过脑梗，血脂也高。", "每天吃阿司匹林和降血脂的药。"),
    "21": ("三个月前脑卒中住过院，还有好多年的高血压。", "出院后一直吃阿司匹林和阿托伐他汀，降压药家里人帮我分好。"),
    "3003": ("我有高血压，前几年也得过痛风。", "最近换了降压药，药盒上有氢氯噻嗪几个字。"),
    "3206": ("有高血压，也因为心脏的问题住过院。", "吃着降压药，另外那种心脏药叫什么我得看盒子。"),
    "5010": ("有高血压，前几年查过胃溃疡。", "吃着降压药，最近还贴了止疼膏。"),
    "5012": ("血压高，骨头也疏松，去年摔过一次。", "我女儿帮我分药，早上吃降压药，晚上有时候吃安眠药。"),
    "52": ("糖尿病十多年了，血脂也高。", "平时吃二甲双胍和阿托伐他汀，出门有时候忘带。"),
}

OPTIONS = {
    "defer": "短时观察，记录主诉变化后再评估",
    "dismiss": "根据当前结果完成评估，转常规随访",
    "symptom_only": "先缓解症状，安排门诊复诊",
}


def has_course(case):
    """Authored serial observations are shared across new training levels."""
    return not case.source_case_id and (case.version == 6 or (
        case.version in (4, 5) and case.case_id.startswith("SP-")
        and any(f.fact_id == "course_0" for f in case.facts)))


def add_course(data, facts):
    from .immersive import COURSE, LINKED
    cid = data["case_id"]
    if "course_0" in facts:
        return
    # Reuse the existing acute scripts. For stable cases discuss the pending
    # review, never assert symptom resolution just because an order was placed.
    replies = COURSE.get(cid)
    if replies:
        data["acceptable_exams"] = sorted(set(data["acceptable_exams"]) | LINKED.get(cid, {}).keys())
    else:
        who = "家属：" if "家属代述" in data["title"] else ""
        replies = (facts["f_cc"]["content"], who + "和刚来的时候差不多，还不知道接下来怎么办。",
                   who + "还是刚才那样，检查的事现在能跟我讲讲吗？",
                   who + "刚才说的情况还在，我想确认一下接下来要注意什么。",
                   who + "这会儿没觉得有新的变化。什么情况下得再来医院？")
    for index, reply in enumerate(replies):
        data["facts"].append(dict(fact_id=f"course_{index}", field="复评感受", content=reply,
                                  answer_as_unit=True, disclosure_triggers=["现在感觉怎么样"]))


def revise(case):
    data = case.model_dump()
    code = case.case_id[3:]
    facts = {f["fact_id"]: f for f in data["facts"]}
    add_course(data, facts)
    if code in BACKGROUND:
        facts["f_past"]["content"], facts["f_meds"]["content"] = BACKGROUND[code]
    if code in REACTIONS:
        facts["f_allergy"]["content"] = REACTIONS[code]
    for t in data["treatments"]:
        if t["treatment_id"] in OPTIONS:
            t["name"] = OPTIONS[t["treatment_id"]]
    # Allocate separate credit for eliciting case-specific contrast and risk.
    # Maintain an extra history dimension in advanced and narrative sessions.
    history = {
        "f_context": ("核对鉴别线索：" + facts["f_context"]["disclosure_triggers"][0], 1),
        "f_meds": ("核对近期及长期用药", 1 if code in BACKGROUND else 0.5),
        "f_allergy": ("主动询问过敏史与既往用药反应", 1 if code in REACTIONS else 0.5),
        "f_past": ("询问基础疾病和既往病史", 1 if code in BACKGROUND else 0.5),
    }
    if case.version != 5:
        history["f_concern"] = ("了解患者或家属的主要顾虑", 0.5)
    for r in data["rubric"]:
        if r["item_id"] in history:
            r["weight"] = history.pop(r["item_id"])[1]
        if r["item_id"] in {"f_detail", "f_followup"}:
            r["weight"] = 0.5
    for key, (label, weight) in history.items():
        data["rubric"].append(dict(item_id=key, stage="病史采集", description=label,
                                   evidence_type="ask_event", weight=weight, improvement=label+"。"))
    return CaseDefinition.model_validate(data)
