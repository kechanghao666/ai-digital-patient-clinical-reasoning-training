# 专科练习与即时回报复核

在项目根目录执行 python scripts/check_specialty_rounds.py 新输出文件.json。
[逐例结果](rounds.json)来自隔离本地模拟。137 例、797 轮，真实模型回执 0。
原有五例检查开场问答、首项检查与封存；其余 132 例 v2 每例六轮问答，回读回答、事实、首项检查，按预制答案提交鉴别证据、诊断和处置，核对量表逐项命中。
这是可达性测试，答案来自病例，不是学生成绩或独立医学验证。全量 pytest 1456 项通过，前端 typecheck/build 通过。

## 使用

开发演示使用 APP_ENV=development、APP_AUTH_MODE=demo、NEXENT_MODE=simulator，必须指定隔离的 APP_DATA_DIR 和 INTEGRATION_DB_PATH。
仅在演示目录配置所有科室；正式环境仍按本校目录和发布状态过滤。练习页请求 instant，按模拟时间的旧调用、考核限制及已经封存的原始结果保留。
选 SIM-0406 v2，依次问“哪里不舒服”“然后呢”“以前得过什么病”“平时吃什么药”“你有什么担心”，开血常规和主动脉 CT 血管成像，刷新后核对。
数据见 backend/app/specialty_cases.tsv，列依次为专业编码、年龄性别、主诉、现病史、目标检查、结果、工作诊断、鉴别对象、评估计划、追问主题及原话。

## 覆盖边界

- 34 个一级、120 个二级专业及无二级专业的 17 个一级科目，共 137 个病例。新增练习每例 10 条病史事实，部分背景为共享的合成素材。
- 137 × 76 种初始报告组合：10054 个参考范围内、190 个异常、168 个需结合情境（含 163 个不适用）。320 份有可比数值参考，4 份含逐项偏高或偏低标识。计数为模板覆盖，不能据此推导真实患者检查阳性率。
- 18 个急性场景模拟延误，6 个场景在病情变化后新开检查时有联动；非急性场景提醒复评。30/120 分钟是教学时钟，不是临床截止时间。迟补评估保留半分比例，无关项目每项扣 0.25、最多扣合理性 1 分，均属项目设定。合理性目录未穷尽临床替代方案。病例及评分均为草稿。
- 真实问诊复验：将专用测试 MCP 服务与脚本指向同一绝对路径的独立 INTEGRATION_DB_PATH。由授权运行环境提供 NEXENT_BASE_URL、NEXENT_API_KEY、MCP_SERVICE_TOKEN、NEXENT_PATIENT_AGENT 与匹配的 NEXENT_PATIENT_PROTOCOL，执行 python scripts/check_specialty_rounds.py 新输出文件.json --live。逐轮要求已保存的 Nexent 来源、真实回执和非回退答案。此脚本不验证反馈智能体。不要把配置文件、凭据或实际患者数据提交进仓库。

## 本轮复核资料

以下仅用于核对标明的项目，不构成全库医学审核。参考值按示例实验室和单位展示，不给儿童、标记孕期的专科病例套用成人区间。
- [MedlinePlus 血常规](https://medlineplus.gov/ency/article/003642.htm)：白细胞、血红蛋白。
- [基础代谢组](https://medlineplus.gov/ency/article/003462.htm)、[钾](https://medlineplus.gov/ency/article/003484.htm)、[钠](https://medlineplus.gov/ency/article/003481.htm)、[氯](https://medlineplus.gov/ency/article/003485.htm)：数值及单位。
- [主动脉夹层](https://medlineplus.gov/ency/article/000181.htm)：病史、血压、增强 CT 等检查线索。
- [异位妊娠](https://medlineplus.gov/ency/article/000895.htm)：妊娠试验与超声是不同证据，不能仅凭阳性标记为异常诊断。
