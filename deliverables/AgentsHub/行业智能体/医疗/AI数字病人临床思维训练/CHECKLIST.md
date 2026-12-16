# 独立实例复验清单

**当前交付** · [固定源码 3d0343a](https://gitcode.com/kechanghao/AgentsHub/tree/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8) · [演示与分批记录](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-16-delivery/README.md) · [师生演示 5 分 17 秒](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-16-delivery/student-teacher.mp4)。模拟器录制 19/19 项通过。正式抽检、人工评分对照及现场验收仍待确认。下文旧批次版本仅用于追溯。

[工程复查](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/test-report.md)：该安装版与功能版 `6fad331` 仅相差文档。全量 1450 项、工程样本 12/12、浏览器师生流程 30/30、配对再练及异议流程 11/11 通过。浏览器使用隔离模拟器。交付配置按两份导出文件重新绑定；独立环境的三档推理实验不属于默认导入配置。

**12 月 16 日[工程复测与逐次时延](https://gitcode.com/kechanghao/AgentsHub/blob/a19b0f2a34163cef79d55a90b021aada81d6b0d3/docs/evidence/2026-12-16-close/README.md)**　历史源码 a19b0f2。复合问答 12/12，真实平台五例闭环 5/5。浏览器五批首次正确且满足时限分别为 23/24、24/24、0/24、24/24、24/24。第三批有效正文全部超过 5 秒，重启隔离应用后连续两批达标，平台耗时波动原因未确认。[分项评分演练](https://gitcode.com/kechanghao/AgentsHub/blob/a19b0f2a34163cef79d55a90b021aada81d6b0d3/docs/evidence/2026-12-16-score-simulation/README.md)两轮分别为 11/15、14/15，保留初次差异和复算材料。仓库 CI 回执、评分材料适用范围及现场结果待确认。

**12 月 16 日交付候选**　[历史源码 a19b0f2](https://gitcode.com/kechanghao/AgentsHub/tree/a19b0f2a34163cef79d55a90b021aada81d6b0d3) · [O9 九批复核](https://gitcode.com/kechanghao/AgentsHub/blob/b941ec16a6b30df16c6f48356805d6903df4f30b/docs/evidence/2026-12-15-feedback/README.md) · [真实 Nexent 评分实跑](https://gitcode.com/kechanghao/AgentsHub/blob/545685d3165b4613b95ddfa72d001eb26a1bfdb8/docs/evidence/2026-12-15-score-live-synthetic/README.md) · [严格问诊评测](https://gitcode.com/kechanghao/AgentsHub/blob/0795a8a681badd834bbb601baf642cbb740473b1/docs/evidence/2026-12-15-dialogue-strict/README.md) · [五分钟教学演示](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-14-release/student-teacher.mp4)

**提交前复核**　[逐项记录与复算](https://gitcode.com/kechanghao/AgentsHub/blob/a19b0f2a34163cef79d55a90b021aada81d6b0d3/docs/evidence/2026-12-15-submission/README.md)。应用 5dba544 全量 1380 项通过，合成用例 12/12，实际 Nexent 五例闭环 5/5。两批问诊工程首测各 18/20，复测各 20/20。固定八问按原逐字标准为 21/24，收窄腹泻回答后首次 22/24，单独复跑 24/24。保留全部失败记录。正式抽检与真人评分待完成。

**此前默认五例复验**　新训练按病例版本冻结检查决策。开立无关检查且到模拟第 10 分钟仍未安排关键检查、遗漏关键检查、延误处置三类错误共 15/15 触发并定位，对照误触发 0/15。真实 Nexent 反馈首次成功且引用对应事件 15/15。10 分钟只用于教学模拟。隔离副本 pytest 1370 项、工程样本 12 组、师生浏览器流程 18 步、构建与依赖检查均通过，远端 CI 待回执。[数据、截图与复算方法](https://gitcode.com/kechanghao/AgentsHub/blob/ce302d1dcbc4cffd3188bc15e34ba895b03678cb/docs/evidence/2026-12-15-default-decisions/README.md)

**此前四项复核**（[数据与复算](https://gitcode.com/kechanghao/AgentsHub/blob/7f89d77afe68c77cffa23a84b01a2fcefb47817c/docs/evidence/2026-12-15-four-checks/README.md)）：AI 对照设定首测 16/20、修复后原题 20/20；AI 模拟五环节评分两批分别 12/15、15/15。五例独立合成草稿的错误触发与定位 15/15，对照误触发 0/15。同机干净应用副本复用已配置的 Nexent 2.8.4 租户，重新导入两份公开包、核对 V1，五例真实问诊、封存和反馈 5/5。正式问答抽检、至少三名学生与教师独立评分、评审环境部署与现场抽样仍待完成。

[12 月 15 日 O9 九批实测](https://gitcode.com/kechanghao/AgentsHub/blob/b941ec16a6b30df16c6f48356805d6903df4f30b/docs/evidence/2026-12-15-feedback/README.md)：135 次首次运行完成 130 次，五批达到 O9 工程判定；修复后的第 8、9 批连续两批各 15/15、五例方向一致、零重试。失败批次及原始分母均保留。

**12 月 15 日真实 Nexent 评分实跑：**真实病人/反馈适配器完成 CASE-001 v3 的 9 条实际训练轨迹，项目规则评分器均给出 14/14。三个身份、病例和动作路径为合成工程样本；这是真实系统对真实业务轨迹产生的评分，不是三名真人学生的成绩或师生一致率。详见[实跑报告](https://gitcode.com/kechanghao/AgentsHub/blob/545685d3165b4613b95ddfa72d001eb26a1bfdb8/docs/evidence/2026-12-15-score-live-synthetic/README.md)。

历史基线 f6ebd16 的全量 pytest 通过 1364 项；[复合问诊实测](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-15-dialogue/README.md)与[容器恢复演练](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/docker-recovery.md)均使用合成训练。使用独立师生账号在真实 Nexent 上执行五例各三轮。修复流式读取时限前两批分别完成 15/15 和 14/15，修复后连续两批各 15/15，零重试。教师原稿与封存证据已核对。[四批记录](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-14-review/README.md)保留失败与适用范围。此前 O10 固定八问三轮 24/24 达到时限。严格整事实主集 49/100，开发留出 21/40（[当前逐题报告](https://gitcode.com/kechanghao/AgentsHub/blob/0795a8a681badd834bbb601baf642cbb740473b1/docs/evidence/2026-12-15-dialogue-strict/README.md)），语音合成样本逐句匹配 11/20。本批使用教学草稿和合成身份。

2026 年 12 月 15 日评分实跑进一步确认真实 Nexent 业务链路可执行：CASE-001 v3 九条实际封存轨迹的系统规则分均为 14/14。演示身份、病例和冻结动作脚本均为合成工程输入；真人学生为 0、教师独立评分为 0，不能据此计算官方评分一致率。

### 历史记录

**2026 年 12 月 14 日联调。** 新版工程及安装基线 [e779e38](https://gitcode.com/kechanghao/AgentsHub/tree/e779e38cb4ed839161911bed614cf5e27cd1a380) 含前端构建、[复测记录](https://gitcode.com/kechanghao/AgentsHub/blob/e779e38cb4ed839161911bed614cf5e27cd1a380/docs/evidence/2026-12-14-release/README.md)和[五分钟师生演示](https://gitcode.com/kechanghao/AgentsHub/blob/e779e38cb4ed839161911bed614cf5e27cd1a380/docs/evidence/2026-12-14-release/student-teacher.mp4)。视频用合成教学数据和规则模拟器。真实 Nexent 五例三轮 O9 首批 14/15，CASE-002 第二轮反馈 502，第二批 15/15 且五例方向一致。O10 首答正确且五秒内可见、正确保存且六十秒内完成均 24/24。以下保留各批次原始结果。

> 状态说明：
> - ✅ 已验证（离线/本机）
> - ⚠️ 结构已准备，需实例授权后验证
> - ❌ 缺失/待平台导出
> - 🎲 需评审现场抽取后记录

## 1. 交付结构

| 项 | 状态 | 说明 |
|---|---|---|
| README.md | ✅ | 实现概述、依赖、运行入口 |
| IMPORT.md | ✅ | 平台导入步骤 |
| CHECKLIST.md | ✅ | 本文件 |
| mcps/mcp-config.example.json | ✅ | 自定义 MCP 注册示例（无凭据） |
| `agent.json`、`feedback/agent.json` | ✅ | 12 月 8 日从来源工作台导出，当时的两个公开副本通过平台导入格式校验；12 月 15 日已将修正后两份公开包重绑并回导，核对 V1 并复验五例 |
| skills/ | N/A | 未使用平台 Skill |
| mcps/ | ✅ | 代码在 `backend/app/mcp_server.py`，示例配置已提供 |

在当前产品分支根目录运行 `python scripts/verify_delivery_package.py`，报告写到标准输出。缺任一角色导出、有结构错误或命中凭据模式时退出码为 2。检查同时核对两个根角色的工具名、来源和聊天元数据开关。反馈角色可额外使用平台内置知识检索。将审查工件写在公开包目录之外。

导出原件到位后的脱敏流程已脚本化：`python scripts/prepare_delivery_exports.py --patient <受保护原件> --feedback <受保护原件> --review-out <审查工件路径>`。它校验导出结构、按 IMPORT.md 第 4 步脱敏（凭据模式与密钥类字段）、生成两份公开副本并产出逐项脱敏审查工件（含实例专属资源的人工映射清单），最后以包验证器兜底。原件保留在受保护目录，不进仓库；公开副本只生成一次。

## 2. 依赖与构建

| 项 | 状态 | 命令/位置 |
|---|---|---|
| Python 3.11 锁文件 | ✅ | `requirements.lock` |
| npm 锁文件 | ✅ | `web/package-lock.json` |
| 后端全量测试 | ✅ | `.\.venv\Scripts\python.exe -m pytest -q` （以该次输出为准） |
| 前端类型检查 | ✅ | `npm run typecheck`（在 `web/`） |
| 前端构建 | ✅ | `npm run build`（在 `web/`） |
| npm 审计 | ✅ | 0 vulnerabilities |

## 3. 自定义 MCP

| 项 | 状态 | 说明 |
|---|---|---|
| MCP 代码存在 | ✅ | `backend/app/mcp_server.py` |
| 工具签名安全 | ✅ | 不接收 session/owner/case/version/fact 文本/分数 |
| Bearer 鉴权 | ✅ | `MCP_SERVICE_TOKEN` ≥16 字符 |
| 提交边界记录 | ✅ | `turn_boundaries` 表记录 committed/rejected/not_open/failed |
| 平台连通性 | ✅ | 独立目标已重新注册、启用、扫描并实测五例 |

## 4. 平台角色与协议

两个公开文件分别来自本机 Nexent v2.8.4 的正式命名角色。对公开副本重绑租户、MCP 地址和反馈知识库索引，使用新角色名导入并发布，接口均返回 200。重新导出核对了提示词、模型、推理参数、聊天元数据和工具参数。来源工作台和复验角色共用同一个 Nexent 实例；应用、账号及训练库独立。

## 5. 五病例平台复验（2026-12-08，原双工具配置）

使用公开包重新导入的病人和反馈角色。每例从合成学生登录开始，完成问诊、开单、读回报、病历、诊断、模拟处置、封存和规则评分。成功样本均核对学生端“待教师复核”、所属班教师可读的五环节模型草稿及保存记录。评分是本次脚本的实得分。

| 病例 | 首次运行 | 失败后新训练复验 | 已回报检查数 | 封存得分 |
| --- | --- | --- | ---: | ---: |
| CASE-001 v3 | 反馈: HTTP 502 | 通过 | 2 | 10.0/14.0 |
| CASE-002 v2 | 问诊: HTTP 502 | 通过 | 3 | 11.0/17.0 |
| CASE-003 v2 | 通过 | — | 3 | 12.0/17.0 |
| CASE-004 v2 | 反馈: HTTP 502 | 通过 | 3 | 11.0/16.0 |
| CASE-005 v2 | 通过 | — | 3 | 10.0/17.0 |

原双工具交付包首次通过 2/5；首次失败的三例各单独复验一次，3/3 通过。真实学生浏览器单问从点击到可见正文 9.1661 秒，响应头到达为 9.1641 秒，页面正文与保存事件一致。首字目标为 5 秒，本次未达到。

### 新版单次提交配置

从本机已发布的病人智能体导出，脱敏后在同一平台重新导入、发布并比对提示词、模型、协议参数和工具。使用有独立账号的合成学生完成五例 API 闭环，问诊首次全部成功（2.008–4.189 秒）。其中四例首次完成反馈，CASE-003 的反馈第一次 HTTP 502，单独新开一次训练后通过。两批各八问的学生浏览器测试使用回导后的公开配置，另有来源角色一批八问。完整结果见项目问诊实测记录。

### 同机独立实例（2026-12-08）

全新 Compose 项目使用独立网络与空数据卷，在新租户重新配置三个模型、启用并扫描 MCP、处理 9 份教学草稿。两角色回导后重新导出，核对工具、模型参数、聊天元数据以及反馈角色的索引，并在目标实例发布。一次准备运行因应用未启用开发模式，五例在开训入口均返回 404。使用合成草稿演练配置后的首轮真实训练五例均通过，学生可见待审状态，教师分别读回五环节反馈。逐例问诊耗时、分数和步骤在产品仓库 `docs/evidence/2026-12-08-independent-nexent/full-five.json`。

## 6. 现场随机抽取记录（12 月 9 日）

| 类型 | 数量 | 抽取内容 | 结果 | 备注 |
|---|---|---|---|---|
| 通用现场随机 | ≥3 | 待评审抽取后填写 | — | 每次抽取须从同一病例版本定位问诊、开单、回报、病历、封存、评分与反馈 |
| 课题专项随机 | 1 | 待评审抽取后填写 | — | 从五科病例中抽取 |

## 7. 性能与验收指标

| 指标 | 当前状态 | 说明 |
|---|---|---|
| 首个有效正文 ≤5 秒 | 12 月 14 日追加批次 24/24 | 首次正确，首正文 P50/P95 为 2623/3744 ms，最慢 4140 ms。型号和推理档未随回执记录。 |
| 完整且正确保存 ≤60 秒 | 12 月 14 日追加批次 24/24 | 完整回答并保存回读 P50/P95 为 2633/3758 ms，最大 4172 ms；见[追加验收记录](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-14-acceptance/README.md)。 |
| 五例各三轮结论方向一致 | 工程复测通过 | [独立账号四批复核](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-14-review/o9-account-runs.json)，修复后连续两批各 15/15。此前 CASE-003 问诊 502 与 CASE-002 反馈 504 保留。 |
| 20 轮问答一致率 ≥95% | 待评审 | AI 首测 16/20，修复后同题 20/20，待评审抽检 |
| ≥3 名学生与专家分项一致率 ≥85% | 待真人对照 | AI 模拟 A 批 12/15、B 批 15/15，真人样本 0 |
| 明显错误决策触发率 100% | 演练通过 | 默认五例 15/15 触发并定位，15 个对照均未误触发，真实反馈引用正确 15/15 |

见[12 月 14 日历史 O9/O10 追加结果](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-14-acceptance/README.md)、[持久配置后历史批次](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-13-persistent-config-retest/README.md)、[配置变更前历史批次](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-13-post-storage-live-retest/README.md)、[更早失败批次](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-13-o9-o10-retest/README.md)及[12 月 10 日历史批次](https://github.com/kechanghao666/ai-digital-patient-clinical-reasoning-training/blob/f03759884f2953e4711ea706a0ec4233114a3ba4/docs/evidence/2026-12-10-o9-o10-formal/README.md)。最新 O9 批 8、9 的实际模型型号与推理档未记录。

## 8. 课题验收待办

- 对应交付版本通过仓库 CI，构建成功且无高危安全告警。
- 评审对照病例设定抽检 20 轮问答，一致率 ≥95%。
- 将至少 3 名学生的五环节系统分项评分与教师人工评分对照，一致率 ≥85%。记录格式由评审安排。
- 按文档在干净环境一次部署成功，现场随机抽取至少 3 条用例，课题专项随机演示 1 个病例。复算时核对错误决策触发率 100% 及反馈定位、时延与重复执行一致性。
- 上游 PR 合入 main 后，在原 PR 评论或活动帖附合入链接申请验收。

[课题 1 原始要求](https://gitcode.com/ModelEngine/AgentsHub/blob/main/需求包详情与交付要求.md#topic-01) · [活动公告](https://gitcode.com/org/ModelEngine/discussions/26)
