from __future__ import annotations

import re
from dataclasses import dataclass

from .disclosure import (
    DISEASE_ALIASES, REST_RELIEF, asks_about_rest_only, detail_requirement, detect_intents,
    FOCUSED_DETAILS, focused_detail, focused_history_topic, independent_history_questions, normalize,
)
from .models import Fact


@dataclass(frozen=True)
class FactFragment:
    fact_id: str
    atom_id: str
    content: str
    subject_prefix: str | None = None


_BOUNDARY = re.compile(r"[，,。；;]+")
_CONNECTOR = re.compile(r"^(?:也|并且|而且|同时|以及|另外|还|并)\s*")
_ADDITIVE_NEGATION = re.compile(r"^(.{1,8})也(?=(?:没有|没|未|无))")
_ALTERNATIVE = re.compile(r"(或或者|或者|或|和|及|与)")
_DISCOVERY_AFTER = re.compile(r"^(.*?发现)后(?=(?:马上|立即|随即|很快))(.+)$")
_PUNCTUATION = "，,。；;、 "
_OPERATION_QUERY = re.compile(r"手术|开刀|开过刀")
_TRAUMA_QUERY = re.compile(r"外伤|受(?:过)?伤|摔|撞")
_LOCATION_CONTENT = re.compile(
    r"胸口|胸部|左胸|右胸|腹部|肚脐|上腹|下腹|右下腹|左下腹|腰|后背|肩|上肢|手臂|头部|头痛|腿|心前区"
)
_TRIGGER_CONTENT = re.compile(r"休息|活动|运动|走路|进食|受凉|着凉|感冒|发烧|感染|发作|诱因|当时")
_TIME_CONTENT = re.compile(r"\d+(?:\.\d+)?\s*(?:点|分钟|小时|天)|凌晨|清晨|上午|下午|昨晚|昨天|今天|前天|半小时前|一小时前")
_TEMPERATURE_VALUE = re.compile(r"\d+(?:\.\d+)?\s*(?:℃|度)")
_THIRST_CONTENT = re.compile(r"口渴|喝.{0,2}水|多饮|饮水")
_GENERAL_CONDITION_QUERY = re.compile(
    r"既往史|(?:以前|之前|过去|既往|平时|从前)(?:都|还)?(?:有过|得过|患过|有)?(?:哪些|什么|啥)(?:疾病|病|毛病)"
    r"|(?:基础病|慢性病|老毛病)(?=$|[吗呢么？?，,。；;和、]|有哪些|是什么)"
)
_FAMILY_SUBJECT = re.compile(r"我(?:父母|父亲|母亲|爸爸|妈妈|爸|妈|哥哥|姐姐|弟弟|妹妹|兄弟|姐妹)|家里人|家人|家族|父母|父亲|母亲|爸爸|妈妈|爸|妈|哥哥|姐姐|弟弟|妹妹|兄弟|姐妹|亲戚")
_FAMILY_DETAIL = re.compile(r"病|身体|健康|患|得过|疾病|冠心病|糖尿病|中风")
_FAMILY_BROAD_QUERY = re.compile(r"家族史|(?:家族|家里人|家人).{0,8}(?:什么|哪些|啥)?(?:病|疾病|身体|健康)|(?:什么|哪些|啥).{0,4}(?:家族|家里人|家人).{0,8}(?:病|疾病)")
_FAMILY_TOPIC_TERMS = ("类似", "相似", "相同", "一样", "高血压", "糖尿病", "冠心病", "心脏病", "中风", "卒中", "结核", "癌")
_SUBJECT_RESET = re.compile(r"^(?:路上|途中|回家后|我自己|患者|本人)")


def _content_triggers(text: str, triggers: list[str]) -> list[tuple[int, str]]:
    normalized = normalize(text)
    matches = []
    for trigger in triggers:
        needle = normalize(trigger)
        if needle:
            start = normalized.find(needle)
            if start >= 0:
                matches.append((start, needle))
    return sorted(matches)


def _split_alternatives(clause: str, triggers: list[str]) -> list[str]:
    for match in _ALTERNATIVE.finditer(clause):
        left = clause[:match.start()].rstrip()
        right = clause[match.end():].lstrip()
        left_hits = _content_triggers(left, triggers)
        right_hits = _content_triggers(right, triggers)
        if not left_hits or not right_hits:
            continue
        left_term_start, _ = left_hits[-1]
        shared_scope = left[:left_term_start]
        if not shared_scope.strip():
            continue
        return [
            _ADDITIVE_NEGATION.sub(r"\1", left),
            _ADDITIVE_NEGATION.sub(r"\1", shared_scope + right),
        ]
    return [clause]


def _split_clause(clause: str, triggers: list[str], field: str) -> list[str]:
    discovery = _DISCOVERY_AFTER.match(clause)
    pieces = [discovery.group(1), discovery.group(2)] if discovery else [clause]
    expanded: list[str] = []
    for piece in pieces:
        if "放射" in field:
            expanded.append(piece)
        else:
            expanded.extend(_split_alternatives(piece, triggers))
    return expanded


_GROUPED_NEGATIVES = {
    "没有发烧、咳嗽": ("发烧", "咳嗽"),
    "没有咳嗽、胸闷": ("咳嗽", "胸闷"),
    "没有头晕、心慌": ("头晕", "心慌"),
    "没有心慌、头晕": ("心慌", "头晕"),
    "没有胸痛、胸闷、心慌": ("胸痛", "胸闷", "心慌"),
    "没有恶心呕吐、拉肚子": ("恶心", "呕吐", "拉肚子"),
    "没有头痛头晕": ("头痛", "头晕"),
    "没有心慌、头痛头晕": ("心慌", "头痛", "头晕"),
}
_SYMPTOM_QUERY = {
    "发烧": r"发烧|发热|烧不烧|体温高",
    "咳嗽": r"咳",
    "胸痛": r"胸(?:口|部)?(?:痛|疼)",
    "胸闷": r"胸(?:口|部)?(?:发)?闷",
    "心慌": r"心慌|心悸",
    "恶心": r"恶心|反胃|想吐",
    "呕吐": r"呕吐|(?<!想)吐",
    "拉肚子": r"腹泻|拉肚子|拉稀",
    "头痛": r"头痛|头疼",
    "头晕": r"头晕|头昏|晕眩",
}


def fact_fragments(fact: Fact) -> list[FactFragment]:
    """Split a stored fact into deterministic, source-derived answer atoms."""
    if fact.answer_as_unit:
        return [FactFragment(fact.fact_id, f"{fact.fact_id}#a1", fact.content.rstrip("。"), None)]
    clauses = [part.strip(_PUNCTUATION) for part in _BOUNDARY.split(fact.content) if part.strip(_PUNCTUATION)]
    atoms: list[tuple[str, str | None]] = []
    subject_scope: str | None = None
    for clause in clauses:
        if _SUBJECT_RESET.match(clause):
            subject_scope = None
        explicit_subject = _FAMILY_SUBJECT.search(clause)
        if explicit_subject:
            subject_scope = explicit_subject.group(0)
        for piece in _split_clause(clause, fact.disclosure_triggers, fact.field):
            piece_subject = _FAMILY_SUBJECT.search(piece)
            if piece_subject:
                subject_scope = piece_subject.group(0)
            cleaned = _CONNECTOR.sub("", piece).strip()
            if cleaned:
                atoms.append((cleaned, subject_scope))
    fragments = []
    for index, (atom, subject) in enumerate(atoms, 1):
        key = f"{fact.fact_id}#a{index}"
        # Keep the numbering of following clauses and recognize legacy parent IDs.
        if atom in _GROUPED_NEGATIVES:
            for n, symptom in enumerate(_GROUPED_NEGATIVES[atom], 1):
                fragments.append(FactFragment(fact.fact_id, f"{key}.{n}", "没有" + symptom, subject))
        else:
            fragments.append(FactFragment(fact.fact_id, key, atom, subject))
    return fragments


def atom_keys(key: str) -> set[str]:
    """A pre-split event disclosed the entire group, never the reverse."""
    return {key, key.rsplit(".", 1)[0]} if "." in key.partition("#a")[2] else {key}


def _family_topic_matches(question: str, fragment: FactFragment, fact: Fact) -> bool:
    has_family_subject = bool(_FAMILY_SUBJECT.search(fragment.content) or fragment.subject_prefix)
    if not has_family_subject:
        return False
    query = normalize(question)
    content = normalize(fragment.content)
    if "中风" in query and "中过风" in content:
        return True
    if any(term in query for term in ("类似", "相似", "相同", "一样")):
        if any(term in content for term in ("类似", "相似", "相同", "一样")):
            return True
        if any(term in "".join(atom.content for atom in fact_fragments(fact))
               for term in ("类似", "相似", "相同", "一样")):
            return False
        return bool(re.search(r"冠心病|高血压|糖尿病|中(?:过)?风|卒中|结核|癌|心脏病", content))
    if any(term in query and term in content for term in _FAMILY_TOPIC_TERMS):
        return True
    return bool(_FAMILY_BROAD_QUERY.search(question) and _FAMILY_DETAIL.search(fragment.content))


def fragment_matches_question(question: str, fragment: FactFragment, fact: Fact, *, continuing_topic: bool = False) -> bool:
    if "." in fragment.atom_id.partition("#a")[2]:
        return not _FAMILY_SUBJECT.search(question) and bool(
            re.search(_SYMPTOM_QUERY[fragment.content[2:]], question)
        )
    from .disclosure import SIBLING_HEALTH, _clean, sibling_terms
    siblings = SIBLING_HEALTH.fullmatch(_clean(question))
    if siblings:
        return any(t in (fragment.subject_prefix or "") + fragment.content for t in sibling_terms(siblings[1]))
    if asks_about_rest_only(question):
        return REST_RELIEF.search(fragment.content) is not None
    _, question_intents, question_canonicals = detect_intents(question)
    topics = set(question_intents)
    content = fragment.content
    if topics == {"urine"} and fact.field == "泌尿症状":
        pain = re.search(r"尿痛|(?:排尿|小便)(?:时|的时候)?(?:有没有|会不会|会)?(?:疼|痛)", question)
        blood = re.search(r"血尿|(?:小便|尿).{0,3}血", question)
        if pain or blood:
            return bool((pain and "尿痛" in content) or (blood and "血尿" in content))
    if topics == {"bowel"} and fact.field == "排便" and re.search(r"拉肚子|腹泻|拉稀", question):
        return bool(re.search(r"拉肚子|腹泻|拉稀", content))
    if "hemoptysis" in topics and topics <= {"hemoptysis", "cough"} and not re.search(
        r"颜色|什么色|咳嗽|痛|疼|多少", question
    ):
        if fact.field == "咳嗽咳痰":
            return False
        if fact.field == "咯血" and "血丝" in question and not re.search(r"咳血|咯血", question):
            return "血丝" in content
    if fact.field == "咳嗽咳痰" and topics <= {"cough", "chest_pain"} and re.fullmatch(
        r"(?:请问)?(?:您|你)?咳嗽?(?:时|的时候|起来)?(?:胸口|胸部)?(?:会不会|会|有没有)?(?:疼|痛)(?:吗|不疼|不痛)?", _clean(question)
    ):
        return bool(re.search(r"疼|痛", content))
    # Cough can describe what provokes chest pain without being the symptom asked about.
    if fact.field == "咳嗽咳痰" and "cough" in topics and re.search(r"胸(?:口|部)?(?:疼|痛)", content):
        return "chest_pain" in topics or bool(re.search(r"胸(?:口|部)?(?:会不会|会|有没有|是否会)(?:痛|疼)", question))
    if fact.field == "咳嗽咳痰" and re.search(r"痰.{0,5}(?:颜色|什么色)", question) and not re.search(
        r"痛|疼|伴随|其他", question
    ):
        return "痰" in content and "色" in content
    if "prior_episode" in topics and not re.search(r"这次|现在|今天", question):
        if "冬天" in question and "咳" in question:
            return "冬天" in content and "咳" in content
        if re.search(r"胸(?:口)?(?:发)?闷", question) and not re.search(r"痛|疼", question):
            return fact.field == "既往发作" and "闷" in content
    # A named symptom can be the subject of a relief question, not a second request.
    if topics == {"breath", "modifiers"} and re.fullmatch(
        r"(?:那|请问|那请问)?(?:您|你)?休息(?:时|后|以后)(?:气短|喘气?|呼吸困难)"
        r"(?:有没有|会不会|会|能)?(?:好一点|好些|缓解|减轻)(?:了)?(?:吗|呢)?", _clean(question)
    ):
        return REST_RELIEF.search(content) is not None and bool(re.search(r"气短|喘|呼吸困难", fact.content))
    if "modifiers" in topics and re.search(r"一阵一阵|阵发|间断", question) and not re.search(
        r"加重|缓解|活动|走路|休息|姿势|好一点|减轻|更疼|更痛|咳嗽", question
    ) and fact.field == "缓解因素":
        return bool(re.search(r"持续|阵发|间断|一阵一阵", content))
    if topics == {"exposure"} and "外地" in question and not re.search(r"接触|家人|禽|动物", question):
        return "外地" in content
    if topics == {"nausea"} and re.search(r"恶心|反胃|想吐", question) and not re.search(r"(?<!想)吐", question):
        return bool(re.search(r"恶心|反胃|想吐", content))
    if "nausea" in topics and topics <= {"nausea", "sweat"} and fact.field in {"伴随症状", "消化道症状"} and "吐" in question and re.search(r"恶心|反胃|想吐", content) and not re.search(r"恶心|反胃|想吐", question):
        return False
    if topics == {"nausea"} and "吐" in question and not re.search(r"恶心|反胃|想吐", question):
        return "吐" in content
    if topics == {"general"} and "睡" in question and not re.search(r"体重|瘦|胖|精神|乏力", question):
        return "睡" in content
    if topics == {"smoking"} and re.search(r"(?:几|多少)年", question) and not re.search(r"包|根|每天|一天", question):
        return "年" in content and "烟" in content
    if topics == {"smoking"} and re.search(r"几根|几包|多少|一天|每天", question) and "年" not in question:
        if any(unit in fact.content for unit in ("包", "根")):
            return bool(re.search(r"包|根", content))
    if "prior_care" in topics and re.search(r"谁陪|陪.{0,2}来|跟谁来", question) and fact.field == "就诊经过":
        return "陪" in content
    # Clock time and how certain the patient is are separate pieces of history.
    if "onset" in topics and fact.field == "起病时间":
        certainty = r"记得|记不|记清|确定|肯定|清楚吗"
        if re.fullmatch(r"(?:我)?(?:(?:还)?记得(?:很)?清楚|记不清(?:楚)?|不确定)(?:了)?", content):
            # An explicit request for precision includes the patient's confidence.
            return bool(re.search(certainty + r"|具体|确切|准确", question))
        if topics == {"onset"} and re.search(certainty, question) and not re.search(
            r"几点|何时|什么时候|多久|哪天|多长时间", question
        ):
            return False
    if "fever" in topics and fact.field == "发热":
        chills = r"怕冷|畏寒|寒战|打寒颤|发冷"
        asks_chills = bool(re.search(chills, question))
        asks_temperature = bool(re.search(r"体温|最高|多少度|几度|温度", question))
        if asks_chills or asks_temperature:
            if re.search(chills, content):
                return asks_chills
            if _TEMPERATURE_VALUE.search(content):
                return asks_temperature
    if topics == {"neuro"}:
        if fact.field == "症状细节" and re.search(r"右腿|嘴角歪", question):
            return any(word in question and word in content for word in ("手", "腿", "嘴角", "口角"))
        if re.search(r"说话|口齿", question) and not re.search(r"手|脚|腿|胳膊|嘴歪", question):
            return bool(re.search(r"说话|口齿", content))
        if "手" in question and not re.search(r"腿|脚|走路|说话|口角|嘴歪", question):
            return "手" in content or "拿" in content
    if "migration" in question_intents and fact.field == "疼痛部位与转移":
        return bool(re.search(r"一开始|转移", fragment.content))
    if "stairs" in question_intents and re.search(r"爬楼|上楼梯", fragment.content):
        return True
    if "past_history" in question_intents and fragment.content == "既往体健" and "身体" in question:
        return "family" not in question_intents
    if "prior_care" in question_intents and fact.field == "就诊经过" and "120" in fragment.content:
        return bool(re.search(r"送到|送来|怎么来|怎么到|救护车|120", question))
    if "medication" in question_intents and fact.field == "就诊经过" and re.search(
        r"(吃|用|服)(过|了)?(什么|哪些|啥)药", question
    ):
        return "药" in fragment.content
    if topics == {"character"} and fact.field == "疼痛性质" and re.search(r"持续性|间歇性|阵发性", content):
        return True
    if set(question_intents) == {"accompany"} and fact.field in {"伴随症状", "消化道症状"} and re.search(
        r"(别的|其他|其它|什么)(感觉|不舒服|症状)", question
    ):
        return True
    topic = focused_history_topic(question)
    if topic == "contact":
        return fact.field == "流行病学史" and bool(re.search(r"家里|家人|周围|身边", fragment.content))
    if topic == "aggravation":
        return fact.field == "疼痛性质" and "咳嗽" in fragment.content
    if topic == "home_glucose":
        return fact.field == "家测血糖"
    if topic == "usual_insulin":
        return fact.field == "既往史" and "胰岛素" in content
    if topic == "medication_stop":
        return fact.field == "诱因与用药依从" and "胰岛素" in content and "停" in content
    if fact.field == "一般情况":
        if "age" in question_intents and re.search(r"[0-9]+岁", fragment.content):
            return True
        if "name" in question_intents and fragment.content.startswith("我叫"):
            return True
        if "occupation" in question_intents and re.search(r"上班|退休|出租车|学生|教师", fragment.content):
            return True
    if not question_intents:
        return False
    _, fragment_intents, _ = detect_intents(fragment.content)

    query = normalize(question)
    content = normalize(fragment.content)
    for intent, canonicals in question_canonicals.items():
        if intent == "character" and fact.field == "背部疼痛" and not re.search(r"后背|背部", question):
            continue
        if intent == "radiation" and not re.search(r"放射|窜|传到|牵扯|跑到|扩散|蔓延", content):
            continue
        if intent == "fever" and "onset" in question_intents and not re.search(
            r"体温|最高|多少度|几度|寒战|打寒颤|发冷|怕冷", question
        ):
            continue
        if intent == "surgery":
            asks_surgery = bool(_OPERATION_QUERY.search(question))
            asks_trauma = bool(_TRAUMA_QUERY.search(question))
            atom_surgery = bool(_OPERATION_QUERY.search(fragment.content))
            atom_trauma = bool(_TRAUMA_QUERY.search(fragment.content))
            if asks_surgery or asks_trauma:
                if asks_surgery and atom_surgery or asks_trauma and atom_trauma:
                    return True
                continue
        if intent == "named_disease" and "named_disease" in fragment_intents:
            # A follow-up can continue the disease-history topic; a direct question names a specific disease.
            if continuing_topic or any(pattern.search(question) and pattern.search(fragment.content)
                                       for pattern, _ in DISEASE_ALIASES):
                return True
            continue
        if (
            intent == "past_history" and "既往史" in fact.field
            and _GENERAL_CONDITION_QUERY.search(question) and "family" not in question_intents
            and not fragment.subject_prefix and fragment_intents == ["named_disease"]
            and fragment.content.startswith(("有", "患有", "确诊"))
        ):
            return True
        if intent == "location" and _LOCATION_CONTENT.search(fragment.content):
            return True
        if intent == "trigger" and _TRIGGER_CONTENT.search(fragment.content):
            return True
        if intent == "onset" and _TIME_CONTENT.search(fragment.content):
            return True
        if intent == "thirst" and _THIRST_CONTENT.search(fragment.content):
            return True
        if intent == "fever" and re.search(r"多少度|几度|体温多少|温度", question) and _TEMPERATURE_VALUE.search(fragment.content):
            return True
        if intent in fragment_intents:
            return True
        if intent == "family" and _family_topic_matches(question, fragment, fact):
            return True
        if any(
            normalize(trigger) in content and normalize(trigger) in query
            for trigger in fact.disclosure_triggers
        ):
            return True
        if any(normalize(word) in content for word in canonicals if len(normalize(word)) > 1):
            return True
    return False


def select_answer_fragments(
    question: str,
    candidates: list[Fact],
    already_answered_atom_ids: set[str] | None = None,
) -> list[FactFragment]:
    """Project adapter-selected facts to source atoms asked on this turn."""
    topic = focused_history_topic(question)
    if topic in FOCUSED_DETAILS:
        return [atom for fact in candidates for atom in fact_fragments(fact)
                if focused_detail(topic, fact.field, atom.content, source=fact.content)]
    parts = independent_history_questions(question)
    if parts:
        # Keep the adapter's selection and de-duplicate overlapping source atoms.
        selected = {f.atom_id: f for part in parts
                    for f in select_answer_fragments(part, candidates, already_answered_atom_ids)}
        return list(selected.values())
    opening, intents, _ = detect_intents(question)
    answered = already_answered_atom_ids or set()
    evidence = detail_requirement(question)
    result: list[FactFragment] = []
    for fact in candidates:
        fragments = fact_fragments(fact)
        # Single-topic lines already authorized by classify_turn.
        if fact.answer_as_unit and not evidence:
            result.extend(fragments)
            continue
        if evidence:
            fragments = [fragment for fragment in fragments if evidence.search(fragment.content)]
        if opening:
            result.extend(fragments)
            continue
        if not intents:
            result.extend(fragment for fragment in fragments if atom_keys(fragment.atom_id).isdisjoint(answered)
                          and ("." not in fragment.atom_id.partition("#a")[2]
                               or fragment_matches_question(question, fragment, fact)))
            continue
        matched = [fragment for fragment in fragments if fragment_matches_question(question, fragment, fact)]
        if matched:
            result.extend(matched)
    return result


def render_fragments(fragments: list[FactFragment]) -> str:
    if not fragments:
        return ""
    text = ""
    for fragment in fragments:
        if text and not text.endswith(("。", "！", "？", "!", "?", "…")):
            text += "，"
        content = fragment.content
        if fragment.subject_prefix and fragment.subject_prefix not in content and fragment.subject_prefix not in text:
            content = fragment.subject_prefix + content
        text += content
    if not text.endswith(("。", "！", "？", "!", "?", "…")):
        text += "。"
    return text
