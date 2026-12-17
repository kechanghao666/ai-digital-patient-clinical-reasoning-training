"""Versioned synthetic decision exercises. No changes to legacy sessions."""
from hashlib import sha256
import re

from .models import CaseDefinition

# Additional hypothesis, focused enquiry, patient's account. A negative alone
# never rules out the hypothesis; a reasoned alternative goes to the teacher.
_CONTEXT = """01 肾实质疾病 水肿 最近没发现脚踝肿
02 流感 肌肉酸痛 全身倒没有特别酸痛
0302 胆囊结石 油腻 跟吃油大的东西没明显关系
0305 慢性失血性贫血 黑便 没见过柏油一样的黑便
0306 肾病综合征 体重变化 这周重了两斤
0308 痛风 红肿 没有哪个关节突然又红又烫
0309 接触性皮炎 新用品 最近没换洗护用品
0310 心律失常 心悸 站起来头晕的时候没觉得心乱跳
0402 脑梗死 言语 今天他答话比平时慢
0403 腕骨骨折 畸形 手腕看着跟另一边不一样
0404 急性肾盂肾炎 寒战 这两天没发冷，也没打寒颤
0405 肺栓塞 腿肿 最近两条腿都没肿
0406 急性冠脉综合征 活动诱发 坐着没动的时候突然就疼了
0407 深二度烫伤 感觉减退 那里碰着还挺疼
0408 表皮囊肿 流脓 没流过脓
0501 子宫腺肌病 痛经 最近经期肚子疼得不厉害
0502 宫颈病变 宫缩 没感觉肚子一阵阵发紧
0503 流产 肩痛 肩膀没觉得疼
0504 慢性病性贫血 输血 从小到大没输过血
0505 男方因素 精液检查 爱人还没做过这项检查
0601 凝血功能异常 鼻出血 平时不太流鼻血
0602 心律失常 晕厥 没有晕过去
0603 焦虑障碍 盗汗 夜里衣领常被汗打湿
0604 甲状腺功能减退 怕冷 最近不觉得比别人怕冷
0605 甲状腺功能亢进 心慌 平时不太心慌
0701 新生儿感染 体温 家里没给宝宝量过体温
0702 水痘 躯干 胸口和后背没见水泡
0703 肠套叠 阵发哭闹 没有一阵阵突然大哭
0704 气道异物 呛咳 没有吃东西突然呛到
0705 贫血 发绀 跑累了也没见孩子嘴唇发紫
0706 肾病综合征 体重变化 这周体重重了一点
0708 局灶性发作 发作后 回过神就能接着做刚才的事
0709 原发性多饮 食欲 吃得并不少
0710 先天性甲状腺功能减退 便秘 宝宝排便还算规律
0711 囊性纤维化 腹泻 最近没有一直拉肚子
0801 急性胃肠炎 发热 没量到孩子发烧
0802 桡骨头半脱位 牵拉 当时没人拽我的胳膊
0803 回缩性睾丸 时有时无 从没见左边自己下来过
0804 支气管扩张 咳血 没有咳过血
0805 颅内占位 眼神 有时宝宝眼睛总往下看
0901 生长激素缺乏 出生体重 出生时有三公斤多
0902 地中海贫血 早产 孩子是足月出生的
0903 听力障碍 听声音 放喜欢的音乐他会转头
0904 屈光不正 遮眼 有时遮住一只眼孩子就不高兴
0905 遗传性痉挛性截瘫 倒退 学会的动作没有忽然不会了
10 黄斑病变 变形 看直线没觉得弯
1101 中耳积液 流液 耳朵里没流过水
1102 普通感冒 鼻痒 鼻子痒得很，总忍不住揉
1103 声带息肉 吞咽 吞东西倒不疼
1201 根尖周炎 咬合痛 不咬东西也会痛
1202 凝血障碍 其他出血 身上没发现别的地方出血
1203 疱疹性口炎 发热 最近没发热
1204 釉质发育不全 牙痛 吃甜的有时会疼
1205 牙周脓肿 张口 这两天张嘴比以前费劲
1206 咀嚼肌功能障碍 弹响 张嘴没听到响声
1207 骨性错颌 口呼吸 晚上睡觉家人说我会张嘴
1208 种植体机械松动 咬合痛 咬硬东西有点不舒服
1209 低血糖 空腹 早上吃过早饭才来的
1210 根尖肉芽肿 流脓 牙龈鼓起来的地方没流过脓
1211 复发性口腔溃疡 以前发作 从前没有这么久不好的溃疡
1212 釉质发育不全 甜食 吃甜的暂时没觉得疼
1301 慢性湿疹 关节痛 最近关节没觉得疼
1302 假性湿疣 出血 没有碰一下就出血
14 萎缩性皮肤病 新发皮疹 近来很少长新的痘了
1501 情感障碍伴精神病性症状 睡眠 最近半夜经常醒
1502 睡眠呼吸暂停 打鼾 家里人没提过我打鼾
1503 甲状腺功能亢进 怕热 平常没有特别怕热
1504 药物不良反应 困倦 并不是因为困才不想动
1505 抑郁相关认知下降 迷路 有次在熟悉的街口也找不到方向
1506 强迫型人格特征 控制 很想停下来但还是要再检查
1507 双相情感障碍 睡眠 没有好几天不睡也很精神的情况
1601 炎症性肠病 反复腹泻 以前没有长时间反复拉肚子
1602 新冠病毒感染 嗅觉 闻东西还跟平时一样
1603 药物性肝损伤 保健品 最近没吃保健品
1604 基孔肯雅热 出血 现在没看到牙龈出血
1605 结核病 生奶 偶尔喝过没煮开的羊奶
1606 真菌感染 白天瘙痒 白天没有晚上那么痒
17 肺癌 咯血 最近痰里没见血
18 桥本甲状腺炎 怕冷 没有特别怕冷
19 肺结核 盗汗 夜里没怎么出汗
20 房性心动过速 终止 以前几次也是突然就好了
21 周围神经损伤 麻木 右手主要是使不上劲
22 髌骨脱位 弹响 扭的时候好像听见啪的一声
2301 热衰竭 高温 那天车间并不热
2302 肺结核 盗汗 最近夜里没出汗
2303 接触性皮炎 清洁剂 最近没换清洁剂
2304 老年性听力下降 休假 休假时听力也没有恢复
2305 慢性阻塞性肺疾病 吸烟 从来没抽过烟
24 椎体压缩性骨折 跌倒 最近没有摔跤
25 病毒性感冒 鼻塞 没有鼻塞流涕
26 颞下颌关节病 插管史 以前有没有插过管我记不清
27 胸椎神经根病 深呼吸 深吸气不会明显加重
28 急性心力衰竭 胸痛 现在没觉得胸口疼
3001 凝血因子缺乏 关节出血 从来没有关节突然肿起来
3002 急性肾盂肾炎 腰痛 两边腰都没觉得疼
3003 低钙血症 手足抽搐 手脚没抽起来
3004 皮肌炎 肌无力 梳头抬手还有力气
3005 急性白血病 出血 最近刷牙没出血
31 乳腺囊肿 经期变化 月经过后包块也没变小
3201 足部软组织挫伤 负重 脚一着地就很疼
3202 缺血性卒中 外伤 最近没碰过头
3203 视网膜病变 闪光 没有看到闪光
3204 甲状腺炎 颈痛 脖子按着不疼
3205 消化性溃疡 油腻 吃得油一些容易发作
3206 房性早搏 气短 快走时有点喘
3207 低血糖 空腹 吃完饭也发作过
3208 颈椎神经根病 小指 小指倒不太麻
3209 肺结核 盗汗 夜里没出过大汗
3210 感染性肺炎 脓痰 没有黄脓痰
5001 功能性烧心 吞咽困难 吃饭没觉得东西卡住
5002 表皮囊肿 发病前 以前没发现那里长包
5003 子宫内膜异位症 非经期 不来月经一般不疼
5004 局灶性癫痫 意识 发作的时候别人说话我听得见
5005 手癣 单侧 两只手都有
5006 视疲劳 流泪 迎风有时反而流泪
5007 鼻息肉 嗅觉 闻味道没以前灵了
5008 干燥综合征 关节痛 最近没有关节痛
5009 甲状腺功能减退 怕冷 最近没有特别怕冷
5010 类风湿关节炎 手指 手指关节没怎么疼
5011 结直肠肿瘤 体重下降 最近没明显消瘦
5012 体位性低血压 起立 起身时并不总是头晕
5013 耳带状疱疹 耳痛 耳朵里面没觉得疼
5014 肩关节疾病 放射痛 不往手指头串
5015 颈椎神经根病 手麻 手指没有麻
5016 急性哮喘 喉咙 喉咙发紧
5017 应激性高血糖 口渴 没觉得特别渴
5101 胆囊腺肌症 腹痛 平时右边肚子不痛
5102 相对性血液浓缩 洗澡 洗完澡身上不痒
5103 类风湿关节炎 肿胀 手指关节看着比以前粗
5104 胃恶性肿瘤 消瘦 最近体重没明显变化
5105 肠易激综合征 酸奶 喝酸奶时没那么明显
52 腰椎管狭窄 休息 坐下休息脚还是麻"""
CONTEXT = {key: (dx, topic, reply) for key, dx, topic, reply in
           (line.split() for line in _CONTEXT.splitlines())}


def current(case):
    if case.source_case_id or not case.case_id.startswith("SP-") or case.case_id[3:] not in CONTEXT:
        return False
    if case.version == 6:
        from .immersive import PROFILES
        return case.case_id in PROFILES
    return case.version in (4, 5)


def seed(case, key):
    return int.from_bytes(sha256(f"{case.case_id}:{case.version}:{key}".encode()).digest()[:4], "big")


def scenario(previous, advanced):
    data = previous.model_dump()
    data["version"] = 4 if advanced else 5
    data["title"] += " · " + ("进阶" if advanced else "基础")
    hypothesis, topic, answer = CONTEXT[previous.case_id[3:]]
    data["differential_options"].append(dict(candidate_id="contrast", label=hypothesis))
    # Independent preliminary hypotheses are permitted; agreeing with the key
    # is not required for a case to reach manual review.
    data["treatments"].append(dict(treatment_id="propose", name="自拟处置，说明依据及复评计划",
                                   trigger="individual_plan"))
    data["facts"].append(dict(fact_id="f_context", field="鉴别线索", content=answer+"。",
                              disclosure_triggers=[topic], answer_as_unit=True))
    child = "家属代述" in previous.title
    style = (seed(previous, "style") + int(advanced)) % 3
    facts = {f["fact_id"]: f for f in data["facts"]}
    for key, prompts, replies in [
        ("goal", ["希望解决", "有什么期待", "最希望", "这次想解决"],
         ("想先听听接下来要查什么。", "希望能先弄明白为什么会这样。", "想知道接下来该注意哪些变化。")),
        ("preference", ["怎么解释", "沟通方式", "希望我怎么说"],
         ("麻烦您一句一句地说，我怕听漏了。", "能给我讲讲为什么要做这些检查吗？", "先说要紧的吧，我有点着急。")),
        ("records", ["带病历", "病历带", "带资料", "以前的报告"],
         ("以前的材料放在家里了。", "手机里有些记录，我可以找找。", "没带以前的单子。")),
    ]:
        data["facts"].append(dict(fact_id="f_"+key, field={"goal":"就诊期望","records":"既往资料",
                                    "preference":"沟通偏好"}[key], content=replies[style],
                                    disclosure_triggers=prompts, answer_as_unit=True))
    if "用药记录我带来了" in facts["f_meds"]["content"]:
        data["facts"][-1]["content"] = "带了用药记录，别的资料没带。"
    if advanced:
        # Same disease and timeline; hide the volunteered detail, not the history itself.
        data["chief_complaint"] = ("家属代述：" if child else "") + facts["f_impact"]["content"]
        facts["f_cc"]["content"] = ("我慢慢说，", "说起来，", "最要紧的是，")[style] + previous.chief_complaint + "。"
        data["rubric"][0]["weight"] = 0.5
        data["rubric"][1]["weight"] = 0.5
        data["rubric"].extend([
            dict(item_id="f_context", stage="病史采集", description="鉴别追问："+topic,
                 evidence_type="ask_event", weight=0.5),
            dict(item_id="f_impact", stage="病史采集", description="向本人或家属核实接诊时描述的功能变化",
                 evidence_type="ask_event", weight=0.5)])
    for fact in data["facts"]:
        if fact["fact_id"] in {"f_past", "f_meds", "f_family"}:
            fact["content"] = ("让我想想，", "我记得，", "")[style] + fact["content"]
    facts["f_concern"]["content"] = ("说实话，", "有件事我想问问，", "")[style] + facts["f_concern"]["content"]
    for rule in data["rules"]:
        if rule["rule_id"] in {"assessment", "deferred", "premature_closure", "unsafe_discharge"}:
            rule["repeatable"] = True
        if rule["anchor_event"] == "missing_exam:ex_focus":
            rule["exclusions"] = []
    if any(r["rule_id"] == "rescue" for r in data["rules"]):
        for rule in list(data["rules"]):
            if rule["rule_id"] in {"rescue", "observed"}:
                rule["repeatable"] = True
            if rule["rule_id"] in {"deferred", "premature_closure", "unsafe_discharge"}:
                for source in ("stabilized", "deteriorating"):
                    data["rules"].append(dict(rule, rule_id=source+"_"+rule["rule_id"], from_state=source))
    return CaseDefinition.model_validate(data)


def observations(case, name):
    """Synthetic within-person baselines. Clinical overrides always take precedence."""
    match = re.search(r"(\d+)岁(男|女)", case.target_population)
    if not match or int(match[1]) < 18 or case.case_id in {"SP-0502", "SP-0503", "SP-0602"}:
        return None
    def n(field, low, width):
        return low + seed(case, field) % width
    # Linked synthetic panels share a single within-case baseline, never a
    # random draw at display time. Dedicated case results are resolved first.
    if current(case) and any(item.item_id == "f_allergy" for item in case.rubric):
        # These are fictional background samples, not reference intervals. Explicit
        # findings and serial samples have already been resolved by practice_report.
        if case._profile_revision >= 3 and name == "血脂":
            ldl, tg, hdl = n("ldl", 18, 10), n("tg", 7, 8), n("hdl", 12, 5)
            return (f"总胆固醇 {(ldl+hdl+round(tg/2.2))/10:.1f} mmol/L，甘油三酯 {tg/10:.1f} mmol/L，"
                    f"LDL-C {ldl/10:.1f} mmol/L，HDL-C {hdl/10:.1f} mmol/L")
        if case._profile_revision >= 2 and name == "C反应蛋白":
            return f"CRP {n('crp', 8, 20)/10:.1f} mg/L"
        if case._profile_revision >= 2 and name == "尿常规":
            # Share the ketone result with the chemistry panel; disease-specific
            # findings always take priority in practice_report.
            return (f"比重 {n('gravity', 1010, 11)/1000:.3f}，pH {n('acidity', 55, 15)/10:.1f}，"
                    "尿蛋白、尿糖、潜血、白细胞酯酶及酮体均阴性")
        if name == "淀粉酶与脂肪酶":
            return f"血淀粉酶 {n('amylase',43,33)} U/L，脂肪酶 {n('lipase',21,19)} U/L"
        if name == "血酮体或尿酮体":
            return f"血 β-羟丁酸 {n('ketone',1,3)/10:.1f} mmol/L，尿酮体阴性"
        if name == "肌钙蛋白":
            return f"高敏肌钙蛋白 I {n('troponin',2,4)} ng/L"
        if name == "BNP":
            return f"BNP {n('bnp',12,25) + int(match[1])//5} pg/mL"
        if name == "D-二聚体":
            return f"D-二聚体 {(n('dimer',9,20) + int(match[1])//10)/100:.2f} mg/L FEU"
        if name == "降钙素原":
            return f"PCT {n('pct',2,6)/100:.2f} ng/mL"
        if name == "血乳酸":
            return f"静脉血乳酸 {n('lactate',8,9)/10:.1f} mmol/L"
        if name == "肿瘤标志物":
            return f"AFP {n('afp',12,42)/10:.1f} ng/mL，CEA {n('cea',6,18)/10:.1f} ng/mL，CA19-9 {n('ca',5,15)} U/mL"
        if name == "动态心电图" and case.case_id not in {"SP-20", "SP-3206"}:
            return f"平均心率 {n('hr',64,24)} 次/分，本次监测未记录持续性心律失常"
    if name == "血压评估" and (case.version == 6 or any(f.fact_id == "course_0" for f in case.facts)):
        return f"静息血压 {n('sbp', 106, 22)}/{n('dbp', 64, 15)} mmHg"
    if name in {"快速血糖", "糖化血红蛋白"}:
        rank = n("glucose", 0, 12)
        return (f"指尖血糖 {(46+rank)/10:.1f} mmol/L" if name == "快速血糖"
                else f"HbA1c {(48+rank//2)/10:.1f}%")
    if name in {"血氧饱和度", "血气分析"}:
        oxygen = 2 if case.case_id == "SP-0405" else n("oxygen", 0, 4)
        if name == "血氧饱和度":
            return f"静息空气下 SpO₂ {96+oxygen}%，波形稳定"
        co2 = n("co2", 38, 5)
        return (f"动脉血 pH 7.40，PaCO₂ {co2} mmHg，PaO₂ {87+oxygen*4} mmHg，"
                f"HCO₃⁻ {round(co2*0.6)} mmol/L")
    if name == "凝血功能":
        return (f"PT {n('pt',116,9)/10:.1f} s，APTT {n('aptt',287,31)/10:.1f} s，"
                f"纤维蛋白原 {n('fib',24,12)/10:.1f} g/L")
    if name == "血脂":
        ldl, tg = n("ldl", 18, 10), n("tg", 7, 8)
        return (f"总胆固醇 {(ldl+13+round(tg/2.2))/10:.1f} mmol/L，甘油三酯 {tg/10:.1f} mmol/L，"
                f"LDL-C {ldl/10:.1f} mmol/L")
    if name == "心电图":
        return f"窦性心律，心率 {n('hr',64,24)} 次/分，未见明显 ST-T 异常"
    if name == "心脏超声":
        return f"各房室大小无明显异常，左室射血分数 {n('ef',59,10)}%，无明显心包积液"
    if name == "甲状腺功能":
        return f"TSH {n('tsh',12,18)/10:.1f} mIU/L，FT4 {n('ft4',14,4)} pmol/L"
    if name == "血型与交叉配血":
        blood = ("A", "B", "AB", "O")[n("abo",0,4)]
        return f"{blood} 型，RhD 阳性；不规则抗体筛查阴性，模拟交叉配血相合"
    if name == "血常规":
        hb = n("hb", 137 if match[2] == "男" else 123, 23)
        if case._profile_revision >= 3:
            wbc, neut = n("wbc", 50, 39)/10, n("neut", 50, 18)
            return (f"白细胞 {wbc:.1f}×10⁹/L，中性粒细胞 {neut}%，中性粒细胞绝对值 {wbc*neut/100:.2f}×10⁹/L，"
                    f"血红蛋白 {hb} g/L，血小板 {n('plt', 175, 145)}×10⁹/L")
        return (f"白细胞 {n('wbc', 50, 39)/10:.1f}×10⁹/L，中性粒细胞 {n('neut', 50, 18)}%，"
                f"血红蛋白 {hb} g/L，血小板 {n('plt', 175, 145)}×10⁹/L")
    if name == "电解质":
        return f"钾 {n('k', 38, 10)/10:.1f} mmol/L，钠 {n('na', 136, 8)} mmol/L，氯 {n('cl', 99, 7)} mmol/L"
    if name == "肝功能":
        return (f"ALT {n('alt', 12, 19)} U/L，AST {n('ast', 13, 18)} U/L，"
                f"总胆红素 {n('bili', 6, 12)} μmol/L，白蛋白 {n('alb', 38, 10)} g/L")
    if name == "肾功能":
        return f"肌酐 {n('creat', 74, 14)} μmol/L，尿素 {n('urea', 32, 30)/10:.1f} mmol/L"
    return None


def communication(events):
    questions = [e for e in events if e.action.value == "ask"]
    result = []
    for name, pattern, suggestion in [
        ("介绍身份", r"我是.{0,8}(生|大夫|医师)|我叫", "先说明身份及问诊目的。"),
        ("开放提问", r"哪里不舒服|怎么了|说说|什么原因|怎么回事", "邀请患者先用自己的话叙述。"),
        ("了解顾虑", r"担心|害怕|顾虑|最怕|最希望", "询问最担心或最想解决的事。"),
        ("回应感受", r"能理解|我理解|辛苦了|别着急|慢慢说|慢慢来", "回应患者说出的感受，给对方时间。"),
        ("解释与确认", r"为了.{1,30}检查|这样说.{0,8}明白|还有什么疑问|我理解得对", "解释检查目的并请患者确认理解。"),
    ]:
        matches = [e.seq for e in questions if re.search(pattern, e.payload.get("question", ""))]
        result.append(dict(name=name, turns=matches, suggestion=suggestion))
    return result


def demeanor(case, state, question, repeated):
    """Nonverbal cues only. Never add an assertion to a validated patient answer."""
    if not current(case):
        return {}
    previous = next((e.result["demeanor"] for e in reversed(state.events)
                     if "demeanor" in e.result), None)
    preference = next((f.content for f in case.facts if f.fact_id == "f_preference"), "")
    baseline = {"麻烦": "说话谨慎", "能给": "主动交流", "先说": "语速较快"}.get(preference[:2], "平静交谈")
    if state.clinical_state.value in {"deteriorating", "deteriorated"}:
        mood = "神情紧张"
    elif re.search("别问了|快点说|别废话|你怎么又", question):
        mood = "回答迟疑"
    elif re.search("我理解|别着急|别急|慢慢问|慢慢说|慢慢来|辛苦了|您放心|能理解", question):
        mood = "语气缓和"
    elif repeated and any(e.payload.get("question") == question for e in state.events[-4:]):
        mood = "略有疑惑"
    elif state.practice_revision and re.search("担心|害怕|顾虑|最怕", question):
        mood = {"说话谨慎": "停顿后低声说", "主动交流": "主动诉说顾虑", "语速较快": "语速加快"}.get(baseline, baseline)
    elif previous == "略有疑惑":
        mood = baseline
    elif re.search("解释一下|为了.{1,25}检查|这样说.{0,8}明白", question):
        mood = "认真倾听"
    elif previous == "神情紧张" and state.clinical_state.value == "stabilized":
        mood = "语气缓和"
    else:
        # Keep the effect of reassurance or pressure across turns, then settle
        # back to this patient's preference instead of staying upset forever.
        recent = [e.result.get("demeanor") for e in state.events[-6:] if e.result.get("demeanor")]
        mood = baseline if state.practice_revision and len(recent) >= 3 and len(set(recent[-3:])) == 1 else previous or baseline
    return {"demeanor": mood}


def followup(case, state, action, payload, rule_id, newly_ready=()):
    """Non-acute course: distinguish a resolved review from an unreviewed result."""
    if not current(case) or any(r.rule_id == "rescue" for r in case.rules):
        return None
    ready = any(o.exam_id == "ex_focus" and o.state.value == "ready" for o in state.orders)
    prev = next((e for e in reversed(state.events) if "followup_stage" in e.result), None)
    stage = prev.result["followup_stage"] if prev else None
    if action.value == "execute_treatment":
        choice = payload["treatment_id"]
        if choice in {"defer", "dismiss", "symptom_only"}:
            return "incomplete", "评估尚未完成，需重新核对主诉和后续安排。"
        if choice in {"assess", "consult"}:
            if "ex_focus" in newly_ready:
                return "review_due", "报告在执行处置时才回报，请结合新结果复评。"
            if not ready:
                return "awaiting_result", "尚无相关检查结果，取得报告后请重新评估。"
            if stage in {"incomplete", "incomplete_result"}:
                return "corrected", "已重新评估并纠正先前处置，请向患者说明后续观察安排。"
            return "reviewed", "已结合报告评估，请核对随访安排及复诊条件。"
        return None
    if state.practice_revision >= 2 and stage == "incomplete" and "ex_focus" in newly_ready:
        return "incomplete_result", "新报告已到，之前的处置尚未纠正。请核对结果后再决定是否调整。"
    if stage == "incomplete_result":
        return None
    if stage == "awaiting_result" and ready:
        return "review_due", "新报告已回报，之前的评估未包含本次结果，请复评。"
    if rule_id in {"review_due", "result_due"}:
        return "incomplete", None
    if action.value == "wait" and stage in {"corrected", "reviewed"} and state.sim_time_minutes > prev.sim_time:
        return "observing", "进入随访观察，请再次询问主诉变化并确认患者理解复诊条件。"
    return None
