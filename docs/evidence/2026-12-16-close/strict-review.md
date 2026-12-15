# 严格整事实题集逐题复核

下表列出未通过的 72 题。编号对应 [主集 M](main.jsonl) 和 [开发留出集 H](holdout.jsonl) 的行号。65 题只取得目标事实的部分片段，另外 7 题未命中目标 ID，其中 2 题从主诉取得相关信息，5 题所问细节未记录。仅按问题选择片段可能造成整条事实未得分。保留原标注和分数，不能据此推算官方抽检一致率。

|编号|问题|实际回答|标注目标|工程检查|
|---|---|---|---|---|
|M2|胸口疼是从几点开始的？|我两个小时前突然开始胸痛。|f_pain_onset|主诉提供两小时前起病，标注指定另一条起病事实。|
|M3|疼的位置能指给我看吗|就在胸口正中间。|f_location|仅取得 f_location#a1|
|M10|今天吃过什么药没有|今天早上自行服过一片阿司匹林。|f_med_asa|仅取得 f_med_asa#a1|
|M11|对药物过敏吗|没有药物过敏。|f_allergy|仅取得 f_allergy#a1|
|M12|一天抽多少烟|每天一包。|f_hx_smoke|仅取得 f_hx_smoke#a2|
|M14|父母身体怎么样|我父亲有冠心病。|f_family|仅取得 f_family#a1|
|M15|以前有没有类似胸口发闷的时候|偶尔爬楼梯会胸口发闷。|f_prior|仅取得 f_prior#a2|
|M16|您是做什么工作的|开出租车的。|f_identity|仅取得 f_identity#a3|
|M17|最近有没有发烧咳嗽|没有发烧，没有咳嗽。|f_ros|仅取得 f_ros#a1.1、f_ros#a1.2|
|M22|肚子疼了多久了|大约24小时前开始的。|f_onset|仅取得 f_onset#a1|
|M24|疼起来是什么感觉，一阵一阵的吗|右下腹是持续性的疼。|f_pain_character|仅取得 f_pain_character#a1|
|M26|有没有吐|吐过一次。|f_gi|仅取得 f_gi#a2|
|M28|拉肚子吗|没有腹泻。|f_bowel|仅取得 f_bowel#a2|
|M29|小便有没有疼|没有尿痛。|f_urine|仅取得 f_urine#a3|
|M30|做过什么手术没有|没有做过手术。|f_hx|仅取得 f_hx#a2|
|M35|你今年多大|今年24岁。|f_identity|仅取得 f_identity#a2|
|M36|有没有心慌胸闷|没有胸闷，没有心慌。|f_ros|仅取得 f_ros#a1.2、f_ros#a2.1|
|M37|晚上睡得怎么样|昨晚疼得没睡好。|f_general|仅取得 f_general#a1|
|M42|具体是几点发生的|是上午9点半发生的，我记得很清楚。|f_onset_time|仅取得 f_onset_time#a1、f_onset_time#a3|
|M43|发病的时候您在干什么|当时正在吃早饭。|f_onset_time|仅取得 f_onset_time#a2|
|M44|右手还能拿东西吗|右手拿不住东西。|f_symptom_detail|仅取得 f_symptom_detail#a1|
|M47|心脏有没有毛病|有房颤好几年。|f_hx_af|仅取得 f_hx_af#a1|
|M50|平时吃不吃华法林之类的药|没有吃抗凝药。|f_anticoag|仅取得 f_anticoag#a1|
|M51|最近有没有摔过跤|最近没有外伤。|f_anticoag|仅取得 f_anticoag#a3|
|M53|抽烟吗|不抽烟。|f_personal|仅取得 f_personal#a1|
|M56|是怎么送到医院的|家里人马上打了120。|f_care|仅取得 f_care#a2|
|M57|您以前是做什么的|退休教师。|f_identity|仅取得 f_identity#a3|
|M58|胸口疼不疼|没有胸痛。|f_ros|仅取得 f_ros#a1.1|
|M62|发烧多少度|最高体温39℃。|f_fever_detail|仅取得 f_fever_detail#a1|
|M63|有没有打寒颤|有寒战。|f_fever_detail|仅取得 f_fever_detail#a2|
|M64|痰是什么颜色|咳黄绿色的痰。|f_cough|仅取得 f_cough#a1|
|M66|走路会喘吗|活动后气短。|f_dyspnea|仅取得 f_dyspnea#a1|
|M67|怎么开始的，着凉了吗|三天前受凉后开始发烧。|f_onset|仅取得 f_onset#a1|
|M68|有没有去过外地|没去过外地。|f_exposure|仅取得 f_exposure#a2|
|M69|有什么慢性病吗|有慢性支气管炎。|f_hx|仅取得 f_hx#a2|
|M70|抽烟多少年了|吸烟30年。|f_hx|仅取得 f_hx#a1|
|M71|喝酒吗|平时偶尔喝点白酒。|f_alcohol|仅取得 f_alcohol#a1|
|M72|做过手术没有|没做过手术。|f_surgery|仅取得 f_surgery#a1|
|M74|以前冬天也会咳嗽吗|以前每年冬天都会咳嗽咳痰。|f_prior|仅取得 f_prior#a1|
|M75|这几天吃过什么药|这几天自己吃过退烧药。|f_care|仅取得 f_care#a1|
|M76|胃口怎么样|这几天没胃口。|f_general|仅取得 f_general#a1|
|M77|有没有拉肚子|没有拉肚子。|f_ros|仅取得 f_ros#a2.3|
|M78|请问您怎么称呼|我叫张国强（化名）。|f_identity|仅取得 f_identity#a1|
|M84|肚子疼吗|肚子隐隐作痛。|f_gi|仅取得 f_gi#a2|
|M86|以前有什么病|确诊糖尿病3年。|f_hx|仅取得 f_hx#a1|
|M87|胰岛素一直在打吗|胰岛素自己停了两天。|f_insulin|仅取得 f_insulin#a2|
|M88|最近有没有感冒|三天前感冒发烧。|f_insulin|仅取得 f_insulin#a1|
|M89|在家测过血糖没有|家里的血糖仪这两天测了几次。|f_home_glucose|仅取得 f_home_glucose#a1|
|M90|最近体重有变化吗|最近一个月瘦了三四斤。|f_general|仅取得 f_general#a1|
|M93|对什么药过敏|没有药物过敏。|f_allergy|仅取得 f_allergy#a1|
|M96|谁陪你来的|是室友陪我来的。|f_care|仅取得 f_care#a2|
|M97|头晕不晕|没有头晕。|f_ros|仅取得 f_ros#a3.2|
|M98|你多大了，读书还是工作|今年22岁，是大学生。|f_identity|仅取得 f_identity#a2、f_identity#a3|
|H2|胸痛持续多长时间了，中间有没有停过|我两个小时前突然开始胸痛，持续没有缓解。|f_pain_onset|仅取得 f_cc#a1、f_pain_onset#a2|
|H5|有没有出虚汗|疼的时候出了一身冷汗。|f_accompany|仅取得 f_accompany#a1|
|H6|家族里有没有心脏病的|我父亲有冠心病。|f_family|仅取得 f_family#a1|
|H7|平时爬楼梯会不舒服吗|偶尔爬楼梯会胸口发闷。|f_prior|仅取得 f_prior#a2|
|H11|咳嗽的时候肚子疼得更厉害吗|走路或咳嗽时更明显。|f_pain_character|仅取得 f_pain_character#a2|
|H12|早饭吃了吗，想不想吃东西|食欲很差。|f_gi|食欲可答，未记录是否吃了早饭。|
|H13|怕冷吗|这个我没太注意，说不好。|f_fever|记录发热，未记录怕冷。|
|H15|身体一直都挺好的吗|既往体健。|f_hx|仅取得 f_hx#a1|
|H18|家里人什么时候发现您不对劲的|具体是什么时候发现的我说不准。|f_onset_time|只知道起病时间，家人发现时刻未知。|
|H19|说话有没有不清楚|我一个半小时前突然说话含糊。|f_symptom_detail|主诉说明说话含糊，标注指定症状细节。|
|H22|吃不吃抗凝药|没有吃抗凝药。|f_anticoag|仅取得 f_anticoag#a1|
|H26|烧了几天了|三天前受凉后开始发烧。|f_onset|仅取得 f_onset#a1|
|H28|躺着会不会喘得厉害|这个我没太注意，说不好。|f_dyspnea|记录活动后气短，未记录平卧加重。|
|H29|周围有没有人也发烧|家里最近没人生病。|f_exposure|只涉及家人，不能推广到所有接触者。|
|H31|有没有慢性支气管炎|有慢性支气管炎。|f_hx|仅取得 f_hx#a2|
|H34|吐了几次|这个我没太注意，说不好。|f_gi|病例记录呕吐，未记录次数。|
|H35|嘴巴干吗|这个我没太注意，说不好。|f_polyuria|记录口渴和饮水，未记录口干。|
|H37|胰岛素什么时候停的|胰岛素自己停了两天。|f_insulin|仅取得 f_insulin#a2|
|H38|最近瘦了没有|最近一个月瘦了三四斤。|f_general|仅取得 f_general#a1|
