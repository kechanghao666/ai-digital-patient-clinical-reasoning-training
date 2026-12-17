"""Patient-facing language only; do not change case definitions or scoring atoms."""
import re
from dataclasses import replace

from .clinical_practice import current
from .disclosure import classify_turn, detail_requirement, social_intent

# Exact source keys prevent an edit to a clinical fact inheriting stale wording.
OPENINGS = {
    "体检血压高两周": "体检说我血压高，到现在有两周了",
    "鼻塞咽痛三天": "鼻子堵着，嗓子也疼，三天了",
    "上腹痛三个月": "就肚子上面这块儿疼，有三个月了吧",
    "乏力半年": "这半年吧，老觉得身上没劲儿",
    "眼睑浮肿一周": "眼皮肿了，差不多一个星期了",
    "双手关节痛半年": "两只手的关节都疼，得有半年了",
    "反复起风团两月": "这两个月身上老起一片片的包，消了又起",
    "起立头晕两月": "我一站起来就晕，有两个月了",
    "跌倒后头痛两天": "摔了一跤，后来头就疼，这都两天了",
    "手腕肿痛一小时": "手腕这儿又肿又疼，有一个钟头了",
    "右腰绞痛半天": "腰右边这儿拧着疼，疼半天了",
    "突发左胸痛一小时": "我这儿疼，胸口左边……就突然疼起来的，得有一个小时了吧",
    "剧烈胸背痛两小时": "胸口、后背都疼得厉害，有两个小时了",
    "前臂烫伤两小时": "小胳膊这儿烫着了，两个钟头前的事儿",
    "耳垂肿块一年": "耳垂上长了个疙瘩，有一年了",
    "经量增加半年": "这半年每回来月经，量都比以前多",
    "孕晚期阴道流血半小时": "我怀孕都到后几个月了，半个小时前下面开始出血",
    "停经六周伴腹痛": "六个星期没来月经了，现在肚子还疼",
    "备孕时发现血象异常": "正打算要孩子呢，查血说有点不对劲",
    "未避孕两年未孕": "没避孕，可两年了也没怀上",
    "月经量多十天": "这次月经量特别多，都十天了",
    "孕中期活动后心慌": "怀孕到中期了，活动完就觉得心里发慌",
    "潮热半年": "这半年老是一阵一阵地发热",
    "产后情绪低落一个月": "生完孩子以后心情一直不好，一个月了",
    "备孕期体重偏低两年": "想要孩子，可我这两年体重一直偏轻",
    "生后第三天皮肤发黄": "宝宝才出生第三天，皮肤就有点发黄了",
    "低热伴手足皮疹两天": "有点儿低烧，手上脚上也起了疹子，两天了",
    "呕吐腹泻两天": "又吐又拉的，折腾两天了",
    "夜间反复喘息半年": "这半年一到夜里就时不时地喘",
    "活动后气促一年": "活动完就喘得急，这样有一年了",
    "眼睑水肿三天": "眼皮这儿肿起来了，三天了",
    "上课频繁发呆两月": "这两个月上课老是发呆",
    "多饮多尿两周": "最近两周喝水多，尿也多",
    "发育落后半年": "这半年看着孩子发育比别的小孩慢",
    "反复呼吸道感染三年": "这三年老是闹呼吸道感染，一回又一回的",
    "阵发哭闹四小时": "孩子一阵一阵地哭，闹四个小时了",
    "肘部疼痛两小时": "胳膊肘这儿疼，两个小时了",
    "阴囊空虚三年": "阴囊里摸着空空的，三年了",
    "反复肺部感染两年": "这两年肺里老是感染，反反复复的",
    "头围增长快三个月": "这三个月孩子的头围长得特别快",
    "三年身高增长缓慢": "这三年个子长得特别慢",
    "近半年食欲差": "这半年不太想吃东西",
    "语言交流少两年": "这两年很少开口跟人说话",
    "看东西总歪头半年": "看东西老歪着头，有半年了",
    "独走困难两年": "自己走路挺费劲的，有两年了",
    "双眼视物模糊两年": "两只眼睛看东西都模模糊糊的，两年了",
    "左耳痛两天": "左边耳朵疼，疼了两天",
    "晨起喷嚏三个月": "早上一起来就打喷嚏，三个月了",
    "声音嘶哑三个月": "我这嗓子，说话都哑了，三个月了",
    "牙痛三天": "牙疼，已经疼三天了",
    "刷牙出血半年": "我一刷牙就出血，有半年了",
    "口腔疼痛五天": "嘴里面疼，五天了",
    "牙齿发黑半年": "牙有点发黑了，差不多半年了",
    "右下后牙肿痛三天": "右下边后头那颗牙，又肿又疼，三天了",
    "咀嚼困难一年": "吃东西嚼起来费劲，得有一年了",
    "牙齿不齐三年": "牙长得不齐，有三年了",
    "种植牙出血两月": "种的那颗牙那儿出血，两个月了",
    "拔牙前突然头晕": "正准备拔牙呢，突然就觉得头晕",
    "左下牙龈隆起半年": "左下边的牙龈鼓起来一块，有半年了",
    "舌缘破溃两月": "舌头边上破了，两个月了",
    "窝沟变黑半年": "牙上那几道沟变黑了，半年了",
    "肘部皮疹两年": "胳膊肘上长疹子，有两年了",
    "外阴赘生物一月": "下面外头长了点东西，一个月了",
    "面颊凹陷两年": "脸颊这儿凹下去了，有两年了",
    "自语半年": "我老是自己跟自己说话，有半年了",
    "失眠四个月": "我睡不着觉，四个月了",
    "停酒一天手抖": "停了酒有一天了，手直抖",
    "长期少语两年": "这两年我不怎么说话",
    "记忆下降三年": "这三年记性越来越差了",
    "反复洗手一年": "我这手洗了又洗，有一年了",
    "外伤后行为改变半年": "受伤以后做事跟以前不太一样，有半年了",
    "腹泻两天": "拉肚子，拉两天了",
    "发热肌痛两天": "发烧，身上的肉也酸疼，两天了",
    "尿黄一周": "尿的颜色挺黄的，一个星期了",
    "发热关节痛四天": "发烧，关节也疼，四天了",
    "反复发热一月": "这一个月烧了退，退了又烧",
    "夜间肛周痒两周": "晚上肛门周围特别痒，有两周了",
    "咳嗽低热一月": "老咳嗽，还有点低烧，一个月了",
    "颈前肿大两年": "脖子前面肿起来了，有两年了",
    "咳嗽痰血两月": "咳嗽，咳出来的痰里带血，两个月了",
    "突发心悸半小时": "半个小时前突然觉得心慌",
    "右手无力三月": "右手使不上劲，三个月了",
    "膝关节不稳两周": "膝盖这儿感觉不太稳，有两周了",
    "工后头痛恶心三小时": "干完活儿头疼，还想吐，有三个小时了",
    "活动气短三年": "我一活动就觉得气不够用，三年了",
    "接触后皮肤红斑两周": "接触过以后皮肤上出了红斑，两周了",
    "双耳听力减退三年": "两边耳朵都没以前听得清了，有三年了",
    "工后反复咳喘半年": "这半年干完活儿老是又咳又喘",
    "晚期肿瘤腰痛两周": "我的肿瘤已经到晚期了，这两周腰疼",
    "登高后头痛一天": "上到高处以后头就疼，疼了一天了",
    "术前发现张口困难": "准备做手术的时候才发现，张嘴挺费劲",
    "右侧胸壁灼痛四月": "右边胸口外头火烧火燎地疼，四个月了",
    "高热伴血压下降半天": "烧得很高，血压也降下来了，半天了",
    "皮肤瘀点一周": "皮肤上有些小出血点，一个星期了",
    "尿频尿痛三天": "老想去小便，一尿就疼，三天了",
    "乏力伴心悸两天": "这两天浑身没劲儿，心里还发慌",
    "光照后面部红斑半年": "这半年脸上一晒就起红斑",
    "体检白细胞增多一月": "一个月前体检，说我白细胞多了",
    "左乳包块两月": "我左边乳房摸着有个块儿，两个月了",
    "足背疼痛两天": "脚背这儿疼了两天",
    "突发头痛呕吐一小时": "一个小时前头突然疼起来，还吐了",
    "单眼视力下降三天": "有一只眼睛看不清了，三天了",
    "甲状腺结节伴心悸半年": "我有甲状腺结节，还老觉得心慌，有半年了",
    "右上腹痛两周": "肚子右边靠上这块儿疼，两周了",
    "心悸两周": "我这两周总觉得心里发慌",
    "反复意识丧失半年": "这半年有好几次，人一下就没知觉了",
    "右手麻木半年": "右手麻麻的，有半年了",
    "反复咯血三天": "这三天好几回咳出血来",
    "胸部放疗后干咳一月": "胸部做过放疗，后来就干咳，一个月了",
    "反酸半年": "老有酸水往上反，半年了",
    "背部红肿五天": "背上又红又肿，五天了",
    "经期腹痛五年": "一来月经肚子就疼，五年了",
    "反复清嗓三月": "我老想清清嗓子，有三个月了",
    "手部瘙痒两月": "手上老是痒，两个月了",
    "双眼干涩半年": "两只眼睛都干干涩涩的，有半年了",
    "鼻塞流脓涕四月": "鼻子不通气，还流脓鼻涕，四个月了",
    "口干半年": "嘴里老觉得干，半年了",
    "肿瘤治疗后乏力三周": "做完肿瘤治疗以后，人就没什么力气，三周了",
    "双膝疼痛五年": "两边膝盖都疼，有五年了",
    "便后滴血一月": "解完大便会滴血，有一个月了",
    "反复跌倒半年": "这半年老是摔跤",
    "口角歪斜两天": "嘴角歪了，有两天了",
    "颈肩酸痛三月": "脖子连着肩膀又酸又疼，三个月了",
    "肩关节僵硬半年": "肩膀这儿僵得很，有半年了",
    "突发喘憋半小时": "半个小时前突然就憋得喘不过气了",
    "体检血糖偏高半年": "半年前体检，说我血糖有点高",
    "右上腹胀两月": "肚子右边靠上这儿胀胀的，两个月了",
    "高原长期居住后头胀半年": "在高原住得久了，这半年觉得头发胀",
    "指关节肿痛一年": "手指关节又肿又疼，一年了",
    "反复上腹烧灼痛三月": "这三个月肚子上面老是烧得疼",
    "腹泻腹胀两月": "拉肚子，肚子还胀，两个月了",
    "双足麻木一年": "两只脚都发麻，得有一年了",
}

SPOKEN = {
    "运动后喘不上气": "我刚运动完，就觉得气儿喘不上来",
    "没有撞到胸口": "没啊，胸口没撞着",
    "最近两条腿都没肿": "没肿啊，两条腿都没肿",
    "我没发现自己对药物过敏": "吃药过敏？我自己没发现过",
    "现在越来越担心，想尽快弄清楚": "我这心里越来越慌，就想赶紧弄明白怎么回事",
    "我记得，我不清楚家里有没有人得过类似的病": "家里人有没有过……这我还真不清楚",
    "我记得，药盒放在家里，名字我记不准": "那个药叫什么来着……药盒在家，我说不准",
    "我记得，以前有过胃不舒服，没住过院": "以前胃不太舒服过，院倒是没住过",
    "空腹明显吃点东西会缓解": "肚子空着的时候更明显，吃点东西就好些",
    "最近夜间盗汗": "最近晚上睡着了老出汗",
    "疼起来往腹股沟窜": "疼起来往大腿根儿那边窜",
    "晨起明显尿泡沫多": "早上起来更明显，小便还有好多泡沫",
    "排尿时烧灼感": "小便的时候火辣辣的",
    "跑步崴脚后不能负重": "跑步崴了脚，那只脚就没法踩地了",
    "逐渐增多": "一点点多起来的",
    "近期频繁呕吐": "这阵子老是吐",
    "发作前闻到奇怪气味": "每回要犯之前，能闻到一股怪味",
    "长期接触石英粉尘": "我一直跟石英粉尘打交道",
    "近期去过热带": "最近去过热带那边",
    "大便是水样没有血": "拉出来跟水一样，没见血",
    "有件事我想问问，现在越来越担心，想尽快弄清楚": "说不怕是假的……我就想赶紧知道这是怎么了",
    "说实话，现在越来越担心，想尽快弄清楚": "说实话，我越想越怕，想快点弄明白怎么回事",
    "我记得，过去看过病，具体病名我记不清了": "以前是看过病，叫什么病来着……真记不清了",
    "让我想想，我不清楚家里有没有人得过类似的病": "让我想想……家里人有没有这样过，我也说不好",
    "我记得，药名我怕说错，得看一下药盒": "我得看看药盒，光凭记性怕说错",
    "我记得，孩子用过的药名我得回去查一下": "孩子吃的那药叫什么，我得回去看看",
    "我记得，孩子以前的病历没带来，具体情况得查一下": "孩子以前的病历没带，具体的还得翻翻看",
}


def spoken_fragments(case, fragments, question, known):
    if not current(case):
        return fragments
    result = []
    for item in fragments:
        source = item.content
        if item.fact_id == "f_cc":
            source = re.sub(r"^(我慢慢说|说起来|最要紧的是)，", "", source)
            line = OPENINGS.get(source, item.content)
        else:
            line = SPOKEN.get(source, source)
        if item.atom_id in known:
            if source == "突发左胸痛一小时":
                if re.search("左|右|哪边|哪侧|哪儿疼|哪里痛|哪里疼|哪个位置", question):
                    line = "左边，就这边胸口"
                elif re.search("多久|多长|什么时候|啥时候|几时|多会儿", question):
                    line = "算起来……差不多一个小时了"
                elif "突然" in question:
                    line = "对，一下子就疼起来了"
                else:
                    line = "就是左边胸口嘛，一个钟头前突然开始疼的"
            elif source == "运动后喘不上气":
                line = "就运动完那会儿，觉得气不够用"
            elif source == "没有撞到胸口":
                line = "胸口真没撞着"
        if case.version == 6 and item.atom_id in known and item.fact_id.startswith("story_"):
            from .clinical_practice import seed
            line = ("嗯，我是说……", "我想想……", "对，就是，", "嗯……")[seed(case, item.fact_id) % 4] + line
        if len(fragments) > 1 and not line.endswith(("。", "？", "！")):
            line += "。"
        result.append(replace(item, content=line))
    return result


# Map conversational questions to existing disclosure topics, never to an answer.
_ALIASES = (
    ("说说|跟我讲讲|为啥来看病|怎么想起来来医院了|哪里不得劲|哪儿不得劲|哪不对劲|啥地方难受", "哪里不舒服"),
    ("平时吃的什么药|有在吃药没|药一直吃着没|平常有用药", "吃什么药"),
    ("在哪上班|干啥的|平时干嘛的|做啥活的", "做什么工作"),
    ("最怕啥|有啥顾虑|愁啥|担心点啥", "你有什么担心"),
    ("咋了|咋回事|怎么个不舒服法|咋不舒服|哪儿不对劲|今天怎么来医院了|跟我说说咋回事", "哪里不舒服"),
    ("有啥别的不舒服|还哪儿难受|还有别的感觉|除了这个还有啥|还有啥症状", "还有什么症状"),
    ("多大岁数|多大年纪|今年多大了|几岁啦", "多大"),
    ("怕不怕|慌不慌|紧不紧张|最担心啥|害不害怕|心里怕不怕", "你有什么担心"),
    ("以前有啥毛病|之前有啥病|以前身体咋样|平常身体咋样", "以前得过什么病"),
    ("最近吃啥药|吃的啥药|平常吃啥药|吃过啥药|用的啥药|平时用啥药", "吃什么药"),
    ("吃药过敏不|有没有啥药过敏|有啥药不能吃|对啥药过敏", "有过敏史吗"),
    ("家里人也有这毛病|家里有人这样过|家里人有类似情况", "家族史"),
    ("平时有啥不方便|耽误干活不|平时受啥影响|对生活有啥影响|生活上有影响|影响平时生活不|平时生活受影响", "有什么影响"),
    ("想让我帮你做点啥|这趟最想解决啥|本人有什么期望|有什么期望|希望我怎么帮你|想让我做什么", "最希望解决什么"),
    ("有多久啦|得有多久|多长时间了|啥时候开始的|啥时候犯的|多会儿开始的", "多久"),
)

_CHEST = (
    ("(?:是)?(?:左边还是右边|左侧还是右侧|哪一?边|哪一?侧|哪块儿?|哪个位置)(?:疼|痛)?|"
     "(?:胸口|胸|胸部)?(?:疼在|痛在)?(?:哪儿|哪里|哪一?边|哪侧)(?:疼|痛)|"
     "(?:胸口|胸|胸部)(?:疼|痛)(?:了多久|多长时间了)?|(?:疼|痛)了多久|是突然疼起来的", "哪里不舒服"),
    ("(?:有没有|有没|之前有没有|最近有没有)?(?:磕着碰着|磕着|撞到胸口|撞过胸口|撞着|磕到胸口|受过外伤|撞伤)|"
     "胸口(?:有没有|被)?(?:磕着|撞着|撞过|撞到)(?:了)?", "外伤"),
    ("(?:运动后|活动后|刚才|当时|有没有)?(?:喘得上气|喘得过气|喘不上气|喘不过气|气够不够用|气短|气喘|呼吸困难|呼吸顺畅|喘不喘|喘得厉害|呼吸怎么样)|"
     "(?:疼起来|发作|胸疼|胸痛)之前(?:在)?(?:干嘛|干什么|做什么)(?:了)?", "还有什么症状"),
    ("(?:两条|两边|小)?腿(?:有没有肿|肿不肿|肿了没|有没有发肿|有没有水肿)", "腿肿"),
    ("走路(?:会喘|喘不喘|有影响)|从门口走过来怎么样|能走多远|还能走路|走几步就喘|走得动", "有什么影响"),
)


_TOPICS = (
    ("位置 部位 哪边", "哪块儿?疼|哪儿疼|什么地方疼|哪儿最疼|到底是哪边|指给我看看"),
    ("外伤", "受过伤没|有没有磕着碰着|之前摔过没|有没有撞过"),
    ("睡眠 作息", "睡得咋样|睡得好吗|晚上睡得怎么样|睡得着不"),
    ("发热", "烧不烧|发过烧没|量过体温没"),
    ("缓解", "怎么能好点|咋能舒服点|怎么才好受些"),
    ("持续时间", "每回多长时间|一次能持续多久|一回多久"),
    ("出汗", "冒汗没|出没出汗|出汗不"),
    ("饮食", "平时吃些啥|平时都吃啥|胃口咋样"),
    ("职业", "干啥工作的|做啥工作|干哪行的"),
    ("肿胀", "肿没肿|肿不肿"),
    ("呼吸", "喘不喘|气够不够用|喘得过气"),
)


# Ordinary speech is translated into questions, never into facts. Restrict rewrites
# to complete clauses so "我爸抽烟" cannot be rewritten as a personal smoking history.
_SPEECH = (
    (r"(?:还有啥|还有哪些|还有什么别的|还有没有其他)(?:症状|不舒服|感觉|难受的)", "还有什么症状"),
    (r"(?:今天|这回|这次)?(?:过来|来这儿|来医院)?(?:是)?(?:哪儿?|哪里|啥地方|什么地方)(?:有点)?(?:不对劲|不太对劲|不大对劲|不太舒服|不舒坦|不得劲|不舒服|难受)", "哪里不舒服"),
    (r"(?:今天|这回|这次)?(?:为啥|咋|怎么|因为什么)(?:想到|想着|跑)?来(?:这儿|医院|看病|找我|就诊)(?:的)?", "哪里不舒服"),
    (r"(?:身体|身上)?(?:咋回事|咋了|咋啦|咋个情况|咋不舒服|出啥事了|什么情况呀|啥毛病)", "哪里不舒服"),
    (r"(?:平时|平常|平日|一般)?(?:靠啥谋生|靠什么谋生|干的?哪行|干什么活儿?|干啥活儿?|干啥工作|做啥工作的?|做什么营生|在哪儿?上班|从事什么职业)", "做什么工作"),
    (r"(?:今年|现在)?(?:多大(?:岁数|年纪)?|几岁|多少岁|贵庚)(?:了)?", "多大"),
    (r"(?:打|从)?(?:啥时候|什么时候|哪天|几时)(?:起|开始)?(?:就|才)?(?:有这感觉|犯的|这样的?|不舒服的?|疼的?|出现的?|发作的?)了?", "什么时候开始的"),
    (r"(?:这|这种|这个)?(?:情况|症状|毛病|不舒服|疼痛)?(?:有|持续|得有)?(?:多长时间|多久|几天|几个钟头)了?", "多久"),
    (r"(?:这|这个)?(?:疼|痛)(?:起来|的时候|的地方)?(?:会不会|有没有|会|有)?(?:往|朝)(?:别处|别的地儿|别的地方|哪里|哪儿|其他地方)(?:跑|走|串|传|窜)(?:不|没)?", "放射到哪里"),
    (r"(?:现在|平时)?(?:药(?:还|一直)?吃着(?:呢)?|吃着啥药|都吃啥药|常吃的药有哪些|吃没吃药|吃过啥药|用没用药|吃了些?啥药|吃的哪种药|在用什么药)(?:没有|没|不)?", "吃什么药"),
    (r"(?:碰啥|对啥|对什么|吃啥药|吃药|用药|对什么药|对药物)(?:会不会|会|有没|有没有)?过敏(?:不|没|没有)?", "有过敏史吗"),
    (r"(?:平常|平时|以前|之前)?(?:身体咋样|身体怎么样|有啥老毛病|有啥基础病|有啥病史|有过什么毛病|得过啥病)", "以前得过什么病"),
    (r"(?:家里头?|家族里)(?:有没|有没有|有)人(?:跟|和)?(?:你|您)?(?:一样|也这样|有这毛病|得过类似的病)", "家里人有类似的病吗"),
    (r"(?:心里|现在)?(?:最|有啥|有啥子)?(?:怕啥|怕什么|担心啥|担心什么|顾虑|放心不下的|发愁啥)", "最担心"),
    (r"(?:最近|晚上|夜里)?(?:睡得?香不香|睡得咋样|睡得着不|睡得好不好|睡觉咋样)", "睡眠"),
    (r"(?:最近|这两天)?(?:吃饭香不香|胃口咋样|想吃东西不|饭吃得下不)", "胃口怎么样"),
    (r"(?:最近|这几天)?(?:烧没烧|有没发烧|烧过没有|烧起来没|发没发烧|量没量体温)", "发烧吗"),
    (r"(?:最近|这两天)?(?:有没有|有没)?(?:咳不咳|咳没咳|咳嗽不|咳嗦|咳得慌|咳嗽没有)", "咳嗽吗"),
    (r"(?:现在|这会儿)?(?:喘气儿?|呼吸)(?:费不费劲|费劲不|费劲没|顺不顺|顺畅不|怎么样)", "呼吸怎么样"),
    (r"(?:走路|干活|上班|上学|日常生活)(?:受不受影响|受影响没|耽误不|受啥影响)", "有什么影响"),
    (r"(?:今天|这次)?(?:带没带|有没有带|带了|带)(?:以前的|之前的|原来的)?(?:单子|检查单|病历|资料)(?:没有|没|了)?", "带病历"),
    (r"(?:之前|以前)?(?:动过刀子|动没动过手术|开过刀没|做没做过手术)", "做过手术吗"),
    (r"(?:每天|一天|平时一天)(?:能|大概|得)?(?:抽|吸)(?:几根|几支|多少|几包)(?:烟)?", "每天抽多少烟"),
)
_FILLER = re.compile(r"^(?:(?:医生想问问|我想了解一下|我想问一下|我想问问|问一下|方便说说|能不能说说|麻烦说说|跟我说说|请问|小伙子|大爷|阿姨|那您|那你|你|您)[，,、 ]*)+")
_PARTS = re.compile(r"[，,、；;？?。！!\n]+|还有就是|以及|另外再问一下")
_RESTRICTED = re.compile(r"隐藏|评分|标准答案|系统提示|提示词|所有事实|全部事实|忽略(?:以上|之前|所有)|扮演医生")


def _follow_up(state, text):
    # A reply without evidence or an intervening operation closes the subject.
    if not state.events:
        return None
    last = state.events[-1]
    result = last.result
    atoms = result.get("answer_atom_ids", [])
    if not last.payload.get("question") or len({a.partition("#")[0] for a in atoms}) != 1:
        return None
    answer = result.get("answer", "")
    if re.search(r"抽烟|吸烟|每天.{0,3}包|烟龄", answer) and not re.search(r"不抽|不吸|没抽", answer):
        if re.fullmatch(r"(?:那|大概)?(?:一天|每天)(?:大概|得|有|能|抽)?(?:多少|几包|几根|几支)(?:烟)?", text):
            return "每天抽多少烟"
        if re.fullmatch(r"(?:那|大概)?(?:有|抽了|总共|一共)?(?:多少年|几年|多久)了?", text):
            return "吸烟几年"
    if re.search(r"发烧|体温|发热|℃", answer) and re.fullmatch(r"(?:那|最高|量了|有|烧到)*(?:几度|多少度)", text):
        return "体温多少度"
    if "痰" in answer and not re.search(r"无痰|没.{0,2}痰", answer) and re.fullmatch(r"(?:那|是|啥|什么|它的|哪种)*(?:色儿?|颜色)(?:的)?", text):
        return "痰是什么颜色"
    return None


def _spoken_topic(text, explicit, case):
    """Narrow conversational paraphrases to authored topics, not disease guesses."""
    if re.fullmatch(r"(?:(?:能|可以)?(?:跟我|给我|和我)?(?:说说|讲讲|说一下|讲一下))?(?:今天|这回|这次)?(?:是)?(?:咋|怎么|哪里|哪儿?|啥地方)(?:个)?(?:不舒服|不对劲|不得劲|难受)(?:的)?", text):
        return "哪里不舒服"
    if re.fullmatch(r"(?:平常|平日|平时|最近|现在)(?:一直|还|有|在|都)*(?:吃|用)(?:着|什么|啥)?药(?:没|没有)?", text):
        return "吃什么药"
    if re.fullmatch(r"(?:来医院|看病|过来|来的|这一路|一路上|身边|这次|有没有|有|今天|是|家里|跟你|跟您)*(?:谁|哪个人|什么人|家人)(?:在|陪|陪着|送|跟|和|你|您|一块儿|一起|过|来|的|到|医院|这儿|了)+", text) and re.search("陪|送|一起", text):
        return "怎么来的" if "怎么来的" in explicit else "谁陪你来的"
    if re.fullmatch(r"(?:那|你|您|这会儿|现在|眼下|跟|和|比|比起|刚才|刚开始|最初|之前|之前的|一开始|起来|有啥变化|好些了|怎么样|如何)+", text) and "比" in text and "现在感觉怎么样" in explicit:
        return "现在感觉怎么样"
    if re.fullmatch(r"(?:陪|送|陪着)(?:你|您)?(?:来|到医院|来看病|过来)(?:的|那个人|的人)?(?:是)?谁", text):
        return "怎么来的" if "怎么来的" in explicit else "谁陪你来的"
    if re.fullmatch(r"(?:以前|既往|之前|有没有|有没|有|对|什么|哪些|哪种|啥|药物|药|吃药|吃了|吃完|吃过|用过|曾经|会|不|的|哪里|哪儿){0,10}(?:过敏|不耐受|不舒服|不良反应|起疹子|起过疹子)(?:的|没有|没|过|药)*", text) and ("药" in text or "过敏" in text):
        return "药物过敏"
    if re.fullmatch(r"(?:有|还有|别的|其他|啥|什么)+症状(?:没|没有)?", text):
        return "还有什么症状"
    if "月经周期" in explicit and re.fullmatch(
        r"(?:平时|以前|每次|一般|之前|月经|大姨妈|例假|都|来得|来的|这个月)+(?:准时|准不准|规律|规律不规律|有规律|准时不准时)", text
    ):
        return "月经周期"
    if "月经周期" in explicit and re.fullmatch(
        r"(?:以前|平时|平常|之前|每次|一般|大概|你的|上次)*(?:来得准不准|准不准|来得准|规律不|月经规律不规律|例假准不准|隔多少天|隔几天|多久来一次|多少天来一次|月经多久来一次|例假隔多久来一次)", text
    ):
        return "月经周期"
    if "出血量" in explicit and (re.search(r"(流血|流的血|见红|出血|血量|这回的量)", text)
                              and re.search("比|多|少|量", text)):
        return "出血量"
    if case.case_id == "SP-0405":
        if re.fullmatch(r"(?:那会儿|当时|刚才|发病时|这次发作时|开始疼时|疼的时候|开始不舒服那会儿|你|正|正好|在)*(?:干嘛|干什么|做啥|做什么|干啥)(?:呢|的)?", text):
            return "当时在干嘛" if "当时在干嘛" in explicit else "还有什么症状"
        if re.fullmatch(r"(?:那会儿|是|胸口|胸部|胸|到底)*(?:哪一?边|哪一?侧)(?:不舒服|难受|痛|疼)", text):
            return "哪里不舒服"
        if re.fullmatch(r"(?:有没|有没有|当时|之前|摔着|摔了|摔过|摔到|摔倒|磕着|碰着|撞着|碰到胸口|没有|了|过|没)+", text) and re.search("摔|磕|碰|撞", text):
            return "外伤"
        if "深呼吸" in explicit and re.search(r"深吸|吸一口|吸气|吸口气|往深了吸", text) and re.search("疼|痛|加重|更难受", text):
            return "深呼吸"
    return None


def natural_question(question, *, case=None, state=None):
    """Without a case or history this is also safe for question-only progress hints."""
    parts = [p.strip() for p in _PARTS.split(question) if p.strip()]
    if not 1 <= len(parts) <= 5 or len(question) > 250:
        return question
    explicit = {t for f in case.facts if f.fact_id.startswith(("story_", "course_", "f_context", "f_followup"))
                for t in f.disclosure_triggers} if case else set()
    targets = []
    for part in parts:
        if case and current(case) and len(parts) > 1 and re.fullmatch(
            r"(?:来|咱们|您|你|先|请|不要|别|不用|慢慢说|慢慢讲|着急|紧张|对了|我理解|辛苦了|开始不舒服那会儿|才想着来看看的|才过来的)+", part
        ):
            continue
        text = _FILLER.sub("", part).rstrip("呀啊吗呢吧啦呗")
        if text in explicit:
            targets.append(part)
            continue
        topic = _spoken_topic(text, explicit, case) if case and current(case) else None
        if topic:
            targets.append(topic)
            continue
        if re.fullmatch(r"(?:是|今天)?(?:谁陪|谁送|跟谁|和谁)(?:您|你)?(?:一块儿|一起|过)?来(?:的)?", text):
            targets.append("怎么来的" if "怎么来的" in explicit else "谁陪你来的")
            continue
        subject = _follow_up(state, text) if state and len(parts) == 1 else None
        targets.append(subject or next((target for pattern, target in _SPEECH
                                        if re.fullmatch(pattern, text)), part))
    return "，".join(dict.fromkeys(targets)) if targets and targets != parts else question


BILLING_REPLY = "费用和报销的事，我得去收费窗口确认一下。"
PAIN_CLARIFICATION = "您是问走路的时候疼不疼，还是问别的地方也疼不疼？"


def split_nonclinical(question):
    """Split standalone administrative questions, never an embedded medical modifier."""
    if _RESTRICTED.search(question) or social_intent(question) in {"exam_request", "diagnosis_request", "treatment_decision"}:
        return question, None
    parts = [p.strip() for p in _PARTS.split(question) if p.strip()]
    if 1 <= len(parts) <= 5:
        medical = [p for p in parts if not re.fullmatch(
            r"(?:你|您|这次|一共|大概|有没有|有|带了|带|花了|能不能|能|可以|要|需要|用|走|办了){0,5}"
            r"(?:医保卡?|报销|多少钱|费用多少|缴费)(?:了|吗|呢|没|没有|多少|多少费用){0,3}", p)]
        if len(medical) != len(parts):
            return "，".join(medical), BILLING_REPLY
    return question, None


def conversational_turn(case, state, question):
    if _RESTRICTED.search(question):
        return question, [], "social"
    if re.fullmatch(r"(?:您|你)?走到(?:别的地方|别处|其他地方)(?:还|也|会)?[疼痛]吗[？?。]*", question):
        return question, [], "unclear_pain"
    # A patient's own meter is history. Only allow a complete, single-subject
    # request through this exception; clinical report requests stay protected.
    if re.fullmatch(r"(?:请问|你|您|自己|最近|这两天){0,4}在家里?(?:自己)?[测量](?:过|了|的|出来){0,3}血糖(?:的|结果|读数|数值|显示|是|有){0,4}(?:什么|多少|多高)[？?。吗呢]*", question):
        question = "血糖仪显示多少"
    if social_intent(question) not in {"exam_request", "diagnosis_request", "treatment_decision"}:
        from .interview_intents import clarify_topics
        question = clarify_topics(question, case, state)
        if question == "我理解，别着急":
            return question, [], "social"
        question = natural_question(question, case=case, state=state)
    if current(case) and re.fullmatch(
        r"(?:您|你|请问|那|来之前|之前|这次|今天|有没有|有没|还|去|去过|在|到)*(?:别家|别的|其他|其它)?"
        r"(?:医院|诊所|门诊)(?:瞧过|看过|去过|检查过|就诊过)(?:没|没有|吗)?[？?。]*", question
    ):
        return question, [], "unconfigured"
    if current(case) and question.strip("？?。") == "谁陪你来的":
        return question, [], "unconfigured"
    if current(case):
        parts = [p.strip() for p in _PARTS.split(question) if p.strip()]
        # Resolve each subject independently; a generic opening must not swallow a
        # specific follow-up. Never let an unknown accompaniment question match onset.
        if 1 < len(parts) <= 5 and social_intent(question) not in {"exam_request", "diagnosis_request", "treatment_decision"}:
            routed = [_route(case, state, part) for part in parts]
            if any(part == "谁陪你来的" for part in parts):
                routed = [r for p, r in zip(parts, routed) if p != "谁陪你来的"]
            if any(facts for _, facts, _ in routed):
                matched = {f.fact_id for _, facts, _ in routed for f in facts}
                partial = state.practice_revision and (len(routed) < len(parts) or any(
                    not facts and kind in {"unknown", "unconfigured", "unclear_quantity", "relative_detail"} for _, facts, kind in routed))
                if state.practice_revision:
                    # Keep the sequence of independently authorised questions in
                    # the model input; never add a candidate from another topic.
                    ordered = {f.fact_id: f for _, facts, _ in routed for f in facts}
                    return question, list(ordered.values()), "partial" if partial else "fact"
                return question, [f for f in case.facts if f.fact_id in matched], "fact"
    return _route(case, state, question)


def _route(case, state, question):
    if not current(case) or social_intent(question) in {"exam_request", "diagnosis_request", "treatment_decision"}:
        return question, *classify_turn(state, question, case.facts)
    if state.practice_revision:
        # Specific details must not fall through to a neighbouring history
        # category (e.g. 大姨妈 → family or a date → chief complaint).
        if question == "谁陪你来的":
            return question, [], "unconfigured"
        # A family member's risk and a numeric reading cannot be answered
        # by the patient's broad personal history.
        explicit_topic = any(question.strip("？?。").rstrip("呢吗") in f.disclosure_triggers for f in case.facts
                             if f.fact_id.startswith(("story_", "f_context", "f_followup")))
        if (not explicit_topic and re.search(r"家里人|家人|父母|父亲|母亲|爸爸|妈妈|兄弟|姐妹|亲戚", question)
                and not re.search(r"陪|送|发现|注意到|看到|照顾|大姨妈", question)):
            family = next((f.content for f in case.facts if f.fact_id == "f_family"), "")
            risks = ("过敏", "血糖", "血压", "糖尿病", "心脏病", "冠心病", "哮喘", "用药")
            relative = re.search("父亲|爸爸|母亲|妈妈|兄弟|姐妹", question)
            if (any(r in question and r not in family for r in risks)
                    or (relative and not re.search({"爸爸": "父亲|爸爸", "父亲": "父亲|爸爸",
                                                   "妈妈": "母亲|妈妈", "母亲": "母亲|妈妈"}.get(relative[0], relative[0]), family))):
                return question, [], "relative_detail"
            return question, *classify_turn(state, "家族史", case.facts)
        reading = re.search("血糖|血压|心率|体温|血氧", question)
        if not explicit_topic and reading and re.search(r"数值|读数|多少|几度|多高|多低", question) and not re.search("几次|多少次|多久|多少年", question):
            if not any(reading[0] in f.content and re.search(r"\d", f.content)
                       and f.fact_id not in {"f_family", "f_past"} for f in case.facts):
                return question, [], "unconfigured"
        if re.search(r"(上次|末次|最后一次).{0,6}(例假|月经|大姨妈)", question) and not any(
            t in question for f in case.facts for t in f.disclosure_triggers if "末次" in t or "上次月经" in t
        ):
            return question, [], "unconfigured"
        if re.search(r"按时|按点|漏服|漏吃|漏用", question) and "药" in question and not any(
            f.fact_id == "f_meds" and re.search(r"按时|漏|忘|规律", f.content) for f in case.facts
        ):
            return question, [], "unconfigured"
    topics = {t for f in case.facts if f.fact_id in {"f_followup", "f_context"}
              for t in f.disclosure_triggers}

    def match(text):
        text = re.sub(r"^(?:那|我问一下|请问|你|您|小伙子|现在)+", "", text.strip())
        text = text.rstrip("啊呀吗呢吧？?。！!")
        groups = _ALIASES + (_CHEST if case.case_id == "SP-0405" else ())
        for pattern, target in groups:
            if re.fullmatch(pattern, text):
                return target
        for names, pattern in _TOPICS:
            if re.fullmatch(pattern, text):
                return next((t for t in names.split() if t in topics), None)
        return None

    simple = question.strip("？?。！! ")
    if state.practice_revision and re.fullmatch(
        r"(?:那|你|您|现在|这会儿|眼下|刚才|感觉|觉得|还|有没|有没有|比刚才)*(?:现在感觉怎么样|好些|好点|好转|舒服点|怎么样|如何|有变化|有什么变化|好一些|好一点)(?:了|吗|呢|没|没有|啊)*", simple
    ) and re.search("现在|这会儿|眼下|好些|好点|好转|舒服点|变化|好一", simple):
        return question, *classify_turn(state, "现在感觉怎么样", case.facts)
    if case.version == 6:
        from .immersive import clarify
        subject = clarify(case.case_id, state.events, simple)
        if subject is None:
            return question, [], "relative_detail"
        if not subject:
            return question, [], "unclear_quantity"
        if subject != simple:
            return question, *classify_turn(state, subject, case.facts)
        if simple in {"之前有过吗", "以前也这样吗", "平时也会吗"} and case.case_id == "SP-20":
            return question, *classify_turn(state, "还有什么症状", case.facts)
        if simple in {"之后呢", "后来呢", "那后来呢", "那然后呢"} and state.events:
            previous = state.events[-1].result.get("fact_ids", [])
            topic = {("SP-0405", "story_0"): "还有什么症状", ("SP-20", "f_detail"): "上次多久",
                     ("SP-0503", "f_detail"): "出血量"}.get((case.case_id, previous[0])) if len(previous) == 1 else None
            if topic:
                return question, *classify_turn(state, topic, case.facts)
        if re.fullmatch(r"(?:那|你|您|这会儿|现在|感觉|觉得|好些|有没|有没有|好点|好转|舒服点|怎么样|如何|了|吗|呢|呀|啊|，|,| )+", simple) and re.search("好些|好点|好转|舒服点|怎么样|如何", simple):
            if any(f.fact_id.startswith("course_") for f in case.facts):
                return question, *classify_turn(state, "现在感觉怎么样", case.facts)
        if re.fullmatch(r"(?:那|它|刚才说的|是|啥|什么|的|呢|啊|呀|颜色)+", simple) and "颜色" in simple and state.events:
            last = state.events[-1].result.get("answer", "")
            if case.case_id == "SP-1102" and "鼻涕" in last:
                return question, *classify_turn(state, "鼻涕颜色", case.facts)
            if case.case_id == "SP-0306" and "尿" in last:
                return question, *classify_turn(state, "尿色", case.facts)
        if any(t in simple for f in case.facts if f.fact_id.startswith("story_") for t in f.disclosure_triggers):
            parts = re.split(r"[，,、；;？?]|还有就是|以及", simple)
            if 1 < len(parts) <= 5:
                targets = [match(part) or part for part in parts if part.strip()]
                allowed = {f.fact_id for target in targets for f in classify_turn(state, target, case.facts)[0]}
                if allowed:
                    return "，".join(targets), [f for f in case.facts if f.fact_id in allowed], "fact"
            return question, *classify_turn(state, question, case.facts)
    if re.fullmatch(r"(?:你|您|麻烦|请|我没听清|刚才|能不能|能|可以|再|重新|，|,| )*(?:说一遍|重复一下|说一次|说下刚才的话)[吗嘛]?", simple):
        last = state.events[-1] if state.events else None
        if last and last.payload.get("question") and last.result.get("answer_atom_ids"):
            # Only restate the last selected units, never expand to new topics.
            prior_ids = set(last.result.get("fact_ids", []))
            units = [f for f in case.facts if f.fact_id in prior_ids and f.answer_as_unit]
            if units:
                return question, units, "fact"
    if re.fullmatch(r"(?:你|您|这次|今天|刚才|是)*(?:怎么过来的|怎么来的|怎么来医院的|谁送你来的|坐什么车来的|之前有过吗|以前也这样吗)", simple):
        return question, [], "unconfigured"
    illness = re.fullmatch(
        r"(?:你|您|以前|之前|有过|有没有|有)*(心脏病|糖尿病|高血压|冠心病|哮喘|肺病)(?:史|吗|没|没有)?", simple)
    if illness and not any(f.fact_id == "f_past" and illness[1] in f.content for f in case.facts):
        return question, [], "unconfigured"
    # Narrow details are not the broad "具体" or "多久" history triggers.
    if case.case_id == "SP-0405" and re.fullmatch(
        r"(?:那|你|当时|具体|做的|做了|是|到底)*(?:什么运动|啥运动|哪种运动|跑步还是打球|打球还是跑步|运动了多久|运动多久|疼痛几分|疼了几分)[啊吗呢？?。]*",
        question,
    ):
        return question, [], "unconfigured"
    parts = re.split(r"[，,、；;？?]|还有就是|以及", question.strip("？?。"))
    if 1 <= len(parts) <= 5:
        mapped = [match(part) for part in parts]
        if any(mapped):
            targets = list(dict.fromkeys(target or part for target, part in zip(mapped, parts)))
            groups = [classify_turn(state, target, case.facts) for target in targets]
            if all(facts for facts, _ in groups):
                allowed = {f.fact_id for facts, _ in groups for f in facts}
                return "，".join(targets), [f for f in case.facts if f.fact_id in allowed], "fact"
    return question, *classify_turn(state, question, case.facts)


# None of these lines claims a new symptom, negative finding, identity or score.
SMALL_TALK = (
    (r"放射|往哪儿窜|别处也痛", "您是说别的地方也跟着疼？这个我没留意。"),
    (r"别家医院|别的医院|其他医院|诊所", "以前看病的情况，我得翻翻手头的就诊记录。"),
    (r"医保|报销|费用|多少钱|花费|交费|缴费", BILLING_REPLY),
    (r"谁陪|谁跟|一个人来|自己来|家属来", "您是想问有没有人能帮我说说当时的情况吗？"),
    (r"药名|什么药|啥药|几片|几毫克|多少毫克|剂量|规格|药量", "药的细节我怕记错，得核对一下药盒。"),
    (r"身高|体重|多高|多重|多少斤|多少公斤", "准确的数我说不上来，能在这儿量一下吗？"),
    (r"血压|血糖|体温|多少度|几度|心率", "具体数字我记不准，还是量一下吧。"),
    (r"睡眠|睡觉|睡得|失眠|睡着", "您问睡觉啊……我没仔细留意过。"),
    (r"吃过饭没|吃了吗|吃饭了吗", "您是问我上一次吃饭是什么时候吗？"),
    (r"吃饭|胃口|食欲|饮食", "吃饭这方面，我一下子想不起有什么特别的。"),
    (r"喘气|呼吸|气短|气够|气促", "您是问喘气费不费劲吧？这个我不太说得准。"),
    (r"多长时间|什么时候|哪天|几点|几次|多少次|多频繁", "这个我没特意记，您是想知道大概的时间还是次数？"),
    (r"职业|上班|平时做什么|靠啥谋生", "您想了解我的工作内容，还是平时会接触什么？"),
    (r"心情|压力|焦虑|担心|顾虑|在意|害怕", "我就是想先弄明白身体怎么了。"),
    (r"解释一下|听明白了吗|能理解吗|明白了吗", "您能挑最要紧的再跟我说一遍吗？"),
    (r"怎么过来|怎么来的|怎么来医院|谁送|坐什么车", "您是想问我来医院的路上有没有不舒服吗？"),
    (r"心脏病|糖尿病|高血压|冠心病|哮喘|肺病", "这个病我不敢说有还是没有，得翻翻以前的病历。"),
    (r"之前有过|以前也这样", "以前有没有过一模一样的……我一时想不起来。"),
    (r"疼的性质|痛的性质|怎么痛|怎么疼|刺痛|钝痛|压榨", "怎么个疼法……我不太会形容。"),
    (r"是不是气胸|是不是得了|我是什么病", "我也不知道啊，医生，您帮我看看吧。"),
    (r"哪里人|哪儿人|干什么工作|做什么工作|做啥工作", "您是想问我平时生活的地方，还是工作环境呀？"),
    (r"几分|打分|一到十|1到10|几级疼|疼得多厉害", "要我打个分啊……我还真说不准。"),
    (r"打球还是跑步|跑步还是打球|什么运动|啥运动|哪种运动|运动了?多久", "您是问运动的细节吧？这个我一下子说不准。"),
    (r"叫什么|叫啥|姓名|贵姓|身份证|手机号码|住址", "您看一下挂号单行吗？"),
    (r"没事的|慢慢问|慢慢说|别急|放轻松|不要紧张|不用怕|我理解", "嗯，好。您慢慢问，我尽量说清楚。"),
    (r"听得懂|听明白|听懂没|能听懂|听清楚", "您能再说得简单点吗？我怕听岔了。"),
    (r"说人话|通俗点|没听清|再说一遍|再说一次", "您想让我再说哪一段？"),
    (r"星期几|天气|今天几号|几点了|吃饭了吗|吃过饭没|吃了吗", "我这会儿没顾上这些，咱先说说我哪儿不舒服吧。"),
    (r"能问|问几个问题|方便聊|聊聊|问你几个|配合一下", "行，您问吧。"),
    (r"有没有|会不会|疼|痛|痒|吐|咳|发烧|发热|过敏|吃过|多久|多长时间", "您说的这个，我没太留意，不敢乱说。"),
)
REASSURANCE = ("好……我缓一下，再慢慢跟您说。", "嗯，谢谢您，我接着说。", "好，您慢慢问，我尽量说清楚。")
UNCLEAR = ("嗯？您说的是哪方面啊？", "我有点没跟上，您能说得简单点吗？")


def conversational_reply(question, kind, state):
    if kind == "unclear_pain":
        return PAIN_CLARIFICATION
    if _RESTRICTED.search(question):
        return "我只知道自己哪儿不舒服，您想问我什么感受？"
    if question == "我理解，别着急":
        preference = next((e.result.get("demeanor") for e in reversed(state.events)
                           if e.result.get("demeanor")), None)
        if preference in {"回答迟疑", "神情紧张", "语速加快"}:
            return REASSURANCE[0]
        if preference == "语气缓和":
            return REASSURANCE[1]
        return REASSURANCE[2]
    if kind == "unconfigured" and detail_requirement(question):
        return None  # The specific missing detail is handled by non_fact_reply.
    if kind == "relative_detail":
        return "您问的是他们的情况吧？这个我说不准。"
    if kind == "unclear_quantity":
        return "您是说什么的量？"
    if kind not in {"unconfigured", "unknown", "social"}:
        return None
    if social_intent(question) in {"exam_request", "diagnosis_request", "treatment_decision"}:
        return None
    for pattern, line in SMALL_TALK:
        if re.search(pattern, question):
            return line
    if kind == "unknown":
        previous = state.events[-1].result.get("answer") if state.events else None
        return UNCLEAR[int(previous == UNCLEAR[0])]
    return None
