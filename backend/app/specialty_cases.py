"""Short synthetic specialty exercises. Codes are stable identities, never publication approval."""
from pathlib import Path

from .department_catalog_data import DEPARTMENT_NAMES, SUBSPECIALTY_NAMES
from .models import CaseDefinition


def exercises():
    rows = Path(__file__).with_suffix(".tsv").read_text(encoding="utf8").splitlines()
    for row in rows:
        code, patient, complaint, detail, exam, finding, dx, alternative, plan, topic, followup = row.split("\t")
        dept = code[:2]
        sub = code if "." in code else None
        specialty = DEPARTMENT_NAMES[dept] + ("/" + SUBSPECIALTY_NAMES[sub] if sub else "")
        key = code.replace(".", "")
        age = int(patient[:-1])
        profile = f"{age}岁{patient[-1]}"
        normal = code in {"06.03", "50.03", "50.09"}
        original = CaseDefinition(
            case_id="SP-" + key, version=1, public_id="SIM-" + key, specialty=specialty,
            department_code=dept, subspecialty_code=sub, review_status="draft",
            target_population=profile, title="专科短练 · " + ("家属代述" if age < 6 else profile),
            chief_complaint=complaint, learning_goals=["追问关键线索", "解释专科检查", "鉴别与处置"],
            hidden_diagnosis=dx,
            facts=[
                dict(fact_id="f_cc", field="主诉", content=complaint+"。", auto_volunteer=True,
                     disclosure_level="voluntary", disclosure_triggers=["哪里不舒服", "怎么了", "多久", "什么时候"]),
                dict(fact_id="f_detail", field="现病史", content=detail+"。",
                     disclosure_triggers=["详细", "具体", "还有", "经过", "诱因", "伴随", "以前", "加重",
                                          "其他症状", "什么情况", "怎么回事", detail[:3]]),
                dict(fact_id="f_profile", field="个人史", content=profile+"。",
                     disclosure_triggers=["多大", "几岁", "年龄"]),
            ],
            exams=[dict(exam_id="ex_focus", standard_name=exam, result=finding,
                        allowed_values=[finding], return_after_minutes=30,
                        negative_explicit=finding if normal else None)],
            differential_options=[dict(candidate_id="alternative", label=alternative)],
            treatments=[dict(treatment_id="assess", name=plan),
                        dict(treatment_id="defer", name="暂不进一步评估，仅记录症状")],
            rubric=[
                dict(item_id="f_detail", stage="病史采集", evidence_type="ask_event",
                     description="追问发病背景或伴随表现", weight=2),
                dict(item_id="ex_focus", stage="检查选择", evidence_type="exam_order",
                     description="开立"+exam, weight=2),
                dict(item_id="alternative", stage="鉴别诊断", evidence_type="ddx_evidence",
                     description="结合检查鉴别"+alternative, weight=1,
                     differential=dict(opposing_keys=["ex_focus"], min_opposing=1)),
                dict(item_id="diagnosis", stage="诊断", evidence_type="diagnosis",
                     description="提出工作诊断："+dx, weight=2, diagnosis=dict(names=[dx])),
                dict(item_id="assess", stage="治疗", evidence_type="treatment_execution",
                     description=plan, weight=2),
            ],
        )

        yield original
        previous = enriched(original, code, age, topic, followup)
        yield previous
        from .clinical_practice import scenario
        third = longitudinal(previous, code)
        yield third
        from .immersive import PROFILES, challenge
        hard = scenario(third, advanced=True)
        yield hard
        if hard.case_id in PROFILES:
            yield challenge(hard)
        yield scenario(third, advanced=False)


# Fictional histories; clinician-facing teaching defaults, not diagnostic criteria.
HISTORY = {
    "05.05": ("我以前得过盆腔炎。", "目前没在用药。"),
    "03.05": ("以前体检也说血色素低。", "曾经吃过补铁的药，后来停了。"),
    "03.10": ("我以前血压高。", "早上一直在吃降压药。"),
    "04.06": ("我血压高有十年了。", "降压药有时候会漏吃。"),
    "05.03": ("之前因为盆腔炎看过医生。", "最近没吃过药。"),
    "07.01": ("宝宝足月出生，今天是出生第三天。", "出生后没在家用过药。"),
    "07.04": ("以前有过湿疹。", "喘的时候用过吸入的药。"),
    "08.01": ("孩子以前没有这样哭闹过。", "这次我们还没给他吃药。"),
    "09.05": ("孩子早产，出生后住过院。", "目前主要在做康复训练。"),
    "15.03": ("以前停酒时也手抖过。", "这两天没有吃过镇静药。"),
    "21": ("三个月前因为脑卒中住过院。", "出院后一直按医嘱服药。"),
    "32.02": ("我高血压好多年了。", "平时没能按时吃降压药。"),
    "32.10": ("两个月前结束了胸部放疗。", "具体用药要看治疗记录。"),
    "52": ("我血糖高十多年了。", "平时口服降糖药。"),
}
URGENT = {
    "04.02": "嗜睡加重，呼唤后反应变慢", "04.05": "呼吸更费力，说话断续",
    "04.06": "胸背痛持续，出现冷汗", "05.02": "出血增加，患者诉头晕",
    "05.03": "腹痛加重，站立时发晕", "07.01": "宝宝吸吮更弱，难以唤醒",
    "07.09": "孩子出现呕吐和明显乏力", "08.01": "哭闹间歇出现精神萎靡",
    "08.05": "呕吐加重，反应变差", "15.03": "震颤加重，明显躁动",
    "20": "心悸持续，患者诉头晕", "23.01": "恶心加重，反应迟钝",
    "28": "四肢湿冷，意识变差", "30.01": "新出现鼻出血", "30.03": "出现明显肌无力",
    "32.02": "出现意识改变", "32.09": "咯血增加，气促加重", "50.16": "喘鸣加重，反应变差",
}


# Secondary tests are optional; ordering them is neither a deduction nor a replacement
# for the rubric's primary evidence. Keep names in the catalogue namespace.
OPTIONAL_BY_EXAM = {
    "血压评估": "心电图 肾功能", "血常规": "肝功能 肾功能", "尿常规": "肾功能 尿培养",
    "血气分析": "血氧饱和度 电解质", "血氧饱和度": "血气分析", "腹部超声": "血常规 腹部CT",
    "心电图": "动态心电图 电解质 心脏超声", "动态心电图": "心电图",
    "心脏超声": "心电图 血氧饱和度", "盆腔超声": "血常规",
    "骨关节X线": "功能评估", "胸部CT": "胸部X线 血氧饱和度",
    "耳鼻喉检查": "听力检查", "口腔检查": "牙片检查", "牙片检查": "口腔检查",
    "头颅CT平扫": "神经查体 血压评估", "头颅MRI": "神经查体",
    "神经电生理": "神经查体", "关节MRI": "骨关节X线 功能评估",
    "甲状腺超声": "甲状腺功能", "生长营养评估": "血常规",
}
OPTIONAL_BY_CODE = {
    "03.08": "C反应蛋白", "04.02": "凝血功能", "04.04": "肾功能", "04.07": "血常规",
    "05.01": "妊娠试验", "05.04": "血常规", "05.05": "盆腔超声 甲状腺功能",
    "06.01": "凝血功能", "06.02": "心电图", "07.01": "血常规", "07.03": "电解质",
    "07.05": "胸部X线", "07.06": "电解质", "07.08": "神经查体",
    "08.01": "电解质", "09.03": "听力检查", "09.05": "神经查体 功能评估",
    "15.03": "肝功能 电解质", "15.05": "甲状腺功能 神经查体", "16.03": "凝血功能",
    "17": "病原学检查", "19": "血常规", "23.02": "肺功能", "23.05": "胸部X线",
    "30.01": "凝血功能", "30.02": "肾功能", "30.03": "肾功能", "30.04": "尿常规 肾功能",
    "32.03": "眼科检查", "32.04": "甲状腺功能", "32.05": "肝功能",
    "32.07": "头颅MRI", "32.09": "血常规 凝血功能", "50.03": "妊娠试验",
    "50.12": "血压评估", "50.16": "血氧饱和度", "51.02": "血氧饱和度", "52": "快速血糖",
}


def enriched(original, code, age, topic, followup):
    case = original.model_dump()
    case.update(version=2, title=original.title.replace("专科短练", "专科练习"))
    case["acceptable_exams"] = sorted(set(OPTIONAL_BY_EXAM.get(original.exams[0].standard_name, "").split()
                                          + OPTIONAL_BY_CODE.get(code, "").split()))
    child = age < 6
    past, meds = HISTORY.get(code, (
        "孩子以前的病历没带来，具体情况得查一下。" if child else "过去看过病，具体病名我记不清了。",
        "孩子用过的药名我得回去查一下。" if child else "药名我怕说错，得看一下药盒。"))
    if code not in HISTORY:
        # Different levels of recall in the synthetic interview. Never infer a patient's history
        # from a lab result or reveal the hidden diagnosis in an answer.
        voice = int(code.replace(".", "")) % 4
        if child:
            past = ("以前没因大病住过院。", "孩子之前看过门诊，病历在家里。",
                    "小时候有过几次感冒。", "没听医生说过有慢性病。")[voice]
            meds = ("孩子最近没用过处方药。", "之前用过的药名我得查一下。",
                    "这次来之前没给孩子用药。", "孩子的用药记录我带来了。")[voice]
        elif code not in {"19", "24", "50.09", "15.04", "15.07", "32.09"}:
            past = ("以前没有因为大病住过院。", "以前有过胃不舒服，没住过院。",
                    "小时候做过扁桃体手术。", "上次体检的报告我没带来。")[voice]
            meds = ("最近没在规律吃药。", "药盒放在家里，名字我记不准。",
                    "这次来之前还没自己吃药。", "我平时偶尔吃维生素。")[voice]
    family = {"05.04": "我爸爸也有点贫血。", "16.03": "家里有人得过乙肝。",
              "50.17": "我父亲有糖尿病。"}.get(code, "我不清楚家里有没有人得过类似的病。")
    habits = {"19": "我抽烟三十多年了。", "15.03": "十几年了，几乎每天都喝酒。",
              "23.02": "工作时经常接触石英粉尘。", "23.04": "上班的地方噪声很大。",
              "51.04": "我平时喝酒，喝完胃更不舒服。"}.get(code)
    facts = [
        ("past", "既往史", past, ["既往", "以前有什么病", "得过什么病", "住院史", "基础病", "慢性病"]),
        ("meds", "用药史", meds, ["用药", "服药", "吃药", "吃什么药", "吃过什么药", "药物史", "服用"]),
        ("allergy", "过敏史", "没发现孩子有药物过敏。" if child else "我没发现自己对药物过敏。",
         ["药物过敏", "药过敏", "过敏史", "过敏吗"]),
        ("family", "家族史", family, ["家族", "家人", "亲属", "父母", "遗传病史"]),
        ("life", "个人史", habits or ("孩子平时由家里人照顾。" if child else
         "我平时和家人住在一起。"), ["生活习惯", "个人史", "平时生活"] +
         (["抽烟", "吸烟"] if code == "19" else ["喝酒", "饮酒"] if code in {"15.03","51.04"}
          else ["职业", "工作环境"] if habits else ["和谁住", "谁照顾"])),
        ("concern", "就诊感受", "我担心孩子会越来越难受。" if child else
         "现在越来越担心，想尽快弄清楚。" if code in URGENT else "我担心一直不好会影响日常生活。",
         ["担心", "害怕", "心情", "顾虑"]),
    ]
    facts.append(("followup", "专科追问", followup+"。", [topic]))
    for key, field, content, triggers in facts:
        case["facts"].append(dict(fact_id="f_"+key, field=field, content=content, disclosure_triggers=triggers))
    # A sentence prefix such as 以前得 is not a clinical topic.
    case["facts"][1]["disclosure_triggers"] = ["详细", "具体", "经过", "诱因", "伴随", "其他症状", "什么情况", "怎么回事"]
    if code == "05.05":
        case["facts"][1]["content"] = "这两年一直没避孕，也没怀上。"
    case["facts"][2]["content"] = f"{age}岁。" if age else "宝宝出生三天了。"
    for fact in case["facts"]:
        fact["answer_as_unit"] = True
    case["facts"][1]["disclosure_triggers"].extend(["再说说", "还有什么不舒服", "怎么开始的"])
    case["rubric"][0]["weight"] = 1
    case["rubric"].insert(1, dict(item_id="f_followup", stage="病史采集", evidence_type="ask_event",
                                  description="进一步询问"+topic, weight=1,
                                  improvement="下次可结合主诉追问"+topic+"。"))
    case["treatments"][0]["trigger"] = "care_started"
    case["treatments"][1]["trigger"] = "care_deferred"
    # Stable chronic presentations need a reassessment, not fabricated sudden collapse.
    urgent = code in URGENT
    symptom = URGENT.get(code, "本次主诉仍未得到评估，请核对随访和复诊安排")
    next_state = "deteriorating" if urgent else "initial"
    def rule(key, trigger, message, target, source="initial", **kwargs):
        return dict(rule_id=key, from_state=source, anchor_event=trigger,
                    delay_minutes=kwargs.pop("delay_minutes", 0),
                    effect=dict(to_state=target, message=message), **kwargs)
    case["rules"] = [
        rule("deferred", "care_deferred", symptom+"。", next_state, exclusions=["care_started"]),
        rule("assessment", "care_started", "已启动针对性评估，请继续观察并复核处置效果。", "initial"),
    ]
    case["treatments"].append(dict(treatment_id="dismiss", trigger="care_dismissed",
                                  name="仅凭单项检查结束评估，不安排复查"))
    case["rules"].append(rule("premature_closure", "care_dismissed",
                              "已提前结束评估，尚未核对：" + original.chief_complaint + "。" + symptom + "。",
                              next_state, exclusions=["care_started"]))
    if not urgent:
        for anchor in ("missing_exam:ex_focus", "delayed"):
            missing = anchor.startswith("missing_exam:")
            kwargs = {} if missing else dict(delay_anchor_exam="ex_focus", delay_exclusion_treatments=["assess"])
            case["rules"].append(rule("review_due" if missing else "result_due", anchor,
                                      "本轮尚未完成评估，请复核：" + original.chief_complaint + "。",
                                      "initial", delay_minutes=120, exclusions=["care_started"], **kwargs))
    if urgent:
        case["rules"] += [
            rule("late", "missing_exam:ex_focus", symptom+"。", next_state,
                 delay_minutes=30, exclusions=["care_started"]),
            rule("late_after_exam", "delayed", symptom+"。", next_state,
                 delay_minutes=30, delay_anchor_exam="ex_focus", delay_exclusion_treatments=["assess"]),
            rule("rescue", "care_started", "已启动补救，既往异常仍需复查。", "deteriorating", "deteriorating"),
        ]
    return CaseDefinition.model_validate(case)


# An independent question about daily function, in the patient's own words.
IMPACT = {
    "01": "量完血压就想着这事，干活总分心", "02": "说几句话嗓子就难受，今天请假了",
    "03.02": "半夜疼醒得起来找点吃的", "03.05": "上两层楼要在平台歇一会儿",
    "03.06": "早晨眼皮肿得睁不开", "03.08": "早上连扣衬衣扣子都费劲",
    "03.09": "夜里常常被痒醒", "03.10": "现在从床上起来得扶着床沿",
    "04.02": "今天连吃早饭都得人叫醒", "04.03": "这只手现在端不起碗",
    "04.04": "疼起来坐也不是站也不是", "04.05": "从门口走到这儿就得停下来喘气",
    "04.06": "疼得直不起身，家里人扶着我过来的", "04.07": "衣服一蹭到就疼",
    "04.08": "洗澡时不敢使劲擦那块皮肤", "05.01": "量多的那几天不敢坐长途车",
    "05.02": "一发现流血我就停下手里的活了", "05.03": "走快一点肚子就更难受",
    "05.04": "平时上班活动都没什么影响", "05.05": "最近为了看病经常请假",
    "06.01": "体育课跑不了几步就得休息", "06.02": "买菜回来得坐下缓一缓",
    "06.03": "夜里醒好几次，白天上班犯困", "06.04": "连给孩子换衣服都提不起劲",
    "06.05": "稍微忙一点就觉得累", "07.01": "宝宝吃两口奶就停下来睡了",
    "07.02": "孩子嘴疼，连平时爱吃的都不肯吃", "07.03": "今天孩子没力气玩玩具",
    "07.04": "跑步时我常常跟不上同学", "07.05": "孩子玩一会儿就想坐下",
    "07.06": "早上鞋子穿着有点紧", "07.08": "上课有时候会漏听老师一句话",
    "07.09": "总得跟老师请假去厕所", "07.10": "宝宝坐着还得大人扶",
    "07.11": "这学期因为生病请了好几次假", "08.01": "孩子一阵阵哭，奶也喝不下",
    "08.02": "我得让妈妈帮忙穿衣服", "08.03": "孩子跑跳都和平时一样",
    "08.04": "感冒时我得在家休息好几天", "08.05": "宝宝这两天玩一会就想睡",
    "09.01": "跑步没问题，就是排队一直站最前面", "09.02": "孩子走几步就要抱",
    "09.03": "孩子在幼儿园不太参加集体游戏", "09.04": "孩子看东西有时会偏着头",
    "09.05": "孩子出门还得我们抱着", "10": "晚上不敢一个人下楼梯",
    "11.01": "接电话要换另一边耳朵", "11.02": "早上不停打喷嚏，赶车都耽误了",
    "11.03": "上完一堂课声音就很哑", "12.01": "夜里疼得没睡好",
    "12.02": "不太敢啃苹果", "12.03": "吃酸的东西特别难受",
    "12.04": "我吃饭只敢用另一边嚼", "12.05": "张大嘴吃东西很费劲",
    "12.06": "肉要切得很碎才能吃", "12.07": "吃完饭牙缝里的东西很难清理",
    "12.08": "吃硬东西时不敢用那边", "12.09": "缓过来以后还不敢马上起身",
    "12.10": "平时嚼东西倒没什么影响", "12.11": "吃饭时舌头碰到牙就难受",
    "12.12": "平时吃饭没觉得受影响", "13.01": "衣服上常常落一层皮屑",
    "13.02": "最近不太敢和伴侣亲近", "14": "拍照时总想把脸挡起来",
    "15.01": "听见声音时没法集中精神干活", "15.02": "白天开会总犯困",
    "15.03": "手抖得水杯都拿不稳", "15.04": "家务都拖着不想做",
    "15.05": "出门买东西常忘了要买什么", "15.06": "每天出门都要耽误很久",
    "15.07": "最近常跟家里人闹别扭", "16.01": "出门得先找好厕所",
    "16.02": "今天没力气去上课", "16.03": "最近下班就想躺下",
    "16.04": "浑身难受，连下床都不想", "16.05": "最近没法像平时那样干农活",
    "16.06": "晚上痒得睡不好，上课很困", "17": "走远一点就觉得累",
    "18": "穿高领衣服觉得脖子紧", "19": "咳起来说话得停一下",
    "20": "发作的时候得马上坐下", "21": "穿裤子还得家人帮忙",
    "22": "下楼时膝盖发软", "23.01": "头痛得没法继续上工",
    "23.02": "现在爬楼梯得走走停停", "23.03": "衣服摩擦那块皮肤会不舒服",
    "23.04": "车间里听不清同事说话", "23.05": "工作时喘起来得离开工位",
    "24": "疼得夜里翻身都困难", "25": "背着包走几步就得停下",
    "26": "看牙时嘴张不了太大", "27": "睡觉时被子碰到都难受",
    "28": "现在没力气自己坐起来", "30.01": "刷牙时不敢用力",
    "30.02": "开会时得频繁去厕所", "30.03": "从椅子上起来得用手撑着",
    "30.04": "关节不舒服的时候做饭费劲", "30.05": "最近搬点东西都累",
    "31": "洗澡时总忍不住摸那一块", "32.01": "脚落地就疼",
    "32.02": "头痛得睁不开眼，没法接着吃饭", "32.03": "看屏幕上的字费劲",
    "32.04": "最近做事容易心慌", "32.05": "聚餐不敢多吃油腻的菜",
    "32.06": "走快了得停下来缓一缓", "32.07": "最近不敢一个人出远门",
    "32.08": "拿筷子的时候手发麻", "32.09": "咳出血以后就不敢出门了",
    "32.10": "现在走到小区门口就喘", "50.01": "晚上得把枕头垫高",
    "50.02": "碰到肿的地方就疼", "50.03": "每个月总有一天得请假",
    "50.04": "同学注意到时我就紧张", "50.05": "手碰水就不舒服",
    "50.06": "盯屏幕一会就要闭眼休息", "50.07": "睡觉时常张着嘴呼吸",
    "50.08": "吃馒头得就着水", "50.09": "出门散个步回来就想躺下",
    "50.10": "上下楼得抓着扶手", "50.11": "每次上厕所都怕再出血",
    "50.12": "现在买菜得有人陪着", "50.13": "刷牙漱口会漏水",
    "50.14": "伏案一会儿肩颈就发紧", "50.15": "抬手梳头很吃力",
    "50.16": "现在连说话都费劲", "50.17": "目前上班和运动都照常",
    "51.01": "平时吃饭活动没受影响", "51.02": "干重活时容易头胀",
    "51.03": "拧不开紧一点的瓶盖", "51.04": "胃不舒服时吃不下饭",
    "51.05": "早上喝完奶出门总怕找不到厕所", "52": "脚底像踩着棉花，走路不踏实",
}


def longitudinal(previous, code):
    data = previous.model_dump()
    data["version"] = 3
    facts = {f["fact_id"]: f for f in data["facts"]}
    data["facts"].append(dict(fact_id="f_impact", field="日常功能", content=IMPACT[code]+"。",
                              answer_as_unit=True, disclosure_triggers=[
                                  "影响生活", "影响日常", "日常影响", "有什么影响", "影响工作", "影响上学",
                                  "生活有什么变化", "活动受限", "平时能做什么"]))
    data["acceptable_exams"] = sorted(set(data["acceptable_exams"]) | set({
        "04.08": "耳鼻喉检查", "14": "精神心理评估", "50.05": "功能评估",
        "03.02": "血常规 粪便常规加潜血", "03.09": "血常规 C反应蛋白", "06.03": "血常规",
        "06.04": "血常规 甲状腺功能", "07.04": "血氧饱和度", "07.10": "心脏超声 甲状腺功能 听力检查",
        "07.11": "血常规", "10": "快速血糖", "13.01": "关节超声", "15.01": "神经查体 甲状腺功能",
        "15.02": "甲状腺功能", "15.04": "神经查体", "15.06": "功能评估",
        "16.05": "血常规 肝功能", "16.06": "皮肤检查", "23.03": "血常规", "23.04": "耳鼻喉检查",
        "24": "神经查体 肾功能", "31": "肝功能", "50.01": "血常规", "50.04": "神经查体",
        "50.11": "血常规 肠镜", "50.14": "神经查体", "51.04": "血常规 粪便常规加潜血",
        "51.05": "粪便常规加潜血",
    }.get(code, "").split()))
    facts["f_past"]["disclosure_triggers"] += ["以前生过什么病", "以前身体怎么样"]
    facts["f_meds"]["disclosure_triggers"] += ["在吃啥药", "用过哪些药"]
    facts["f_concern"]["disclosure_triggers"] += ["最放心不下", "最怕什么"]
    for field, values in {
        "f_past": {"08.03": "出生后儿保检查就说左边摸不到，之前没动过手术。", "04.02": "摔倒之前没出现过这么严重的头痛。", "12.10": "以前牙被球砸过，后来牙齿慢慢变色。",
                   "14": "以前脸上长过很多痘，反反复复好几年。", "26": "下巴受过伤，从那以后张嘴就费劲。",
                   "27": "几个月前右边胸口起过一串水疱。", "15.07": "头部受伤那次我住过院。",
                   "12.08": "这颗种植牙是几年前做的。", "12.03": "以前嘴里也破过好几次。", "19": "以前因为咳嗽去过几次门诊。", "24": "之前一直在肿瘤科复诊。",
                   "32.09": "以前查出过支气管扩张。",
                   "50.09": "之前做过肿瘤治疗。", "07.11": "小时候反复因为肺炎住院。",
                   "23.05": "以前每到工作日就容易喘。", "50.16": "以前吃花生后也起过疹子。"},
        "f_life": {"11.03": "我是老师，平时上课说话很多。", "16.05": "我在养殖场上班，常接触牛羊。",
                   "23.05": "我做喷漆的，工作时能闻到很重的气味。", "23.01": "经常在封闭车间干活。",
                   "50.06": "每天上班要看电脑七八个小时。", "50.14": "工作时经常一坐就是半天。"},
        "f_family": {"01": "我爸和我哥血压都高。", "07.04": "我妈妈也有过喘的毛病。",
                     "09.01": "我爸妈个子都不算矮。", "03.09": "家里没人和我一样反复起疹子。"},
        "f_meds": {"24": "最近一直按医生开的处方用止痛药。", "15.04": "一直在门诊拿药，药名我得查一下。",
                   "50.16": "这次发作后还没用过药。"},
        "f_concern": {"04.06": "疼得厉害，我很害怕，能不能快一点？", "07.01": "我最怕宝宝一直不肯吃奶。",
                      "05.02": "我很害怕，最担心肚子里的孩子。", "32.09": "我怕再咳一大口血出来。",
                      "10": "我怕以后连路也看不清。", "21": "我最担心以后什么都得靠家里人。"},
    }.items():
        if code in values:
            facts[field]["content"] = values[code]
    if code in {"11.03", "16.05", "23.05", "23.01", "50.06", "50.14"}:
        facts["f_life"]["disclosure_triggers"] = ["职业", "工作环境", "做什么工作", "干什么活"]
    if code == "50.16":
        data["facts"].append(dict(fact_id="f_food", field="食物反应", answer_as_unit=True,
                                  content="我以前吃花生也起过疹子。", disclosure_triggers=["食物过敏", "花生过敏"]))
    urgent = code in URGENT
    data["treatments"].extend([
        dict(treatment_id="consult", trigger="care_started",
             name=("立即启动急诊会诊并同步落实：" if urgent else "联合专科评估并落实：")+previous.treatments[0].name),
        dict(treatment_id="symptom_only", trigger="sent_home",
             name="仅对症处理后离院，不核对病因和风险"),
    ])
    failure = next(r for r in data["rules"] if r["rule_id"] == "deferred")
    data["rules"].append(dict(failure, rule_id="unsafe_discharge", anchor_event="sent_home",
                              effect=dict(failure["effect"], message="处置未覆盖主要风险。"+failure["effect"]["message"])))
    for rule in data["rules"]:
        if rule["delay_anchor_exam"]:
            rule["delay_exclusion_treatments"].append("consult")
        if rule["rule_id"] in {"deferred", "premature_closure", "unsafe_discharge"}:
            rule["exclusions"] = []
    if urgent:
        from .exam_catalog import AFTER_RESCUE
        samples = "、".join(AFTER_RESCUE[previous.case_id])
        rescue = next(r for r in data["rules"] if r["rule_id"] == "rescue")
        rescue["effect"]["message"] = "已启动补救，请复查以下任一项目并完成床旁复评：" + samples + "。"
        data["treatments"].append(dict(treatment_id="reassess", trigger="care_rechecked",
                                       name="补救后床旁复评并确认暂时稳定，继续监护"))
        data["rules"].append(dict(rule_id="observed", anchor_event="care_rechecked", delay_minutes=0,
                                  from_state="deteriorating", effect=dict(to_state="stabilized",
                                  message="补救后复评：暂未继续恶化，原有异常仍须监护及随访。")))
    return CaseDefinition.model_validate(data)
