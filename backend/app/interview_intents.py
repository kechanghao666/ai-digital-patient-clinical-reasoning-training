"""Resolve colloquial topics to existing prompts, never to an answer or score."""
import re


def clarify_topics(question, case, state):
    """Retain every unmatched clause. Never introduce a new candidate fact directly."""
    if len(question) > 250:
        return question
    facts = {f.fact_id: f for f in case.facts if f.current and f.patient_known is not False}
    last = state.events[-1] if state.events else None
    previous = last.result.get("fact_ids", []) if last and last.payload.get("question") else []
    text = question.strip("？?。！! ")
    if len(previous) == 1 and previous[0] == "f_allergy" and re.fullmatch(
            r"(当时|那次|后来|吃完|用完|人|你|您|是|都|有|身体)*(什么反应|啥反应|怎么了|怎么样了|怎么个不舒服)[呢吗啊]?", text):
        return "有药物过敏吗"
    if re.fullmatch(r"(我知道|我能理解|我理解|知道|理解)(你|您)?(有点|很|挺)?(害怕|紧张|担心|着急)[，, ]*(咱们|我们)?(慢慢来|慢慢说|不着急|别着急)[吧啊]?", text):
        return "我理解，别着急"

    explicit = {t for f in facts.values() if f.fact_id.startswith(("story_", "f_context", "f_followup"))
                for t in f.disclosure_triggers}

    def rewrite(part):
        if part.rstrip("吗呢啊呀") in explicit:
            return part
        if re.search(r"家里|家人|父母|爸爸|妈妈|父亲|母亲|亲属|爱人|兄弟|姐妹", part):
            return part
        if "f_meds" in facts and "f_allergy" in facts and re.fullmatch(
                r"(?:有没有|有没|平时|你|您|有)*(?:药物)?过敏(?:和|还有|或|跟)(?:平时)?(?:在)?(?:用药|吃药|吃什么药|用什么药)[呢吗]?", part):
            return "有药物过敏吗，平时吃什么药"
        if re.search(r"(?:药|针).{0,8}(碰不得|用不得|吃不得|不能碰|不能用|不能吃)|(?:碰不得|吃不得|不能碰).{0,4}药", part):
            return "药物过敏"
        if re.search(r"(最怕|最担心|最放心不下|最担忧|最挂心)(的是什么|的啥|的是啥|啥|什么|哪件事)", part):
            return "有什么顾虑"
        if re.search(r"[窜串传跑].{0,3}(别处|哪儿|哪里|别的地方|其他地方|别的位置|其它地方)", part) and "f_pain_radiation" in facts:
            return "疼痛会放射到哪里"
        if re.search(r"血压[和跟、及]?血糖", part) and not re.search("多少|数值|测|控制|药", part) and (
                "f_hx_htn" in facts and "f_hx_dm" in facts):
            return "有高血压和糖尿病吗"
        if "冒汗" in part:
            part = part.replace("冒汗", "出汗")
        # Require both a question concept and a matching authored patient detail.
        for pattern, key, cue, target in (
            (r"(?:冰|冷|凉|热)(?:的|水|饮|食物|东西|刺激|一口)", "f_followup", "凉水|冰水|冷饮", "冷热"),
            (r"不(?:咬|吃|嚼)(?:饭|东西|食物|的时候|也)", "f_context", "不咬|不吃|不嚼", "咬合痛"),
            (r"(?:晚上|夜里|夜间|半夜).*(?:厉害|疼|痛|重些|难受)", "f_detail", "夜里|晚上|夜间|半夜", "详细经过"),
            (r"睡得|睡眠|睡着|睡觉|睡好|睡不|睡没", "f_impact", "睡|失眠", "影响生活"),
            (r"(走|爬楼|活动|动一动).*(喘|气短|气不够|呼吸|受影响|气促)", "f_impact", "走|喘|活动|气短", "影响生活"),
        ):
            if key in facts and facts[key].answer_as_unit and re.search(pattern, part) and re.search(cue, facts[key].content):
                return target
        return part

    parts = re.split(r"([，,、；;？?。！!\n]+)", question)
    for i in range(0, len(parts), 2):
        topic = rewrite(parts[i])
        if topic == "冷热" and i+2 < len(parts) and re.fullmatch(
                r"(喝|吞|咽|下去|了|之后|以后|还|会|不会|一直|要|疼|痛|多久|一阵|不|吗|呢)+", parts[i+2]):
            parts[i+2] = topic
        parts[i] = topic
    return "".join(parts)


def review_reason(question, kind, fallback, partial):
    if fallback:
        return "回答校验未通过"
    if partial:
        return "复合问题可能漏答"
    if kind == "unknown":
        return "未识别提问意图"
    if kind == "unconfigured" and re.search(
            r"疼|痛|喘|过敏|忌口|气短|恶心|出汗|睡|胸闷|呼吸|走路|咳|痰|发热|出血|晕|腹泻|血糖|血压|服药|吃药", question):
        return "症状或风险问题未取得信息"
    return ""
