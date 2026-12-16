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
        yield enriched(original, code, age, topic, followup)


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
