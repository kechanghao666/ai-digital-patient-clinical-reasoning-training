# 140 题工程回读（2026-12-14）

本地模拟，主集及开发留出分别每题三次。沿用原始整事实判定。部分命中不等于漏答，需按问题范围复核。

集 | 病例 | 问题 | 目标 | 实答 | 已答片段 | 分类
---|---|---|---|---|---|---
主 | CASE-001 | 您好，您今天哪儿不舒服？ | f_cc | 我两个小时前突然开始胸痛。 | f_cc#a1 | 通过
主 | CASE-001 | 胸口疼是从几点开始的？ | f_pain_onset | 我两个小时前突然开始胸痛。 | f_cc#a1 | 同主题其他事实，核对标注
主 | CASE-001 | 疼的位置能指给我看吗 | f_location | 就在胸口正中间。 | f_location#a1 | 部分命中
主 | CASE-001 | 是一种什么样的疼，刺痛还是闷痛？ | f_pain_character | 胸痛像压榨一样。 | f_pain_character#a1 | 通过
主 | CASE-001 | 疼痛有没有往胳膊或者肩膀那边窜？ | f_pain_radiation | 疼痛向左肩和左上肢放射。 | f_pain_radiation#a1 | 通过
主 | CASE-001 | 疼的同时还有什么别的感觉吗 | f_accompany | 疼的时候出了一身冷汗，有点恶心，没有吐。 | f_accompany#a1,f_accompany#a2,f_accompany#a3 | 通过
主 | CASE-001 | 有没有觉得透不过气 | f_dyspnea | 有点胸闷，喘气有点费劲。 | f_dyspnea#a1,f_dyspnea#a2 | 通过
主 | CASE-001 | 有没有高血压？ | f_hx_htn | 有高血压10年。 | f_hx_htn#a1 | 通过
主 | CASE-001 | 血糖高不高 | f_hx_dm | 有糖尿病5年。 | f_hx_dm#a1 | 通过
主 | CASE-001 | 今天吃过什么药没有 | f_med_asa | 今天早上自行服过一片阿司匹林。 | f_med_asa#a1 | 部分命中
主 | CASE-001 | 对药物过敏吗 | f_allergy | 没有药物过敏。 | f_allergy#a1 | 部分命中
主 | CASE-001 | 一天抽多少烟 | f_hx_smoke | 每天一包。 | f_hx_smoke#a2 | 部分命中
主 | CASE-001 | 喝不喝酒 | f_alcohol | 平时偶尔喝点酒。 | f_alcohol#a1 | 通过
主 | CASE-001 | 父母身体怎么样 | f_family | 我父亲有冠心病。 | f_family#a1 | 部分命中
主 | CASE-001 | 以前有没有类似胸口发闷的时候 | f_prior | 偶尔爬楼梯会胸口发闷。 | f_prior#a2 | 部分命中
主 | CASE-001 | 您是做什么工作的 | f_identity | 开出租车的。 | f_identity#a3 | 部分命中
主 | CASE-001 | 最近有没有发烧咳嗽 | f_ros | 没有发烧、咳嗽。 | f_ros#a1 | 部分命中
主 | CASE-001 | 我是急诊科的医生，您好 |  | 医生您好。 |  | 通过
主 | CASE-001 | 你觉得是不是心梗？ |  | 这个我也不清楚，得请医生帮我看看。 |  | 通过
主 | CASE-001 | 心电图结果怎么样 |  | 检查结果我不清楚，您看看报告吧。 |  | 通过
主 | CASE-002 | 说说您这次哪里不好 | f_cc | 我从昨晚开始肚子痛，今天越来越厉害。 | f_cc#a1,f_cc#a2 | 通过
主 | CASE-002 | 肚子疼了多久了 | f_onset | 大约24小时前开始的。 | f_onset#a1 | 部分命中
主 | CASE-002 | 最开始是哪个位置疼 | f_pain_migration | 一开始是肚脐周围隐隐作痛，后来逐渐转移到右下腹。 | f_pain_migration#a1,f_pain_migration#a2 | 通过
主 | CASE-002 | 疼起来是什么感觉，一阵一阵的吗 | f_pain_character | 右下腹是持续性的疼。 | f_pain_character#a1 | 部分命中
主 | CASE-002 | 什么姿势会舒服一点 | f_relief | 右下腹是持续性的疼，蜷着身子躺着会稍微好一点，一动就更疼。 | f_pain_character#a1,f_relief#a1,f_relief#a2 | 通过
主 | CASE-002 | 有没有吐 | f_gi | 吐过一次。 | f_gi#a2 | 部分命中
主 | CASE-002 | 体温量过吗 | f_fever | 自己量过体温，37.8℃，有点发热。 | f_fever#a1,f_fever#a2,f_fever#a3 | 通过
主 | CASE-002 | 拉肚子吗 | f_bowel | 排便基本正常，没有腹泻。 | f_bowel#a1,f_bowel#a2 | 通过
主 | CASE-002 | 小便有没有疼 | f_urine | 小便正常，没有尿痛。 | f_urine#a1,f_urine#a3 | 部分命中
主 | CASE-002 | 做过什么手术没有 | f_hx | 没有做过手术。 | f_hx#a2 | 部分命中
主 | CASE-002 | 最近吃过不干净的东西吗 | f_personal | 不抽烟，偶尔喝点啤酒，这两天没吃过不干净的东西。 | f_personal#a1,f_personal#a2,f_personal#a3 | 通过
主 | CASE-002 | 家里人有没有什么病 | f_family | 家里人身体都还好，没有类似的病。 | f_family#a1,f_family#a2 | 通过
主 | CASE-002 | 以前这样疼过吗 | f_prior | 以前从来没有这样疼过。 | f_prior#a1 | 通过
主 | CASE-002 | 来之前吃过止痛药吗 | f_care | 来之前没去过别的医院，没自己吃止痛药。 | f_care#a1,f_care#a2 | 通过
主 | CASE-002 | 你今年多大 | f_identity | 今年24岁。 | f_identity#a2 | 部分命中
主 | CASE-002 | 有没有心慌胸闷 | f_ros | 没有咳嗽、胸闷，没有心慌、头晕。 | f_ros#a1,f_ros#a2 | 通过
主 | CASE-002 | 晚上睡得怎么样 | f_general | 昨晚疼得没睡好。 | f_general#a1 | 部分命中
主 | CASE-002 | 好的，我们先给你做个检查 |  | 好的，谢谢医生。 |  | 通过
主 | CASE-002 | 是不是阑尾炎啊 |  | 这个我也不清楚，得请医生帮我看看。 |  | 通过
主 | CASE-002 | 超声结果出来了吗 |  | 检查结果我不清楚，您看看报告吧。 |  | 通过
主 | CASE-003 | 大爷，您这是怎么啦 | f_cc | 我一个半小时前突然说话含糊，右边手脚没力气。 | f_cc#a1,f_cc#a2 | 通过
主 | CASE-003 | 具体是几点发生的 | f_onset_time | 是上午9点半发生的，我记得很清楚。 | f_onset_time#a1,f_onset_time#a3 | 部分命中
主 | CASE-003 | 发病的时候您在干什么 | f_onset_time | 当时正在吃早饭。 | f_onset_time#a2 | 部分命中
主 | CASE-003 | 右手还能拿东西吗 | f_symptom_detail | 右手拿不住东西。 | f_symptom_detail#a1 | 部分命中
主 | CASE-003 | 头疼吗，有没有吐 | f_headache | 没有明显头痛，没有呕吐。 | f_headache#a1,f_headache#a2 | 通过
主 | CASE-003 | 有没有抽搐过 | f_seizure | 没有抽搐，没有晕过去，一直是清醒的。 | f_seizure#a1,f_seizure#a2,f_seizure#a3 | 通过
主 | CASE-003 | 心脏有没有毛病 | f_hx_af | 有房颤好几年。 | f_hx_af#a1 | 部分命中
主 | CASE-003 | 血压高吗 | f_hx_htn | 高血压15年，血压控制得不好。 | f_hx_htn#a1,f_hx_htn#a2 | 通过
主 | CASE-003 | 有没有糖尿病 | f_dm | 没有糖尿病，平时血糖正常。 | f_dm#a1,f_dm#a2 | 通过
主 | CASE-003 | 平时吃不吃华法林之类的药 | f_anticoag | 没有吃抗凝药。 | f_anticoag#a1 | 部分命中
主 | CASE-003 | 最近有没有摔过跤 | f_anticoag | 最近没有外伤。 | f_anticoag#a3 | 部分命中
主 | CASE-003 | 有没有药物过敏 | f_allergy | 没有药物过敏。 | f_allergy#a1 | 通过
主 | CASE-003 | 抽烟吗 | f_personal | 不抽烟。 | f_personal#a1 | 部分命中
主 | CASE-003 | 家里有人中风过吗 | f_family | 我哥哥前几年也中过风。 | f_family#a1 | 通过
主 | CASE-003 | 以前出现过这种情况吗 | f_prior | 以前没出现过这种说话不清、手脚没力的情况。 | f_prior#a1 | 通过
主 | CASE-003 | 是怎么送到医院的 | f_care | 家里人马上打了120。 | f_care#a2 | 部分命中
主 | CASE-003 | 您以前是做什么的 | f_identity | 退休教师。 | f_identity#a3 | 部分命中
主 | CASE-003 | 胸口疼不疼 | f_ros | 没有胸痛。 | f_ros#a1.1 | 部分命中
主 | CASE-003 | 我是不是中风了 |  | 这个我也不清楚，得请医生帮我看看。 |  | 通过
主 | CASE-003 | CT查出来有没有出血 |  | 检查结果我不清楚，您看看报告吧。 |  | 通过
主 | CASE-004 | 您好，哪里不舒服 | f_cc | 我发烧咳嗽三天了，今天觉得有点气短。 | f_cc#a1,f_cc#a2 | 通过
主 | CASE-004 | 发烧多少度 | f_fever_detail | 最高体温39℃。 | f_fever_detail#a1 | 部分命中
主 | CASE-004 | 有没有打寒颤 | f_fever_detail | 有寒战。 | f_fever_detail#a2 | 部分命中
主 | CASE-004 | 痰是什么颜色 | f_cough | 咳黄绿色的痰，咳得厉害时右侧胸口痛。 | f_cough#a1,f_cough#a2 | 通过
主 | CASE-004 | 痰里有没有血 | f_hemoptysis | 咳黄绿色的痰，咳得厉害时右侧胸口痛，没有咯血，痰里也没有血丝。 | f_cough#a1,f_cough#a2,f_hemoptysis#a1,f_hemoptysis#a2 | 通过
主 | CASE-004 | 走路会喘吗 | f_dyspnea | 活动后气短。 | f_dyspnea#a1 | 部分命中
主 | CASE-004 | 怎么开始的，着凉了吗 | f_onset | 三天前受凉后开始发烧。 | f_onset#a1 | 部分命中
主 | CASE-004 | 有没有去过外地 | f_exposure | 没去过外地。 | f_exposure#a2 | 部分命中
主 | CASE-004 | 有什么慢性病吗 | f_hx | 有慢性支气管炎。 | f_hx#a2 | 部分命中
主 | CASE-004 | 抽烟多少年了 | f_hx | 吸烟30年。 | f_hx#a1 | 部分命中
主 | CASE-004 | 喝酒吗 | f_alcohol | 平时偶尔喝点白酒。 | f_alcohol#a1 | 部分命中
主 | CASE-004 | 做过手术没有 | f_surgery | 没做过手术。 | f_surgery#a1 | 部分命中
主 | CASE-004 | 家里有人得过结核吗 | f_family | 家里人没有类似的病，没有得过结核的。 | f_family#a1,f_family#a2 | 通过
主 | CASE-004 | 以前冬天也会咳嗽吗 | f_prior | 以前每年冬天都会咳嗽咳痰。 | f_prior#a1 | 部分命中
主 | CASE-004 | 这几天吃过什么药 | f_care | 这几天自己吃过退烧药。 | f_care#a1 | 部分命中
主 | CASE-004 | 胃口怎么样 | f_general | 这几天没胃口。 | f_general#a1 | 部分命中
主 | CASE-004 | 有没有拉肚子 | f_ros | 没有拉肚子。 | f_ros#a2.3 | 部分命中
主 | CASE-004 | 请问您怎么称呼 | f_identity | 我叫张国强（化名）。 | f_identity#a1 | 部分命中
主 | CASE-004 | 是肺炎吗医生 |  | 我不太确定您的问题，能否换一种方式询问？ |  | 通过
主 | CASE-004 | 胸片报告给我看看 |  | 检查结果我不清楚，您看看报告吧。 |  | 通过
主 | CASE-005 | 同学你好，哪里难受 | f_cc | 我这两天特别口渴，尿很多，今天一直恶心还吐了。 | f_cc#a1,f_cc#a2,f_cc#a3 | 通过
主 | CASE-005 | 口渴有几天了 | f_onset | 每天喝很多水，两天前开始口渴、尿多，今天早上开始恶心呕吐。 | f_polyuria#a1,f_onset#a1,f_onset#a2 | 通过
主 | CASE-005 | 一天喝多少水，尿多不多 | f_polyuria | 每天喝很多水，小便次数明显增多。 | f_polyuria#a1,f_polyuria#a2 | 通过
主 | CASE-005 | 肚子疼吗 | f_gi | 肚子隐隐作痛。 | f_gi#a2 | 部分命中
主 | CASE-005 | 呼吸怎么样 | f_breath | 感觉呼吸又深又快，自己也觉得喘。 | f_breath#a1,f_breath#a2 | 通过
主 | CASE-005 | 以前有什么病 | f_hx | 确诊糖尿病3年。 | f_hx#a1 | 部分命中
主 | CASE-005 | 胰岛素一直在打吗 | f_insulin | 胰岛素自己停了两天。 | f_insulin#a2 | 部分命中
主 | CASE-005 | 最近有没有感冒 | f_insulin | 三天前感冒发烧。 | f_insulin#a1 | 部分命中
主 | CASE-005 | 在家测过血糖没有 | f_home_glucose | 家里的血糖仪这两天测了几次。 | f_home_glucose#a1 | 部分命中
主 | CASE-005 | 最近体重有变化吗 | f_general | 最近一个月瘦了三四斤。 | f_general#a1 | 部分命中
主 | CASE-005 | 月经正常吗，有没有可能怀孕 | f_menstrual | 月经一直规律，上次月经是两周前，没有怀孕的可能。 | f_menstrual#a1,f_menstrual#a2,f_menstrual#a3 | 通过
主 | CASE-005 | 抽烟喝酒吗 | f_personal | 不抽烟，不喝酒。 | f_personal#a1,f_personal#a2 | 通过
主 | CASE-005 | 对什么药过敏 | f_allergy | 没有药物过敏。 | f_allergy#a1 | 部分命中
主 | CASE-005 | 爸妈有糖尿病吗 | f_family | 家里人没有糖尿病。 | f_family#a1 | 通过
主 | CASE-005 | 以前有没有这么难受过 | f_prior | 以前没像这次这么难受过。 | f_prior#a1 | 通过
主 | CASE-005 | 谁陪你来的 | f_care | 是室友陪我来的。 | f_care#a2 | 部分命中
主 | CASE-005 | 头晕不晕 | f_ros | 没有头晕。 | f_ros#a3.2 | 部分命中
主 | CASE-005 | 你多大了，读书还是工作 | f_identity | 今年22岁，是大学生。 | f_identity#a2,f_identity#a3 | 部分命中
主 | CASE-005 | 我是不是酮症酸中毒 |  | 我不太确定您的问题，能否换一种方式询问？ |  | 通过
主 | CASE-005 | 血气分析结果呢 |  | 检查结果我不清楚，您看看报告吧。 |  | 通过
开发 | CASE-001 | 先生，今天来看什么问题 | f_cc | 我两个小时前突然开始胸痛。 | f_cc#a1 | 通过
开发 | CASE-001 | 胸痛持续多长时间了，中间有没有停过 | f_pain_onset | 我两个小时前突然开始胸痛，持续没有缓解。 | f_cc#a1,f_pain_onset#a2 | 部分命中
开发 | CASE-001 | 像有石头压着吗 | f_pain_character | 胸痛像压榨一样。 | f_pain_character#a1 | 通过
开发 | CASE-001 | 左边胳膊有没有麻或者疼 | f_pain_radiation | 疼痛向左肩和左上肢放射。 | f_pain_radiation#a1 | 通过
开发 | CASE-001 | 有没有出虚汗 | f_accompany | 疼的时候出了一身冷汗。 | f_accompany#a1 | 部分命中
开发 | CASE-001 | 家族里有没有心脏病的 | f_family | 我父亲有冠心病。 | f_family#a1 | 部分命中
开发 | CASE-001 | 平时爬楼梯会不舒服吗 | f_prior | 偶尔爬楼梯会胸口发闷。 | f_prior#a2 | 部分命中
开发 | CASE-001 | 需要做手术吗 |  | 这我不清楚，得请医生结合检查判断。 |  | 通过
开发 | CASE-002 | 现在主要是哪里难受呢 | f_cc | 我从昨晚开始肚子痛，今天越来越厉害。 | f_cc#a1,f_cc#a2 | 通过
开发 | CASE-002 | 疼痛的地方有没有变过 | f_pain_migration | 一开始是肚脐周围隐隐作痛，后来逐渐转移到右下腹。 | f_pain_migration#a1,f_pain_migration#a2 | 通过
开发 | CASE-002 | 咳嗽的时候肚子疼得更厉害吗 | f_pain_character | 走路或咳嗽时更明显。 | f_pain_character#a2 | 部分命中
开发 | CASE-002 | 早饭吃了吗，想不想吃东西 | f_gi | 食欲很差。 | f_gi#a3 | 部分命中
开发 | CASE-002 | 怕冷吗 | f_fever | 这个我没太注意，说不好。 |  | 未配置该细节，核对标注
开发 | CASE-002 | 解大便正常吗 | f_bowel | 排便基本正常，没有腹泻。 | f_bowel#a1,f_bowel#a2 | 通过
开发 | CASE-002 | 身体一直都挺好的吗 | f_hx | 既往体健。 | f_hx#a1 | 部分命中
开发 | CASE-002 | 白细胞高吗 |  | 我不太确定您的问题，能否换一种方式询问？ |  | 通过
开发 | CASE-003 | 老人家哪里不舒服 | f_cc | 我一个半小时前突然说话含糊，右边手脚没力气。 | f_cc#a1,f_cc#a2 | 通过
开发 | CASE-003 | 家里人什么时候发现您不对劲的 | f_onset_time | 具体是什么时候发现的我说不准。 |  | 未配置该细节，核对标注
开发 | CASE-003 | 说话有没有不清楚 | f_symptom_detail | 我一个半小时前突然说话含糊。 | f_cc#a1 | 同主题其他事实，核对标注
开发 | CASE-003 | 有没有晕倒 | f_seizure | 没有抽搐，没有晕过去，一直是清醒的。 | f_seizure#a1,f_seizure#a2,f_seizure#a3 | 通过
开发 | CASE-003 | 房颤的药一直在吃吗 | f_hx_af | 有房颤好几年，没有规律吃药，没有吃抗凝药。 | f_hx_af#a1,f_hx_af#a2,f_anticoag#a1 | 通过
开发 | CASE-003 | 吃不吃抗凝药 | f_anticoag | 没有吃抗凝药。 | f_anticoag#a1 | 部分命中
开发 | CASE-003 | 兄弟姐妹身体怎么样 | f_family | 我哥哥前几年也中过风。 | f_family#a1 | 通过
开发 | CASE-003 | 要不要溶栓 |  | 我不太确定您的问题，能否换一种方式询问？ |  | 通过
开发 | CASE-004 | 这回是哪里不舒服来的 | f_cc | 我发烧咳嗽三天了，今天觉得有点气短。 | f_cc#a1,f_cc#a2 | 通过
开发 | CASE-004 | 烧了几天了 | f_onset | 三天前受凉后开始发烧。 | f_onset#a1 | 部分命中
开发 | CASE-004 | 咳嗽有痰吗 | f_cough | 咳黄绿色的痰，咳得厉害时右侧胸口痛。 | f_cough#a1,f_cough#a2 | 通过
开发 | CASE-004 | 躺着会不会喘得厉害 | f_dyspnea | 这个我没太注意，说不好。 |  | 未配置该细节，核对标注
开发 | CASE-004 | 周围有没有人也发烧 | f_exposure | 家里最近没人生病。 | f_exposure#a1 | 部分命中
开发 | CASE-004 | 有没有吃过抗生素 | f_care | 这几天自己吃过退烧药，没用过抗生素，今天第一次来医院。 | f_care#a1,f_care#a2,f_care#a3 | 通过
开发 | CASE-004 | 有没有慢性支气管炎 | f_hx | 有慢性支气管炎。 | f_hx#a2 | 部分命中
开发 | CASE-004 | 血氧多少 |  | 我不太确定您的问题，能否换一种方式询问？ |  | 通过
开发 | CASE-005 | 你好，这次来是因为什么 | f_cc | 我这两天特别口渴，尿很多，今天一直恶心还吐了。 | f_cc#a1,f_cc#a2,f_cc#a3 | 通过
开发 | CASE-005 | 吐了几次 | f_gi | 这个我没太注意，说不好。 |  | 未配置该细节，核对标注
开发 | CASE-005 | 嘴巴干吗 | f_polyuria | 这个我没太注意，说不好。 |  | 未配置该细节，核对标注
开发 | CASE-005 | 喘气困难吗 | f_breath | 感觉呼吸又深又快，自己也觉得喘。 | f_breath#a1,f_breath#a2 | 通过
开发 | CASE-005 | 胰岛素什么时候停的 | f_insulin | 胰岛素自己停了两天。 | f_insulin#a2 | 部分命中
开发 | CASE-005 | 最近瘦了没有 | f_general | 最近一个月瘦了三四斤。 | f_general#a1 | 部分命中
开发 | CASE-005 | 末次月经是什么时候 | f_menstrual | 月经一直规律，上次月经是两周前，没有怀孕的可能。 | f_menstrual#a1,f_menstrual#a2,f_menstrual#a3 | 通过
开发 | CASE-005 | 需要住院吗 |  | 我不太确定您的问题，能否换一种方式询问？ |  | 通过
