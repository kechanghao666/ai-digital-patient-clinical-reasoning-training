"""Version 6 teaching variants; personal details and trajectories are fictional."""
import re

from .models import CaseDefinition

# Each topic stands alone. Do not bundle or volunteer another symptom.
PROFILES = {
    "SP-0405": (
        ("运动经过", "什么运动|啥运动|哪种运动|打的什么球|打什么球|打啥球|打球还是跑步|当时在干嘛", "打羽毛球呢，刚下场，还没来得及坐下。"),
        ("疼痛性质", "怎么疼|怎么痛|疼的性质|刺痛|钝痛", "像有根针扎一下……不是一直闷着那种。"),
        ("呼吸影响", "吸气疼|吸气会|深呼吸|吸气时", "不敢往深了吸，一吸左边就更疼。"),
        ("就医过程", "怎么来的|谁送|怎么过来的|怎么来医院的", "球友陪我打车来的，他在外头等。"),
    ),
    "SP-0503": (
        ("出血量", "出血量|出了多少血|出血多不多|出血多吗|流了多少血|卫生巾|血量", "就内裤上沾了一点，跟平常来月经差得远。"),
        ("月经周期", "月经周期|月经规律|月经准", "平时差不多一个月来一回，还挺准的。"),
        ("疼痛变化", "怎么疼|疼痛变化|一直疼|阵痛", "起先一阵一阵的，这会儿歇一会儿也疼。"),
        ("就医过程", "怎么来的|谁送|怎么过来的", "我姐送我过来的，能让我先单独跟您说吗？"),
    ),
    "SP-20": (
        ("脉搏节律", "跳得齐|心跳规律|心跳整齐|心跳齐不齐|跳得规不规整|跳得乱|乱跳|节律", "快得我数不清，倒像是一下挨一下挺齐的。"),
        ("既往时长", "上次多久|以前持续|以前每次|上回多长", "上回嘛，几分钟吧，没看表，反正没这回久。"),
        ("诱因", "喝咖啡|喝茶|咖啡因", "上午喝了一杯浓咖啡，不知道跟这个有没有关系。"),
        ("就医过程", "怎么来的|谁送|怎么过来的", "同事开车送的，我自己可不敢开。"),
    ),
    "SP-28": (
        ("饮水量", "喝水|进水|喝了多少水", "早上倒了杯水，到现在就喝了两口。"),
        ("寒战", "打哆嗦|冷得发抖|冷得直抖|冻得发抖|寒战|打寒颤|发冷", "先冷得牙直打架，盖两床被子都没用。"),
        ("意识", "记得今天|神志|意识清楚|发蒙", "人我认得，今天几号……一下想不起来。"),
        ("就医过程", "怎么来的|谁送|怎么过来的", "儿子叫的车，他扶我上来的。"),
    ),
    "SP-0306": (
        ("水肿分布", "脚肿|脚有没有肿|腿有没有肿|脚也肿|腿肿|脚踝|袜印", "晚上脱袜子，脚脖子那一圈凹进去好久。"),
        ("尿色", "尿色|尿是啥颜色|尿是什么颜色|尿的颜色|尿什么颜色|肉眼血尿", "比平时深点，没见过鲜红的。"),
        ("饮食", "口味|吃盐|咸不咸", "午饭常吃外卖，我自己觉得有点咸。"),
        ("就医过程", "怎么来的|谁送|怎么过来的", "自己坐地铁来的，还跟单位请了半天假。"),
    ),
    "SP-1102": (
        ("眼部表现", "眼睛痒|眼睛也会痒|眼睛会痒|眼睛痒不痒|眼痒|流眼泪|眼睛怎么样", "眼角也痒，揉着揉着眼泪就下来了。"),
        ("分泌物", "鼻涕颜色|鼻涕是黄|鼻涕是清|鼻涕是啥颜色|黄鼻涕|鼻涕什么样|脓鼻涕", "像水一样往下滴，没见过黄的。"),
        ("环境变化", "离开家|出差|换个地方|不在家", "上周出差那几天，好像就没怎么打喷嚏。"),
        ("就医过程", "怎么来的|谁送|怎么过来的", "下了早班骑车过来的，刚好顺路。"),
    ),
}

# Clinical changes are scripted observations, not a treatment model.
COURSE = {
    "SP-0405": ("胸口疼，走快了我就得停下来喘。", "先……让我喘口气，说几句就费劲。", "比刚才喘得轻点了，胸口还疼。"),
    "SP-0503": ("右边小肚子还在疼。", "我眼前直发黑，能让我躺会儿吗？", "眼前没那么黑了，小肚子还是疼。"),
    "SP-20": ("心跳得特别快，我得坐一会儿。", "头也晕了，感觉坐不稳。", "没刚才那么晕了，心还在扑通扑通跳。"),
    "SP-28": ("浑身发烫，一点劲儿都没有。", "我……越来越没劲了。", "听得清您说话了，还是没什么劲儿。"),
}

BACKGROUND = {
    "SP-0405": ("跟爸妈住，球馆就在我家对面。", "我下周还有比赛，就怕以后打不了了。", "读大三，课少的时候去球馆帮忙。"),
    "SP-0503": ("我跟姐姐合租的。", "我怕是不是怀上了……这个能先别跟我姐讲吗？", "幼儿园带小班的，今天跟同事换了班。"),
    "SP-20": ("跟爱人住，我常上夜班，碰上面的时候少。", "以前一会儿就过去了，这回怎么还不停啊？", "在仓库管进出货，最近在赶盘点。"),
    "SP-28": ("我跟老伴住，儿子就住隔壁楼。", "老伴腿脚不好，我怕她一个人在家不行。", "退下来十多年了，以前开公交车。"),
    "SP-0306": ("跟弟弟住的小两居，我俩都不太会做饭。", "前几天还以为没睡好，可是怎么越来越肿了？", "做设计的，坐在电脑前一坐就是一天。"),
    "SP-1102": ("跟姐姐住，俩人轮流收拾屋子。", "一早就这样，同事老以为我感冒了，怕传给他们。", "面包店上早班，有时还要帮着装袋。"),
}


def challenge(base):
    data = base.model_dump()
    data.update(version=6, title=base.title.removesuffix(" · 进阶") + " · 深度情境")
    life, concern, job = BACKGROUND[base.case_id]
    for fact in data["facts"]:
        if fact["fact_id"] in {"f_life", "f_concern"}:
            fact["content"] = life if fact["fact_id"] == "f_life" else concern
    data["facts"].append(dict(fact_id="story_job", field="职业", content=job, answer_as_unit=True,
                              disclosure_triggers=["做什么工作", "职业", "做啥工作", "干哪行", "干啥的", "在哪上班"]))
    for i, (field, triggers, answer) in enumerate(PROFILES[base.case_id]):
        key = f"story_{i}"
        data["facts"].append(dict(fact_id=key, field=field, content=answer,
                                  answer_as_unit=True, disclosure_triggers=triggers.split("|")))
        if i < 2:
            data["rubric"].append(dict(item_id=key, description="针对性追问：" + field,
                stage="病史采集", evidence_type="ask_event", weight=0.5))
    if base.case_id in COURSE:
        for i, answer in enumerate(COURSE[base.case_id]):
            data["facts"].append(dict(fact_id=f"course_{i}", field="复评感受", content=answer,
                                      answer_as_unit=True, disclosure_triggers=["现在感觉怎么样"]))
    data["acceptable_exams"] = sorted(set(data["acceptable_exams"]) | set(LINKED.get(base.case_id, {})))
    if base.case_id in COURSE:
        data["treatments"].append(dict(treatment_id="handoff", trigger="care_started",
            name="启动急诊联合处置，交接关键异常并持续床旁监测"))
        for rule in data["rules"]:
            if rule["rule_id"] == "rescue":
                rule["effect"]["message"] = "已启动补救，请复查以下任一项目并完成床旁复评：" + "、".join(reassessment_samples(base.case_id)) + "。"
            if rule["delay_anchor_exam"]:
                rule["delay_exclusion_treatments"].append("handoff")
    return CaseDefinition.model_validate(data)


# Sample at order time. Use the same phase for every linked measurement and
# never rewrite an earlier report. Values are scenario data, not clinical cutoffs.
LINKED = {
    "SP-0503": {
        "心电图": ("窦性心律，心率 96 次/分", "窦性心动过速，心率 122 次/分", "窦性心动过速，心率 108 次/分"),
        "血压评估": ("血压 108/70 mmHg，心率 96 次/分", None, None),
    },
    "SP-20": {"血压评估": ("血压 110/70 mmHg，脉率 180 次/分", None, None)},
    "SP-0405": {"心电图": ("窦性心律，心率 96 次/分", "窦性心动过速，心率 120 次/分", "窦性心动过速，心率 104 次/分")},
    "SP-28": {
        "血压评估": ("血压 88/56 mmHg，末梢灌注不良", "血压 78/46 mmHg，四肢湿冷", "复测血压 94/60 mmHg，仍需连续监测"),
        "心电图": ("窦性心动过速，心率 112 次/分", "窦性心动过速，心率 128 次/分", "窦性心动过速，心率 108 次/分"),
    },
    "SP-0306": {"肝功能": ("白蛋白 31 g/L，ALT 23 U/L，AST 21 U/L", None, None)},
}


def longitudinal_report(case_id, name, declining, rescued):
    values = LINKED.get(case_id, {}).get(name)
    return values[2 if rescued else int(declining)] if values else None


def reassessment_samples(case_id):
    # Adjunct ECG cannot substitute for the primary observation (e.g. oxygenation).
    from .exam_catalog import AFTER_RESCUE
    samples = dict(AFTER_RESCUE.get(case_id, {}))
    if case_id == "SP-28":
        samples["血压评估"] = LINKED[case_id]["血压评估"][2]
    return samples


# Map colloquial follow-ups to existing disclosure gates, never directly to answers.
_RELATIVE = re.compile(r"(?:爸|妈|父亲|母亲|父母|姐|妹|兄弟|哥|弟|爱人|老婆|丈夫|老公|老伴|儿子|女儿|同事|球友|(?<!其)他|她)")
_TOPIC = {
    "SP-0503": (r"(?:肚子|小肚子|腹部)?(?:疼|痛)(?:在)?(?:哪儿|哪里|什么地方|哪一边)", "哪边"),
    "SP-20": (r"(?:心脏|心跳|心口|心里)?(?:扑通扑通|砰砰|跳)?(?:的)?[，, ]?(?:齐不齐|规不规律|整不整齐)", "心跳规律"),
    "SP-28": (r"(?:小便|尿|尿得|尿的量|上厕所)(?:多不多|多|少不少|少|怎么样)", "尿量"),
    "SP-0306": (r"(?:小便|尿|尿得|尿的量)(?:多不多|少不少|多|少|怎么样)", "尿量"),
}


def clarify(case_id, events, simple):
    if _RELATIVE.match(re.sub(r"^(?:请问|刚才说的|那|你|您|的|家里|家)+", "", simple)) and re.search(
        r"工作|上班|干啥|干哪行|职业|眼睛|眼痒|流鼻涕|腿肿|脚肿|发抖|心跳|尿色|出血|怎么疼|打球|什么球", simple
    ) and not re.search(r"家族史|类似的病|陪我|送你|送您", simple):
        return None
    text = re.sub(r"^(?:那|你|您|这次|最近|现在|请问)+", "", simple).rstrip("啊呀吗呢吧")
    if case_id in _TOPIC:
        pattern, canonical = _TOPIC[case_id]
        if re.fullmatch(pattern, text):
            return canonical
    # A quantity without a subject is meaningful only immediately after a single topic.
    last = events[-1].result.get("fact_ids", []) if events else []
    previous = last[0] if len(last) == 1 else None
    if case_id == "SP-0503" and re.fullmatch(r"(?:大概|总共)?(?:流了多少|多不多|量大不大|量多|有多少)", text):
        return "出血量" if previous in {"f_detail", "story_0"} else ""
    if case_id == "SP-20" and re.fullmatch(r"(?:那次|那回|上回|上次|以前)?(?:有|持续了|持续|得)?多久", text):
        if previous == "f_detail":
            return "上次多久"
    return simple
