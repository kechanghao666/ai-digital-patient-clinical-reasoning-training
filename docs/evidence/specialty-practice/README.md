# 专科练习与即时回报复核

在项目根目录执行 `python scripts/check_specialty_rounds.py 新输出文件.json`。输出文件必须不存在。

## 第三版复验

[逐例报告与复查索引](report-index.md)由 `python -X utf8 scripts/specialty_report_index.py` 生成。
隔离演示服务启用全部科室后，设置 BASE 为本机地址，在仓库根目录执行 `node web/e2e/specialty-recheck.mjs`。默认使用 Edge，也可用 CHROME 指定已安装的浏览器。

[第三版逐例记录](rounds-v3.json)：本地模拟 137/137，问诊 1061 轮，全部生成并回读教学反馈。五个核心病例各验证开场一问、首项检查、封存、反馈；132 个专科病例各八问，另按预设答案提交鉴别、诊断与处置。真实问诊和反馈回执均为 0。不是学习效果或临床评审结论。

- 132 例保留 v1、v2，新增 v3，包含 132 种生活影响描述、部分专科背景及用药、过敏、家庭线索。可依次问“哪里不舒服”“然后呢”“还有呢”。部分背景仍共用合成素材。
- 137 × 76 个初始报告：9986 个参考范围内、242 个异常、184 个需判断（含 175 个不适用）。638 份带数值区间，9 份有高低标识，2246 份显示影像所见。81 例有专门关联结果；其余项目可使用模拟参考模板。参考区间不用于诊断或计分。
- 18 个急性场景共 22 条观察路径。示例 SIM-0405：血氧 98% → 推进 30 分钟，原单复查 88% → 执行急诊评估或同步会诊 → 复查 94% → 床旁复评，暂时稳定。每次复查是独立订单，保留原样本与费用。补救后复查结果为教学分支，并非真实疗效预测。114 个非急性练习按教学时钟提醒复评。考核保留模拟时钟；关闭提示的练习仍支持即时报告。
- 132 例核验联合评估得分、随后仅对症离院失分、再纠正保留一半处置分。可选检查免扣分，不代替主项。单侧隐睾场景以已定位的专科查体为依据，不要求额外影像。
- `python -m pytest tests/test_specialty_practice.py -q` 包含 132 例各八轮连续问答的本地事实选择和回答渲染复核（与 API 轮次分开，不合并计数），覆盖新旧版本、全部目录、检查结果与异常标记、重复开单及补救复查。Edge 1366、390 像素下验证 SIM-0405 开单、推进、复查、补救、再次复查、床旁复评和刷新。Docker 隔离加载 137 例。
- 真实联调：使用独立测试 MCP 共享的绝对路径 INTEGRATION_DB_PATH，由运行环境提供 NEXENT_BASE_URL、NEXENT_API_KEY、MCP_SERVICE_TOKEN、NEXENT_PATIENT_AGENT、NEXENT_FEEDBACK_AGENT 和匹配的两角色协议，执行 `python scripts/check_specialty_rounds.py 新输出文件.json --live`。逐问及反馈检查已存来源、真实平台标识和请求编号；无回执不通过。报告只存计数、失败阶段及状态码。

### 运行记录

- 功能提交 `8394a3d`。前端类型检查和构建通过。离线容器加载 137 例，SIM-0405 版本 3。
- 首次全量运行 1458 通过、1 失败：`test_peer_receives_stop_and_ack_is_distinct_from_worker_exit` 显示 stop_outcome=timeout，单独重跑通过。未改变超时设置或断言。全量复跑 1459 项通过（532.97 秒），另在收集后新增的连续追问与切换话题用例单独通过。
- `--live` 预检未通过：本轮进程未加载服务地址、平台授权、MCP 服务授权、共享测试库和两角色配置。未发送真实请求。

## 旧版记录（v2）

[逐例结果](rounds.json)来自隔离本地模拟。137 例、797 轮，真实模型回执 0。
原有五例检查开场问答、首项检查与封存；其余 132 例 v2 每例六轮问答，回读回答、事实、首项检查，按预制答案提交鉴别证据、诊断和处置，核对量表逐项命中。
这是可达性测试，答案来自病例，不是学生成绩或独立医学验证。全量 pytest 1456 项通过，前端 typecheck/build 通过。

## 使用

开发演示使用 APP_ENV=development、APP_AUTH_MODE=demo、NEXENT_MODE=simulator，必须指定隔离的 APP_DATA_DIR 和 INTEGRATION_DB_PATH。
仅在演示目录配置所有科室；正式环境仍按本校目录和发布状态过滤。练习页请求 instant，按模拟时间的旧调用、考核限制及已经封存的原始结果保留。
选 SIM-0406，依次问“哪里不舒服”“然后呢”“以前得过什么病”“平时吃什么药”“你有什么担心”，开血常规和主动脉 CT 血管成像，刷新后核对。
数据见 backend/app/specialty_cases.tsv，列依次为专业编码、年龄性别、主诉、现病史、目标检查、结果、工作诊断、鉴别对象、评估计划、追问主题及原话。

## 覆盖边界

- 34 个一级、120 个二级专业及无二级专业的 17 个一级科目，共 137 个病例。新增练习每例 10 条病史事实，部分背景为共享的合成素材。
- 137 × 76 种初始报告组合：10054 个参考范围内、190 个异常、168 个需结合情境（含 163 个不适用）。320 份有可比数值参考，4 份含逐项偏高或偏低标识。计数为模板覆盖，不能据此推导真实患者检查阳性率。
- 18 个急性场景模拟延误，6 个场景在病情变化后新开检查时有联动；非急性场景提醒复评。30/120 分钟是教学时钟，不是临床截止时间。迟补评估保留半分比例，无关项目每项扣 0.25、最多扣合理性 1 分，均属项目设定。合理性目录未穷尽临床替代方案。病例及评分均为草稿。
- 真实问诊复验：将专用测试 MCP 服务与脚本指向同一绝对路径的独立 INTEGRATION_DB_PATH。由授权运行环境提供 NEXENT_BASE_URL、NEXENT_API_KEY、MCP_SERVICE_TOKEN、NEXENT_PATIENT_AGENT 与匹配的 NEXENT_PATIENT_PROTOCOL，执行 python scripts/check_specialty_rounds.py 新输出文件.json --live。逐轮要求已保存的 Nexent 来源、真实回执和非回退答案。旧版脚本未验证反馈智能体，现行脚本见上。不要把配置文件、凭据或实际患者数据提交进仓库。

## 本轮复核资料

- [综合代谢组](https://medlineplus.gov/ency/article/003468.htm)：ALT、AST、白蛋白及总胆红素。
- [血气](https://medlineplus.gov/ency/article/003855.htm)：海平面血气示例及海拔限制。
- [纤维蛋白原](https://medlineplus.gov/ency/article/003650.htm)：模拟成人参考范围。

以下仅用于核对标明的项目，不构成全库医学审核。参考值按示例实验室和单位展示，不给儿童、标记孕期的专科病例套用成人区间。
- [MedlinePlus 血常规](https://medlineplus.gov/ency/article/003642.htm)：白细胞、血红蛋白。
- [基础代谢组](https://medlineplus.gov/ency/article/003462.htm)、[钾](https://medlineplus.gov/ency/article/003484.htm)、[钠](https://medlineplus.gov/ency/article/003481.htm)、[氯](https://medlineplus.gov/ency/article/003485.htm)：数值及单位。
- [主动脉夹层](https://medlineplus.gov/ency/article/000181.htm)：病史、血压、增强 CT 等检查线索。
- [异位妊娠](https://medlineplus.gov/ency/article/000895.htm)：妊娠试验与超声是不同证据，不能仅凭阳性标记为异常诊断。
