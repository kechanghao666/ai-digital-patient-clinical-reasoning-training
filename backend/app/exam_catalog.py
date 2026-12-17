'''Hospital-wide exam catalogue so students choose what to order instead of picking from case answers.

Every case sees the identical list. A catalogue item maps to a case exam through ``aliases``; the case
keeps its authored result. Unspecified exams use teaching reports in accelerated practice.
'''
from __future__ import annotations

from dataclasses import dataclass, field

LEGACY_GENERIC_RESULT = '未见明显异常（本模拟病例未设置该项异常发现）'
GENERIC_RESULT = '本病例未提供此项检查结果'
CATEGORIES = ('床旁与基础检验', '生化与代谢', '心血管', '影像', '功能与内镜', '微生物与免疫', '其他', '专科检查')


@dataclass(frozen=True)
class CatalogExam:
    catalog_id: str
    name: str
    category: str
    cost: int
    minutes: int
    aliases: tuple[str, ...] = field(default_factory=tuple)
    baseline: bool = False  # routine, low-cost admission work-up: costed but never penalised

    def matches(self, case_name: str) -> bool:
        return case_name == self.name or case_name in self.aliases


# (name, category, cost in yuan, minutes to result, aliases used by case files)
_RAW = (
    ('血氧饱和度', '床旁与基础检验', 5, 0, ()), ('快速血糖', '床旁与基础检验', 10, 0, ('指尖血糖',)),
    ('血常规', '床旁与基础检验', 25, 30, ()), ('尿常规', '床旁与基础检验', 15, 20, ()),
    ('粪便常规加潜血', '床旁与基础检验', 20, 30, ()), ('凝血功能', '床旁与基础检验', 80, 45, ()),
    ('血型与交叉配血', '床旁与基础检验', 60, 45, ()), ('C反应蛋白', '床旁与基础检验', 40, 30, ()),
    ('血气分析', '生化与代谢', 70, 10, ('动脉血气分析',)), ('电解质', '生化与代谢', 45, 30, ()),
    ('肝功能', '生化与代谢', 90, 60, ()), ('肾功能', '生化与代谢', 60, 60, ()), ('血脂', '生化与代谢', 70, 60, ()),
    ('淀粉酶与脂肪酶', '生化与代谢', 60, 45, ()), ('血酮体或尿酮体', '生化与代谢', 30, 15, ('血酮体', '尿酮体')),
    ('糖化血红蛋白', '生化与代谢', 60, 60, ()), ('血乳酸', '生化与代谢', 40, 15, ()),
    ('心电图', '心血管', 30, 5, ('十二导联心电图',)), ('肌钙蛋白', '心血管', 90, 30, ('高敏肌钙蛋白',)),
    ('BNP', '心血管', 110, 45, ('NT-proBNP',)), ('D-二聚体', '心血管', 100, 30, ()),
    ('心脏超声', '心血管', 280, 40, ()), ('动态心电图', '心血管', 220, 120, ()), ('冠脉造影', '心血管', 6500, 90, ()),
    ('胸部X线', '影像', 90, 30, ('胸片',)), ('胸部CT', '影像', 480, 60, ()),
    ('头颅CT平扫', '影像', 420, 30, ('头颅CT',)), ('头颅MRI', '影像', 1100, 120, ()),
    ('腹部超声', '影像', 160, 30, ('腹部B超',)), ('腹部CT', '影像', 620, 60, ()),
    ('CT肺动脉造影', '影像', 1300, 75, ()), ('主动脉CT血管成像', '影像', 1400, 75, ()),
    ('肺功能', '功能与内镜', 180, 40, ()), ('胃镜', '功能与内镜', 380, 90, ()), ('肠镜', '功能与内镜', 520, 120, ()),
    ('脑电图', '功能与内镜', 260, 90, ()),
    ('痰培养', '微生物与免疫', 90, 1440, ()), ('血培养', '微生物与免疫', 130, 2880, ()), ('尿培养', '微生物与免疫', 80, 1440, ()),
    ('降钙素原', '微生物与免疫', 160, 60, ()), ('流感与新冠抗原', '微生物与免疫', 60, 20, ()), ('抗核抗体', '微生物与免疫', 120, 240, ()),
    ('甲状腺功能', '其他', 150, 120, ()), ('妊娠试验', '其他', 20, 15, ()), ('腰椎穿刺脑脊液检查', '其他', 450, 120, ()),
    ('肿瘤标志物', '其他', 300, 240, ()),
    ('免疫功能检查', '专科检查', 160, 30, ()),
    ('关节MRI', '专科检查', 650, 30, ()),
    ('关节超声', '专科检查', 140, 30, ()),
    ('功能评估', '专科检查', 60, 30, ()),
    ('发育评估', '专科检查', 80, 30, ()),
    ('口腔检查', '专科检查', 20, 30, ()),
    ('听力检查', '专科检查', 100, 30, ()),
    ('呼气试验', '专科检查', 120, 30, ()),
    ('喉镜', '专科检查', 150, 30, ()),
    ('核医学显像', '专科检查', 560, 30, ()),
    ('气道评估', '专科检查', 20, 30, ()),
    ('牙片检查', '专科检查', 60, 30, ()),
    ('生殖系统检查', '专科检查', 20, 30, ()),
    ('生长营养评估', '专科检查', 20, 30, ()),
    ('甲状腺超声', '专科检查', 120, 30, ()),
    ('病原学检查', '专科检查', 100, 30, ()),
    ('病理检查', '专科检查', 320, 30, ()),
    ('皮肤检查', '专科检查', 20, 30, ()),
    ('盆腔超声', '专科检查', 120, 30, ()),
    ('眼科检查', '专科检查', 60, 30, ()),
    ('神经查体', '专科检查', 20, 30, ()),
    ('神经电生理', '专科检查', 220, 30, ()),
    ('精神心理评估', '专科检查', 90, 30, ()),
    ('耳鼻喉检查', '专科检查', 30, 30, ()),
    ('肛门镜', '专科检查', 50, 30, ()),
    ('血压评估', '专科检查', 5, 30, ()),
    ('血管造影', '专科检查', 1200, 30, ()),
    ('输卵管造影', '专科检查', 400, 30, ()),
    ('遗传检测', '专科检查', 800, 30, ()),
    ('骨关节X线', '专科检查', 100, 30, ()),
)

BASELINE = frozenset({'血氧饱和度', '快速血糖', '血常规', '电解质', '肾功能'})

CATALOG: tuple[CatalogExam, ...] = tuple(
    CatalogExam(f'cat_{i:03d}', name, category, cost, minutes, aliases, name in BASELINE)
    for i, (name, category, cost, minutes, aliases) in enumerate(_RAW, 1)
)
_BY_ID = {e.catalog_id: e for e in CATALOG}


def find(catalog_id: str) -> CatalogExam | None:
    return _BY_ID.get(catalog_id)


def entry_for_name(case_name: str) -> CatalogExam | None:
    return next((e for e in CATALOG if e.matches(case_name)), None)


def case_exam_for(case, entry: CatalogExam):
    '''The configured case exam this catalogue item stands for, if any.'''
    return next((e for e in case.exams if e.configured and entry.matches(e.standard_name)), None)


def unmapped_case_exams(case) -> list[str]:
    '''Configured case exams that no catalogue item maps to (authoring error: unreachable for students).'''
    return [e.standard_name for e in case.exams if e.configured and entry_for_name(e.standard_name) is None]


def public_catalog(case=None) -> list[dict]:
    '''Identical for every case, so the menu itself never hints at the answer.'''
    return [{'catalog_id': e.catalog_id, 'name': e.name, 'category': e.category, 'cost': e.cost, 'minutes': e.minutes,
             'baseline': e.baseline} for e in CATALOG]


# Synthetic findings for the teaching simulator only. No inference from an empty report.
REFERENCE_REPORTS = {
    "免疫功能检查": "免疫球蛋白分布与年龄相符",
    "关节MRI": "韧带连续，未见明显骨髓水肿",
    "关节超声": "滑膜未见明显增厚，无明显积液",
    "功能评估": "活动范围及日常功能与年龄相符",
    "发育评估": "运动和语言发育与年龄相符",
    "口腔检查": "牙体完整，牙周及黏膜未见明显异常",
    "听力检查": "双耳听阈在参考范围",
    "呼气试验": "乳糖负荷后呼气氢未见明显上升",
    "喉镜": "双侧声带活动对称，未见新生物",
    "核医学显像": "示踪剂分布均匀，未见异常浓集",
    "气道评估": "张口及颈部活动无明显受限",
    "牙片检查": "根尖区及牙槽骨未见明显异常",
    "生殖系统检查": "外生殖器未见明显异常",
    "生长营养评估": "身高体重比例在年龄参考范围",
    "甲状腺超声": "甲状腺实质回声均匀，未见结节",
    "病原学检查": "本次送检目标病原体筛查阴性",
    "病理检查": "送检组织未见明确异型增生或恶性改变",
    "皮肤检查": "皮肤完整，未见明显原发皮损",
    "盆腔超声": "盆腔未见明显肿块及异常积液",
    "眼科检查": "眼位居中，屈光介质清晰，眼底未见明显异常",
    "神经查体": "四肢肌力对称，病理征阴性",
    "神经电生理": "受检神经传导速度及波幅在参考范围",
    "精神心理评估": "交流切题，本次筛查未见明显心理行为异常",
    "耳鼻喉检查": "外耳道通畅，鼓膜完整，鼻腔及咽部无明显异常",
    "肛门镜": "肛管黏膜完整，未见活动出血",
    "血压评估": "多次规范测量血压在年龄参考范围",
    "血管造影": "目标血管显影通畅，未见造影剂外溢",
    "输卵管造影": "双侧输卵管显影通畅，盆腔弥散良好",
    "遗传检测": "受检范围未检出明确致病变异",
    "骨关节X线": "骨皮质连续，关节对位良好",

    "血氧饱和度": "静息空气下 SpO₂ 98%，波形稳定",
    "快速血糖": "指尖血糖 5.2 mmol/L",
    "血常规": "白细胞 6.3×10⁹/L，中性粒细胞 58%，血红蛋白 135 g/L，血小板 232×10⁹/L",
    "尿常规": "尿蛋白、尿糖、潜血、白细胞酯酶及酮体均阴性",
    "粪便常规加潜血": "黄褐色成形便，镜检未见红白细胞，潜血阴性",
    "凝血功能": "PT 12.1 s，APTT 30.2 s，INR 1.02，纤维蛋白原 2.8 g/L",
    "血型与交叉配血": "A 型，RhD 阳性；不规则抗体筛查阴性，模拟交叉配血相合",
    "C反应蛋白": "CRP 2.0 mg/L",
    "血气分析": "动脉血 pH 7.40，PaCO₂ 40 mmHg，PaO₂ 96 mmHg，HCO₃⁻ 24 mmol/L",
    "电解质": "钾 4.1 mmol/L，钠 139 mmol/L，氯 103 mmol/L",
    "肝功能": "ALT 21 U/L，AST 23 U/L，总胆红素 12 μmol/L，白蛋白 43 g/L",
    "肾功能": "肌酐 71 μmol/L，尿素 4.8 mmol/L",
    "血脂": "总胆固醇 4.1 mmol/L，甘油三酯 1.1 mmol/L，LDL-C 2.2 mmol/L",
    "淀粉酶与脂肪酶": "血淀粉酶 61 U/L，脂肪酶 32 U/L",
    "血酮体或尿酮体": "血 β-羟丁酸 0.2 mmol/L，尿酮体阴性",
    "糖化血红蛋白": "HbA1c 5.3%",
    "血乳酸": "静脉血乳酸 1.2 mmol/L",
    "心电图": "窦性心律，心率 74 次/分，未见明显 ST-T 异常",
    "肌钙蛋白": "高敏肌钙蛋白 I 3 ng/L，低于本模拟实验室参考上限",
    "BNP": "BNP 28 pg/mL",
    "D-二聚体": "D-二聚体 0.21 mg/L FEU",
    "心脏超声": "各房室大小无明显异常，左室射血分数 63%，无明显心包积液",
    "动态心电图": "监测期间以窦性心律为主，未记录到持续性心律失常",
    "冠脉造影": "左右冠状动脉主干及主要分支未见明显狭窄",
    "胸部X线": "双肺野清晰，未见局灶实变，肋膈角锐利",
    "胸部CT": "双肺未见明显实变或占位，胸腔未见积液",
    "头颅CT平扫": "颅内未见急性出血或占位效应，中线居中",
    "头颅MRI": "脑实质未见明确异常信号，弥散序列未见受限",
    "腹部超声": "肝胆胰脾双肾形态未见明显异常，未见腹水",
    "腹部CT": "腹部实质脏器未见明显异常，腹腔未见游离气体或积液",
    "CT肺动脉造影": "可见肺动脉主干及分支充盈良好，未见明确充盈缺损",
    "主动脉CT血管成像": "主动脉管径无明显异常，未见夹层内膜片",
    "肺功能": "通气功能在年龄预计范围内，未见明确阻塞性改变",
    "胃镜": "食管、胃及十二指肠球部未见明确溃疡或出血",
    "肠镜": "所见结直肠黏膜光滑，未见明显息肉、溃疡或出血",
    "脑电图": "背景节律与年龄相符，本次记录未见癫痫样放电",
    "痰培养": "终报：常见口咽菌群，未检出优势致病菌",
    "血培养": "终报：送检各瓶培养期内未见微生物生长",
    "尿培养": "终报：未检出有临床意义的细菌生长",
    "降钙素原": "PCT 0.04 ng/mL",
    "流感与新冠抗原": "甲型、乙型流感及新冠病毒抗原均阴性",
    "抗核抗体": "ANA 筛查阴性",
    "甲状腺功能": "TSH 2.1 mIU/L，FT4 16 pmol/L",
    "妊娠试验": "尿 hCG 定性阴性",
    "腰椎穿刺脑脊液检查": "脑脊液清亮，白细胞 2×10⁶/L，蛋白 0.32 g/L，糖 3.4 mmol/L",
    "肿瘤标志物": "AFP 3.1 ng/mL，CEA 1.6 ng/mL，CA19-9 12 U/mL",
}

# Related findings prevent a second modality from contradicting the primary report.
RELATED = {
    "STEMI-001": {"冠脉造影": "右冠状动脉近段闭塞，远段显影不良",
                  "心脏超声": "左室下壁节段性运动减弱", "动态心电图": "下壁导联可见 ST 段抬高"},
    "CAP-001": {"胸部CT": "右肺下叶片状实变影", "血气分析": "动脉血氧分压降低",
                "C反应蛋白": "CRP 65 mg/L"},
    "APPY-001": {"腹部CT": "阑尾增粗，周围脂肪间隙模糊", "C反应蛋白": "CRP 32 mg/L"},
    "DKA-001": {"尿常规": "尿糖 3+，尿酮体 3+", "糖化血红蛋白": "HbA1c 10.2%"},
    "STROKE-001": {"动态心电图": "监测记录到心房颤动", "头颅MRI": "左侧大脑半球局部弥散受限"},
}


# Plausible teaching alternatives. Acceptable does not itself give mandatory-item credit.
ADJUNCTS = {
    "STEMI-001": "血氧饱和度 血常规 电解质 肾功能 凝血功能 快速血糖",
    "CAP-001": "降钙素原 痰培养 血培养 肾功能 电解质",
    "STROKE-001": "血氧饱和度 血常规 凝血功能 血压评估 肾功能 电解质",
    "DKA-001": "电解质 肾功能 血氧饱和度 心电图",
    "APPY-001": "血氧饱和度 肾功能 电解质",
    "SP-0503": "血常规 血型与交叉配血 血压评估",
    "SP-0502": "血常规 血型与交叉配血 凝血功能 血压评估",
    "SP-0709": "血酮体或尿酮体 血气分析 电解质",
    "SP-28": "血压评估 血培养 血常规 血气分析 肾功能 血氧饱和度",
    "SP-0405": "血氧饱和度 血气分析", "SP-0406": "血压评估 心电图 肌钙蛋白",
    "SP-3202": "神经查体 凝血功能 快速血糖", "SP-0306": "肾功能 电解质 血压评估",
}
RELATED.update({
    "SP-0404": {"尿常规": "镜检红细胞增加，尿白细胞未见明显增多", "腹部超声": "右侧输尿管上段扩张"},
    "SP-0505": {"盆腔超声": "未见明确盆腔占位，超声不能确定输卵管是否通畅"},
    "SP-0702": {"口腔检查": "口腔黏膜散在浅溃疡"},
    "SP-0904": {"发育评估": "运动及语言里程碑符合年龄，需单独评估视功能"},
    "SP-1603": {"肝功能": "ALT 138 U/L，AST 86 U/L，总胆红素 46 μmol/L"},
    "SP-2301": {"血氧饱和度": "指脉氧 98%，本测量无法区分碳氧血红蛋白"},
    "SP-3003": {"心电图": "窦性心律，T波低平，可见U波"},
    "SP-3005": {"血常规": "白细胞 53×10⁹/L，分类可见粒系幼稚细胞"},
    "SP-3204": {"甲状腺超声": "单发实性结节", "甲状腺功能": "TSH降低，FT4升高"},
    "SP-3205": {"腹部CT": "未见胆道扩张，部分结石在CT上不显影"},
    "SP-3209": {"胸部CT": "右肺局部支气管扩张"},
    "SP-3210": {"胸部X线": "放疗野内片状密度增高影"},
    "SP-5013": {"眼科检查": "左侧眼睑闭合不全，角膜透明"},
    "SP-0402": {"头颅MRI": "右侧硬膜下新月形积血"},
    "SP-0405": {"胸部CT": "左胸膜腔积气，左肺部分受压"},
    "SP-0406": {"胸部CT": "升主动脉轮廓异常，需结合血管成像"},
    "SP-0709": {"尿常规": "尿糖 3+，尿酮体阴性", "糖化血红蛋白": "HbA1c 9.1%"},
    "SP-0706": {"血压评估": "血压超过同龄参考范围"},
    "SP-0801": {"腹部CT": "右侧腹部肠管套叠样改变"},
    "SP-0805": {"头颅CT平扫": "脑室系统扩张"},
    "SP-17": {"胸部X线": "右上肺空洞样透亮影"},
    "SP-19": {"胸部CT": "肺内见不规则结节，边缘分叶", "胸部X线": "肺野见结节影"},
    "SP-20": {"动态心电图": "记录到阵发规则窄QRS心动过速"},
    "SP-28": {"血压评估": "血压持续偏低，末梢灌注不良"},
    "SP-3002": {"尿常规": "白细胞酯酶阳性，镜检白细胞增多"},
    "SP-3202": {"头颅MRI": "左侧基底节区见出血信号"},
    "SP-3206": {"动态心电图": "持续心房颤动，心室率不齐"},
    "SP-5016": {"皮肤检查": "全身散在风团", "血氧饱和度": "静息 SpO₂ 89%"},
    "SP-52": {"糖化血红蛋白": "HbA1c 8.4%", "快速血糖": "指尖血糖 12.3 mmol/L"},
})


def adjuncts(case):
    if case.source_case_id:
        return set()
    names = set(ADJUNCTS.get(case.case_id, "").split()) | set(RELATED.get(case.case_id, {}))
    names.update(AFTER_DECLINE.get(case.case_id, {}))
    if case.case_id in {"SP-0502", "SP-0503", "SP-0602"}:
        names.add("妊娠试验")
    return names


# Synthetic observations sampled only when a new order is placed after deterioration.
AFTER_DECLINE = {
    "SP-0405": {"血氧饱和度": "静息 SpO₂ 88%，波形稳定", "血气分析": "动脉血氧分压降低"},
    "SP-0502": {"血压评估": "血压 88/56 mmHg，四肢湿冷"},
    "SP-0503": {"血压评估": "血压 86/55 mmHg，伴心率增快"},
    "SP-20": {"血压评估": "血压 90/58 mmHg，伴头晕"},
    "SP-28": {"血气分析": "动脉血 pH 7.30，碳酸氢根降低"},
    "SP-5016": {"血氧饱和度": "静息 SpO₂ 84%，伴喘鸣"},
}


# Fictional bedside observations, not clinical thresholds or guaranteed treatment effects.
AFTER_DECLINE.update({
    "SP-0402": {"神经查体": "呼唤睁眼，回答迟缓，左侧握力减弱"},
    "SP-0406": {"血压评估": "右臂血压 96/62 mmHg，左臂血压 78/50 mmHg，伴冷汗"},
    "SP-0701": {"神经查体": "唤醒困难，吸吮反射减弱"},
    "SP-0709": {"血酮体或尿酮体": "血 β-羟丁酸 3.4 mmol/L，尿酮体阳性",
                "尿常规": "尿糖 3+，尿酮体 2+", "血气分析": "动脉血 pH 7.28，HCO₃⁻ 16 mmol/L"},
    "SP-0801": {"功能评估": "对逗引反应减少，间歇期不再主动玩耍"},
    "SP-0805": {"神经查体": "前囟紧张，对声音刺激反应减弱"},
    "SP-1503": {"心电图": "窦性心动过速，心率 122 次/分"},
    "SP-2301": {"神经查体": "定向力下降，指令执行迟缓"},
    "SP-3001": {"耳鼻喉检查": "前鼻腔见新鲜渗血"},
    "SP-3003": {"神经查体": "双侧近端肢体肌力下降"},
    "SP-3202": {"神经查体": "嗜睡，右侧肢体肌力较左侧下降"},
    "SP-3209": {"血氧饱和度": "静息 SpO₂ 87%，伴呼吸急促", "血气分析": "PaO₂ 55 mmHg"},
})
RELATED.update({
    "SP-0306": {"血压评估": "多次静息血压约 148/94 mmHg"},
    "SP-0308": {"C反应蛋白": "CRP 28 mg/L", "功能评估": "双手抓握受限"},
    "SP-0403": {"功能评估": "腕部肿痛，主动活动受限"},
    "SP-0501": {"血常规": "血红蛋白 104 g/L，血小板 244×10⁹/L"},
    "SP-0703": {"电解质": "血钾 3.2 mmol/L，钠 134 mmol/L"},
    "SP-0705": {"胸部X线": "肺血管影增多，右心缘稍突出"},
    "SP-0804": {"胸部X线": "右下肺局部多发囊状透亮影"},
    "SP-0905": {"神经查体": "双下肢肌张力增高", "功能评估": "站立需支撑，独走困难"},
    "SP-1601": {"病原学检查": "送检粪便检出肠道致病菌"},
    "SP-1602": {"病原学检查": "呼吸道标本甲型流感病毒核酸阳性"},
    "SP-1604": {"皮肤检查": "四肢散在红色斑疹", "血常规": "白细胞 3.1×10⁹/L，血小板 98×10⁹/L"},
    "SP-21": {"神经查体": "右手握力下降，精细运动欠灵活", "头颅MRI": "左侧大脑半球陈旧性梗死灶"},
    "SP-22": {"功能评估": "膝关节稳定性下降"},
    "SP-25": {"血气分析": "高海拔环境下动脉血氧分压降低"},
    "SP-3001": {"皮肤检查": "四肢散在针尖样瘀点"},
    "SP-3004": {"皮肤检查": "双侧面颊红斑"},
    "SP-3201": {"功能评估": "患足负重受限"},
    "SP-3203": {"眼科检查": "患眼视力下降，颜色辨别异常"},
    "SP-3208": {"神经查体": "患手正中神经分布区感觉减退"},
    "SP-5010": {"功能评估": "屈膝及上下楼受限"},
    "SP-5015": {"关节MRI": "肩关节囊增厚，未见肩袖全层撕裂"},
    "SP-5102": {"血氧饱和度": "高原静息 SpO₂ 89%", "血气分析": "高海拔环境下动脉血氧分压降低"},
})
RELATED.update({
    "SP-0408": {"耳鼻喉检查": "耳垂穿刺处瘢痕隆起，外耳道通畅，鼓膜完整"},
    "SP-5005": {"功能评估": "手指屈伸时皲裂处疼痛，精细操作受限"},
    "SP-0504": {"血常规": "血红蛋白 111 g/L，红细胞体积偏小"},
    "SP-0701": {"皮肤检查": "皮肤及巩膜黄染", "功能评估": "吸吮耐力下降，进奶减少"},
    "SP-0710": {"发育评估": "大运动发育落后，不能独立翻身", "神经查体": "四肢肌张力偏低"},
    "SP-0802": {"关节MRI": "肱骨远端骨髓水肿伴骨折线", "功能评估": "患肘肿痛，伸屈受限"},
    "SP-1101": {"听力检查": "左耳气导听阈升高，骨导相对保留"},
    "SP-1103": {"耳鼻喉检查": "发声嘶哑，需结合喉镜观察声带"},
    "SP-1202": {"牙片检查": "下前牙区牙槽骨高度降低"},
    "SP-1204": {"牙片检查": "多颗乳牙冠部低密度影"},
    "SP-1205": {"牙片检查": "右下第三磨牙部分萌出，近中倾斜"},
    "SP-1206": {"牙片检查": "双侧后牙缺失，局部牙槽嵴吸收"},
    "SP-1208": {"口腔检查": "种植体周围黏膜红肿，探诊出血"},
    "SP-1209": {"心电图": "发作时窦性心动过缓，心率 49 次/分"},
    "SP-1210": {"口腔检查": "左下牙龈局部隆起，邻近牙牙髓活力测试无反应"},
    "SP-1211": {"口腔检查": "舌缘溃疡，边缘不规则，触诊质硬"},
    "SP-1302": {"生殖系统检查": "外阴可见簇状乳头样赘生物"},
    "SP-1507": {"精神心理评估": "冲动控制减弱，家属报告社交行为改变"},
    "SP-1605": {"C反应蛋白": "CRP 37 mg/L"},
    "SP-2302": {"胸部X线": "双肺上野多发小结节影", "肺功能": "肺容量下降，弥散功能减低"},
    "SP-26": {"口腔检查": "张口受限，后牙区检查不充分"},
    "SP-27": {"神经查体": "右胸壁局部轻触诱发痛，四肢肌力对称"},
    "SP-5002": {"血常规": "白细胞 13.9×10⁹/L，中性粒细胞 82%", "C反应蛋白": "CRP 46 mg/L"},
    "SP-5006": {"功能评估": "持续近距离用眼耐受下降"},
    "SP-5017": {"快速血糖": "指尖血糖 7.4 mmol/L，采样时未确认空腹状态"},
})
RELATED["SP-5016"]["血气分析"] = "动脉血氧分压降低"
RELATED["SP-17"]["病原学检查"] = "痰标本结核分枝杆菌核酸阳性"
RELATED["SP-0709"]["血酮体或尿酮体"] = "血 β-羟丁酸 0.2 mmol/L，尿酮体阴性"
RELATED["SP-20"]["心脏超声"] = "心动过速期间心室充盈时间缩短"


# Follow-up findings are sampled after rescue. A stable trend does not erase the first abnormality.
AFTER_RESCUE = {
    "SP-0402": {"神经查体": "呼唤能睁眼，仍有左侧握力减弱，较前未加重"},
    "SP-0405": {"血氧饱和度": "复测 SpO₂ 94%，仍需监测", "血气分析": "PaO₂ 72 mmHg"},
    "SP-0406": {"血压评估": "右臂血压 106/68 mmHg，左臂血压 92/60 mmHg，双侧仍有差异"},
    "SP-0502": {"血压评估": "复测血压 100/64 mmHg，末梢稍暖"},
    "SP-0503": {"血压评估": "复测血压 98/62 mmHg，心率仍快"},
    "SP-0701": {"神经查体": "刺激后可短暂睁眼，吸吮仍弱"},
    "SP-0709": {"血酮体或尿酮体": "血 β-羟丁酸 2.8 mmol/L，尿酮体仍阳性",
                "尿常规": "尿糖 3+，尿酮体仍为 2+", "血气分析": "动脉血 pH 7.31，HCO₃⁻ 18 mmol/L"},
    "SP-0801": {"功能评估": "间歇期能短暂注视家属，仍不愿活动"},
    "SP-0805": {"神经查体": "可被声音唤醒，前囟仍紧张"},
    "SP-1503": {"心电图": "窦性心动过速，心率 108 次/分"},
    "SP-20": {"血压评估": "复测血压 104/64 mmHg，仍有心悸"},
    "SP-2301": {"神经查体": "对答较前清晰，反应仍稍慢"},
    "SP-28": {"血气分析": "动脉血 pH 7.33，HCO₃⁻ 19 mmol/L"},
    "SP-3001": {"耳鼻喉检查": "前鼻腔残留血迹，暂未见新鲜渗血"},
    "SP-3003": {"神经查体": "双侧近端肌力仍低，较前无进一步下降"},
    "SP-3202": {"神经查体": "仍有右侧肢体无力，可按指令睁眼"},
    "SP-3209": {"血氧饱和度": "复测 SpO₂ 93%，仍需监测", "血气分析": "PaO₂ 70 mmHg"},
    "SP-5016": {"血氧饱和度": "复测 SpO₂ 93%，仍有轻度喘鸣"},
}


def latest_rescue(state):
    for e in reversed(state.events):
        if e.rule_id == "rescue":
            return e.seq
        if state.case_version in (4, 5, 6) and e.rule_id and e.rule_id.startswith(("stabilized_", "deteriorating_")):
            break
    return 0


def rescue_started(state):
    return bool(latest_rescue(state))


def can_repeat(case, state, order):
    """Allow one new sample per changed observation, never overwrite a prior sample."""
    if case.source_case_id or case.version not in (3, 4, 5, 6) or state.sealed or state.clinical_state.value != "deteriorating":
        return False
    entry = find(order.exam_id)
    from .specialty_curriculum import has_course
    if entry is None and has_course(case):
        primary = next((e for e in case.exams if e.exam_id == order.exam_id), None)
        entry = primary and entry_for_name(primary.standard_name)
    samples = AFTER_RESCUE if rescue_started(state) else AFTER_DECLINE
    changed = entry and samples.get(case.case_id, {}).get(entry.name)
    if has_course(case) and entry:
        from .immersive import longitudinal_report
        changed = longitudinal_report(case.case_id, entry.name, True, rescue_started(state)) or changed
    fresh_cycle = False
    if changed and state.case_version in (4, 5, 6):
        boundary = next((e.seq for e in reversed(state.events) if e.rule_id == "rescue"
                         or (e.rule_id or "").startswith(("stabilized_", "deteriorating_"))), 0)
        fresh_cycle = any(e.seq < boundary and e.result.get("order_id") == order.order_id for e in state.events)
    return bool(changed and order.state.value == "ready" and (order.result != changed or fresh_cycle)
                and next(o for o in reversed(state.orders) if o.exam_id == order.exam_id) is order)


def practice_report(case, entry, *, declining=False, rescued=False):
    from .specialty_curriculum import has_course
    if has_course(case):
        from .immersive import COMPANIONS, longitudinal_report
        companion = COMPANIONS.get(case.case_id) if case.version == 6 else None
        if companion and entry.name == companion[0]:
            return companion[1]
        linked = longitudinal_report(case.case_id, entry.name, declining, rescued)
        if linked:
            return linked
    if rescued and not case.source_case_id and case.version in (3, 4, 5, 6):
        changed = AFTER_RESCUE.get(case.case_id, {}).get(entry.name)
        if changed:
            return changed
    import re
    if declining and not case.source_case_id:
        changed = AFTER_DECLINE.get(case.case_id, {}).get(entry.name)
        if changed:
            return changed
    from .clinical_practice import current
    if current(case):
        linked = {
            "SP-5016": {"血气分析": "复测血氧较前改善，仍需结合呼吸情况复评" if rescued else "动脉血氧分压降低"},
            "SP-28": {"血气分析": "乳酸升高，需结合酸碱指标及灌注情况评估"},
        }.get(case.case_id, {})
        if entry.name in linked:
            return linked[entry.name]
    related = RELATED.get(case.case_id, {}) if not case.source_case_id else {}
    if entry.name in related:
        return related[entry.name]
    profile = re.search(r"(\d+)岁(男|女)", case.target_population)
    if profile:
        age, sex = int(profile[1]), profile[2]
        if entry.name in {"输卵管造影", "妊娠试验"} and (sex == "男" or age < 10):
            return "不适用，未实施该项检查"
        if age < 6 and entry.name == "肺功能":
            return "不适用，常规用力呼气检查需配合，需另选适龄方法"
        if age < 18 and entry.name in {"血常规", "血气分析", "心电图", "肾功能", "肝功能", "血脂", "凝血功能", "电解质", "甲状腺功能"}:
            return entry.name + "：本次检测指标在同龄参考范围内"
    if entry.name == "妊娠试验" and case.case_id in {"SP-0502","SP-0503","SP-0602"}:
        return "尿 hCG 定性阳性"
    if entry.name == "输卵管造影" and ("男" in case.target_population or case.case_id in {"SP-0502","SP-0503","SP-0602"}):
        return "不适用，未实施造影"
    from .clinical_practice import observations
    from .immersive import CORE
    if current(case) or (case.version == 6 and not case.source_case_id and case.case_id in CORE):
        baseline = observations(case, entry.name)
        if baseline:
            return baseline
    if profile and age >= 18 and entry.name == "血常规":
        hb = 147 if sex == "男" else 130
        return REFERENCE_REPORTS[entry.name].replace("135 g/L", f"{hb} g/L")
    return REFERENCE_REPORTS[entry.name]
