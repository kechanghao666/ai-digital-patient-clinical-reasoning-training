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

    # Interpret only complete clauses, so relatives, dosages and time qualifiers
    # cannot silently change the subject. These are prompts, not patient facts.
    prior = last.result.get("answer", "") if last and last.payload.get("question") else ""
    insulin_context = "胰岛素" in prior and not re.search("家人|父亲|母亲|爸|妈|哥哥|姐姐", prior)
    if "f_pain_onset" in facts and re.fullmatch(
            r"(?:你|您|请问|这次){0,4}(?:胸口|胸部)(?:不舒服|疼|痛)[，, ]?(?:当时|那会儿|是){0,3}"
            r"在?(?:干活|运动|活动|走路)(?:的|时候|时|起|开始|发作){0,5}还是"
            r"在?(?:休息|歇着|坐着)(?:时|的时候|起|开始|发作|的|吗|呢){0,6}", text):
        return "胸痛发作时在做什么"
    if insulin_context and re.fullmatch(
            r"(?:那|最近|这两天|这几天|有没有|有没|有){0,3}(?:漏打|停打|断过|漏过)[，, ]*"
            r"(?:停|断|漏打)(?:有|了)?(?:几天|多久|多少天)(?:了|呢|吗){0,3}", text):
        return "胰岛素停了几天"

    def rewrite(part):
        simple = re.sub(r"^(?:我问的是|我想问|请问|那|你|您|自己|这次|最近|这几天|这两天)+", "", part.strip()).rstrip("呀啊吗呢吧啦嘛哈？?")
        # A pressure sensation describes the quality of pain, not the
        # effect of pressing the painful area or an actual crush injury.
        if "f_pain_character" in facts and re.fullmatch(
                r"(?:胸口|胸前|胸部)?(?:[疼痛]的?感觉|[疼痛]起来|[疼痛]的?时候|感觉)?"
                r"(?:是|是不是|有没有|就)?(?:像是?|好像|仿佛)(?:有|被)?"
                r"(?:什么|啥|有东西|一块|块|个)?(?:东西|石头|大石头|重物)?"
                r"(?:在胸口|在胸前)?压(?:住|着|在胸口)(?:了|一样|似的|的感觉)*", simple):
            return "怎么个疼法"
        if re.fullmatch(r"(?:平时|平常)?(?:一天|每天)(?:大概|一般|通常|能|要|会){0,3}(?:抽|吸)(?:多少|几)(?:根|支|包)?烟", simple):
            return "每天抽多少烟"
        if re.fullmatch(r"(?:一)?咳嗽?(?:一下|时|的时候|起来|以后)?(?:肚子|腹部|右下腹)(?:是不是|会不会|会|就)?(?:更疼|更痛|疼得更厉害|更难受)", simple):
            return "咳嗽时肚子疼会加重吗"
        if re.fullmatch(r"(?:有没有|有没|有|是否)?咳(?:出来|出|过|了){1,3}(?:过)?(?:血|血丝)(?:来|没|过|没有)?", simple):
            return "痰里有血丝吗" if "血丝" in simple else "有没有咯血"
        if re.fullmatch(r"(?:发病|生病|不舒服)(?:后|以后|之后|以来)(?:有没|有没有|有)?(?:吃|用|服|打)(?:过|了)?抗(?:生素|菌药)(?:没有|没)?", simple):
            return "用过抗生素吗"
        if re.fullmatch(r"(?:近来|近一个月|这一个月|这个月)?(?:体重)?(?:轻|瘦|掉|减轻|下降)(?:了)?(?:多少|几)(?:斤|公斤|千克)", simple):
            return "体重瘦了多少"
        if re.fullmatch(r"(?:在)?家里?(?:自己)?(?:测|量)(?:出来|过|了|的)*血糖(?:的|结果|读数|数值|显示|是|有)*(?:什么|多少|多高|多少了)", simple):
            return "血糖仪显示多少"
        if re.fullmatch(r"(?:打|用|注射|使用)?胰岛素(?:打了?|用了?|有|得有){0,3}(?:几年|多少年|多久|多长时间)了?", simple):
            return "打胰岛素多久"
        if insulin_context and re.fullmatch(r"(?:有没有|有没|有)?(?:漏打|断了|停打|停了)(?:过|几天|多久|多少天|了|没){0,3}", simple):
            return "胰岛素停了几天"
        if re.fullmatch(r"(?:最早|开始|刚开始|起初|一开始)(?:肚子|腹部)?[疼痛](?:的)?(?:地方|位置|部位)(?:跟|和|与)现在(?:是|还|的|在|一样|相同|同一|一个|地方|不|吗){1,8}", simple):
            return "腹痛位置有转移吗"
        if re.fullmatch(r"(?:走路|活动|走动)(?:时候|的时候|时|后)?(?:肚子|腹部)?[疼痛](?:会|有没有|会不会)?(?:加重|更明显|厉害些)", simple):
            return "活动会加重疼痛吗"
        if "f_onset_time" in facts and re.fullmatch(
                r"(?:是|从)?(?:啥时候|什么时候|几时|几点钟?)开始(?:说话|讲话|说)(?:含糊|不清楚?|不利索)的?", simple):
            return "准确发病时间是几点"
        if re.fullmatch(r"(?:说话|讲话|说)(?:含糊|不清楚?|不利索)(?:是|从|在|大概){0,3}(?:几|多少)点(?:钟)?(?:开始|发生|出现)的?", simple):
            return "准确发病时间是几点"
        if re.fullmatch(r"(?:一动|活动|动一动|走路|走几步|走动)(?:起来|一下|会不会|会|就|的时候|时|是不是)*(?:更|还|加重|疼|痛|得|厉害|重|些|凶|一点|吗)+", simple) and re.search("疼|痛", simple):
            return "活动会加重疼痛吗"
        if re.fullmatch(r"(?:上大号|大号|大便|排便|拉的屎|拉的)(?:有点|很|是|会不会|是不是)?(?:稀不稀|稀|稀的|拉稀|稀了)", simple):
            return "有没有腹泻"
        if re.fullmatch(r"(?:是)?哪(?:一)?(?:只|个|边的|侧的)?手(?:抓|拿|握)(?:不住|不了|不稳|不起)(?:东西|物品)?", simple):
            return "哪只手拿不住东西"
        if re.fullmatch(r"(?:最高|发|体温|烧|到|有|过|了|达|曾经|得|最厉害时){1,10}(?:几|多少)度了?", simple) and re.search("发烧|烧|体温", simple):
            return "最高体温是多少"
        if re.search("家族|家里|家人|亲属|亲戚", part) and re.search("卒中|中风", part):
            return re.sub("脑?卒中", "中风", part.replace("亲属", "亲戚"))
        if re.fullmatch(r"(?:是)?(?:胸口|胸部)?[疼痛](?:的?时候|时|起来|那会儿)(?:身上|有没有|有没|会不会|会|有)*(?:出汗|冒汗|冒冷汗|出冷汗)(?:了|没|没有)*", simple):
            return "有没有出汗"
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
            r"疼|痛|喘|过敏|忌口|气短|恶心|出汗|睡|胸闷|呼吸|走路|咳|痰|发热|出血|晕|腹泻|血糖|血压|服药|吃药|胰岛素|剂量|漏打|停药|停打|断药|血糖仪", question):
        return "症状或风险问题未取得信息"
    return ""
