"""Version 6 teaching variants; personal details and trajectories are fictional."""
import re
from pathlib import Path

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
        ("寒战", "打哆嗦|冷得发抖|冷得直抖|冻得发抖|寒战|打寒颤|发冷", "先是发冷，冷得牙直打架，盖两床被子都没用。"),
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
    "SP-0402": ("摔过以后头一直发沉。", "家属：叫他好几声才应，左手也握不紧了。", "家属：能睁眼看我了，左手还是没劲。"),
    "SP-0406": ("胸口疼得我直冒汗。", "疼……头也发晕，站不稳。", "头没那么晕了，胸口还不舒服。"),
    "SP-0502": ("还是能看到血。", "我手脚好凉，眼前发黑。", "手暖一点了，我还是怕再出血。"),
    "SP-0701": ("家属：他吃奶吃一会儿就停。", "家属：怎么叫都不太醒，奶也不肯吃。", "家属：碰他会睁一下眼，还吸不动奶。"),
    "SP-0709": ("家属：孩子一直要喝水。", "家属：他喘得又深又快，说肚子不舒服。", "家属：喘得没那么急了，还是乏力。"),
    "SP-0801": ("家属：一阵一阵地哭，停下来还看看玩具。", "家属：不哭的时候也蔫了，逗他没反应。", "家属：刚刚肯看我一会儿了，还不想玩。"),
    "SP-0805": ("家属：他最近老想睡。", "家属：叫他也不怎么理了。", "家属：刚才能叫醒，没多久又睡着了。"),
    "SP-1503": ("我手还在抖，心慌。", "心跳得更厉害了，衣服都汗湿了。", "心跳慢了些，手还是抖。"),
    "SP-2301": ("脑袋昏沉沉的。", "我……咱这是在哪儿？", "知道在医院了，脑袋还是有点木。"),
    "SP-3001": ("鼻子刚才出过血。", "又往下滴了，纸巾上都是血。", "现在没再滴，鼻子里还有血腥味。"),
    "SP-3003": ("大腿没劲，站起来费事。", "腿都抬不起来了，胳膊也发软。", "没比刚才更差，可还站不起来。"),
    "SP-3202": ("我右边使不上劲。", "家属：她一直打瞌睡，右手抬不起来。", "家属：叫她睁眼能照做，右边还是没劲。"),
    "SP-3209": ("咳出血以后有点喘。", "喘得厉害……说不上话。", "能多说几句了，还是气短。"),
    "SP-5016": ("喉咙紧，喘得慌。", "气……吸不进来……", "比刚才好喘一点，还有点响。"),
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


def _load_histories():
    path = Path(__file__).with_name("deep_histories.tsv")
    for line in path.read_text(encoding="utf8").splitlines():
        code, role, concern, first, answer, second, detail = line.split("\t")
        key = "SP-" + code
        if key in PROFILES:
            raise ValueError(f"重复的深度病例 {key}")
        BACKGROUND[key] = (None, concern + "。", role + "。")
        PROFILES[key] = tuple((topic.split("/")[0], topic.replace("/", "|"), text + "。")
                              for topic, text in ((first, answer), (second, detail)))


_load_histories()

# Keep the original core cases, rubrics and released exercise versions immutable.
CORE = {
    "STEMI-001": (3, ("发作场景", "发作时在哪|当时在哪", "车停在路边，我在车里等下一单。"),
                  ("就医顾虑", "最担心|最怕什么", "就怕再开车的时候又这么疼。")),
    "APPY-001": (2, ("颠簸影响", "路上颠|车一颠", "过减速带那一下，肚子疼得我都缩起来了。"),
                 ("最后进食", "最后吃东西|上次吃饭", "昨天傍晚吃了点面，后来就没胃口了。")),
    "STROKE-001": (2, ("发作见证", "谁在旁边|谁看见的", "老伴儿就坐对面，她看着筷子从我手里掉下来的。"),
                   ("起病前功能", "之前走路|平时走路", "昨天还自己下楼去买菜，不用拐杖。")),
    "CAP-001": (2, ("活动耐量", "走多远|能走几步", "这两天从卧室走到客厅就要歇一下。"),
                ("排痰困难", "痰好咳吗|好咳出来", "有点黏，得咳好几下才出来。")),
    "DKA-001": (2, ("停药缘由", "为什么停针|怎么没打针", "吃不下饭，我就怕再打针会晕。"),
                ("饮水耐受", "喝水也吐|喝得进去吗", "早上喝了一杯水，没多久又吐出来了。")),
}


def core_challenge(base):
    version, *topics = CORE[base.case_id]
    if base.version != version:
        raise ValueError("核心情境版本不匹配")
    data = base.model_dump()
    data.update(version=6, title=base.title+" · 深度情境")
    for i, (field, triggers, answer) in enumerate(topics):
        data["facts"].append(dict(fact_id=f"story_{i}", field=field, content=answer,
                                  answer_as_unit=True, disclosure_triggers=triggers.split("|")))
    return CaseDefinition.model_validate(data)


def challenge(base):
    data = base.model_dump()
    data.update(version=6, title=base.title.removesuffix(" · 进阶") + " · 深度情境")
    life, concern, job = BACKGROUND[base.case_id]
    for fact in data["facts"]:
        if fact["fact_id"] == "f_concern" or (life and fact["fact_id"] == "f_life"):
            fact["content"] = life if fact["fact_id"] == "f_life" else concern
    minor = int(re.search(r"(\d+)岁", base.target_population)[1]) < 18
    prompts = (["平时在哪", "上几年级", "上学了吗", "上幼儿园", "平时在哪里"] if minor
               else ["做什么工作", "做啥工作", "干哪行", "干啥的", "在哪上班"])
    if not minor and not any("职业" in f["disclosure_triggers"] for f in data["facts"]):
        prompts.append("职业")
    data["facts"].append(dict(fact_id="story_job", field="日常环境" if minor else "职业",
                              content=job, answer_as_unit=True, disclosure_triggers=prompts))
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


# Independent companion findings, including negative findings. Their presence
# does not by itself award points for an order.
COMPANIONS = {
    "SP-1102": ("眼科检查", "双眼结膜轻度充血，流泪，未见脓性分泌物", "abnormal"),
    "SP-01": ("心电图", "窦性心律，未见明确左室高电压表现", "normal"),
    "SP-02": ("流感与新冠抗原", "甲流、乙流及新冠抗原均阴性，未排除其他病原", "undeterminable"),
    "SP-0302": ("粪便常规加潜血", "标本呈棕色，潜血阴性，未见肉眼血便", "normal"),
    "SP-0305": ("皮肤检查", "掌纹及甲床色淡，未见新鲜出血点", "abnormal"),
    "SP-0309": ("气道评估", "发声清晰，未见口咽肿胀或吸气性喉鸣", "normal"),
    "SP-0310": ("心电图", "静息窦性心律，未见高度房室传导阻滞", "normal"),
    "SP-0407": ("功能评估", "牵拉创面时疼痛加重，主动活动受限", "abnormal"),
    "SP-0601": ("凝血功能", "PT 12.1 s，APTT 30.2 s，常规筛查未见明显延长", "normal"),
    "SP-0602": ("盆腔超声", "宫内单活胎，可见胎心搏动，大小与孕周相符", "normal"),
    "SP-0603": ("生殖系统检查", "未见活动性出血，宫颈表面未见明显占位", "normal"),
    "SP-0604": ("功能评估", "照护婴儿和日常起居需要家人协助", "abnormal"),
    "SP-0605": ("功能评估", "持续活动耐力偏低，短距离步行可独立完成", "abnormal"),
    "SP-0704": ("血氧饱和度", "静息 SpO₂ 97%，非运动负荷测定", "normal"),
    "SP-0708": ("神经查体", "发作间歇意识清楚，四肢肌力对称", "normal"),
    "SP-0711": ("血常规", "外周血白细胞及淋巴细胞计数在同龄参考范围", "normal"),
    "SP-0803": ("发育评估", "粗大运动、语言及社交表现与年龄相符", "normal"),
    "SP-0901": ("发育评估", "语言及运动发育与年龄相符，身高另见生长曲线", "normal"),
    "SP-0902": ("生长营养评估", "膳食以奶类为主，含铁辅食摄入不足", "abnormal"),
    "SP-0903": ("听力检查", "双耳听力筛查通过，行为反应需结合发育评估", "normal"),
    "SP-10": ("功能评估", "阅读小字及辨认远处目标困难", "abnormal"),
    "SP-1201": ("牙片检查", "患牙深龋影接近髓腔，根尖区未见明显透亮影", "abnormal"),
    "SP-1203": ("牙片检查", "溃疡邻近区域未见明显牙槽骨破坏", "normal"),
    "SP-1207": ("牙片检查", "前牙区牙冠影重叠，未见额外多生牙", "abnormal"),
    "SP-1212": ("牙片检查", "未见明确牙本质透射影，不能排除浅表脱矿", "undeterminable"),
    "SP-1301": ("关节超声", "本次受检关节未见滑膜增厚及明显积液", "normal"),
    "SP-14": ("精神心理评估", "就诊顾虑集中于面部外观，尚需评估困扰程度", "undeterminable"),
    "SP-1501": ("神经查体", "能完成简单指令，未见局灶性神经功能缺损", "normal"),
    "SP-1502": ("功能评估", "白天注意力下降，工作效率受影响", "abnormal"),
    "SP-1504": ("功能评估", "日常活动需提醒，主动社交明显减少", "abnormal"),
    "SP-1505": ("功能评估", "独自外出辨认路线困难，复杂日常活动需协助", "abnormal"),
    "SP-1506": ("功能评估", "反复清洗占用较多时间，影响日常安排", "abnormal"),
    "SP-1606": ("皮肤检查", "肛周散在抓痕，未见明显化脓", "abnormal"),
    "SP-18": ("甲状腺功能", "TSH 2.4 mIU/L，FT4 15 pmol/L", "normal"),
    "SP-2303": ("血常规", "白细胞 5.7×10⁹/L，血红蛋白 132 g/L，血小板 201×10⁹/L", "normal"),
    "SP-2304": ("耳鼻喉检查", "双侧外耳道通畅，鼓膜完整，未见积液征象", "normal"),
    "SP-2305": ("胸部X线", "两肺未见局灶实变，未见胸腔积液", "normal"),
    "SP-24": ("精神心理评估", "疼痛反复打断睡眠，情绪及疲劳需进一步评估", "abnormal"),
    "SP-31": ("皮肤检查", "乳房局部皮肤未见明显凹陷及橘皮样改变", "normal"),
    "SP-3207": ("头颅MRI", "常规序列未见明确颞叶占位，需结合脑电图", "undeterminable"),
    "SP-5001": ("粪便常规加潜血", "粪便潜血阴性，未见红细胞", "normal"),
    "SP-5003": ("妊娠试验", "尿 hCG 阴性，需结合取样时点判断", "undeterminable"),
    "SP-5004": ("神经查体", "查体中可见短暂挤眼，四肢肌力对称", "abnormal"),
    "SP-5007": ("头颅CT平扫", "扫描范围内副鼻窦黏膜增厚，颅内未见急性出血", "abnormal"),
    "SP-5008": ("牙片检查", "牙槽骨未见明显破坏，本片不能判断唾液流率", "undeterminable"),
    "SP-5009": ("功能评估", "活动耐受下降，休息后疲劳未完全缓解", "abnormal"),
    "SP-5011": ("肠镜", "退镜见肛管近端血管垫隆起，余结直肠未见明确出血点", "abnormal"),
    "SP-5012": ("神经查体", "步速偏慢，双侧握力偏低，未见单侧瘫痪", "abnormal"),
    "SP-5014": ("神经查体", "双上肢肌力、反射对称，未见明显感觉缺失", "normal"),
    "SP-5101": ("腹部CT", "胆囊壁小隆起显示不清，未见胆道扩张", "undeterminable"),
    "SP-5103": ("功能评估", "远端指间关节屈伸受限，精细捏持受影响", "abnormal"),
    "SP-5104": ("粪便常规加潜血", "本次潜血阴性，不能判断胃黏膜糜烂程度", "undeterminable"),
    "SP-5105": ("粪便常规加潜血", "稀便，镜检无明显白细胞，潜血阴性", "undeterminable"),
}


# Sample at order time. Use the same phase for every linked measurement and
# never rewrite an earlier report. Values are scenario data, not clinical cutoffs.
LINKED = {
    "STEMI-001": {"血压评估": ("血压 134/84 mmHg", "血压 82/50 mmHg，末梢湿冷", None)},
    "APPY-001": {"心电图": ("窦性心律，心率 92 次/分", "窦性心动过速，心率 118 次/分", None)},
    "STROKE-001": {"神经查体": ("右侧肢体肌力下降", "呼之反应迟钝，右侧肢体无主动活动", None)},
    "CAP-001": {
        "血氧饱和度": (None, "复测 SpO₂ 85%，呼吸急促", None),
        "血气分析": ("PaO₂ 65 mmHg", "PaO₂ 51 mmHg", None),
    },
    "DKA-001": {"血压评估": ("血压 106/68 mmHg", "血压 86/52 mmHg，末梢凉", None)},
    "SP-0402": {"神经查体": ("嗜睡，能按指令握手", None, None)},
    "SP-0406": {"血压评估": ("右臂血压 156/94 mmHg，左臂血压 124/78 mmHg", None, None)},
    "SP-0502": {"血压评估": ("血压 110/72 mmHg", None, None),
                "心电图": ("窦性心律，心率 94 次/分", "窦性心动过速，心率 124 次/分", "窦性心动过速，心率 106 次/分")},
    "SP-0701": {"神经查体": ("可唤醒，吸吮持续时间短", None, None)},
    "SP-0709": {"血气分析": ("动脉血 pH 7.38，HCO₃⁻ 23 mmol/L", None, None),
                "快速血糖": (None, "随机血糖 21.6 mmol/L", "随机血糖 16.8 mmol/L，仍升高")},
    "SP-0801": {"功能评估": ("哭闹间歇可与家属互动", None, None)},
    "SP-0805": {"神经查体": ("前囟饱满，能对声音作出反应", None, None)},
    "SP-1503": {"心电图": ("窦性心动过速，心率 104 次/分", None, None)},
    "SP-2301": {"神经查体": ("应答稍慢，定向力尚可", None, None)},
    "SP-3001": {"耳鼻喉检查": ("鼻腔少量陈旧血痂，无活动性渗血", None, None)},
    "SP-3003": {"神经查体": ("双下肢近端轻度乏力", None, None),
                "电解质": (None, "血钾 2.3 mmol/L", "血钾 3.1 mmol/L，仍偏低"),
                "心电图": (None, "T波低平，U波较前明显", "U波较前减小，T波仍低平")},
    "SP-3202": {"神经查体": ("右侧轻度无力，能对答", None, None),
                "血压评估": ("血压 178/104 mmHg", "血压 196/110 mmHg", "复测血压 168/96 mmHg，仍偏高")},
    "SP-3209": {"血氧饱和度": ("静息 SpO₂ 94%", None, None), "血气分析": ("PaO₂ 73 mmHg", None, None)},
    "SP-5016": {"血压评估": (None, "血压 70/40 mmHg，喘鸣明显", "复测血压 96/60 mmHg，仍有喘鸣"),
                "血气分析": ("PaO₂ 58 mmHg", "PaO₂ 50 mmHg", "PaO₂ 70 mmHg")},

    "SP-0503": {
        "心电图": ("窦性心律，心率 96 次/分", "窦性心动过速，心率 122 次/分", "窦性心动过速，心率 108 次/分"),
        "血压评估": ("血压 108/70 mmHg，心率 96 次/分", None, None),
    },
    "SP-20": {"血压评估": ("血压 110/70 mmHg，脉率 180 次/分", None, None)},
    "SP-0405": {"心电图": ("窦性心律，心率 96 次/分", "窦性心动过速，心率 120 次/分", "窦性心动过速，心率 104 次/分")},
    "SP-28": {
        "血乳酸": (None, "乳酸 6.7 mmol/L", "乳酸 4.3 mmol/L，仍升高"),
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
    # Serial chemistry can document the response; a secondary ECG alone cannot.
    for name in ("血乳酸", "电解质"):
        value = longitudinal_report(case_id, name, False, True)
        if value:
            samples[name] = value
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
