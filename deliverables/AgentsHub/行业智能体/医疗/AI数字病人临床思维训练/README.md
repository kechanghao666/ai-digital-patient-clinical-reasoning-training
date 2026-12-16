# AI数字病人临床思维训练

**当前交付** · [固定源码 3d0343a](https://gitcode.com/kechanghao/AgentsHub/tree/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8) · [演示与分批记录](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-16-delivery/README.md) · [师生演示 5 分 17 秒](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-16-delivery/student-teacher.mp4)。模拟器录制 19/19 项通过。正式抽检、人工评分对照及现场验收仍待确认。下文旧批次版本仅用于追溯。

[工程复查](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/test-report.md)：该安装版与功能版 `6fad331` 仅相差文档。全量 1450 项、工程样本 12/12、浏览器师生流程 30/30、配对再练及异议流程 11/11 通过。浏览器使用隔离模拟器。交付配置按两份导出文件重新绑定；独立环境的三档推理实验不属于默认导入配置。

**历史修正**　只问咳痰时不再主动披露胸痛。[修正与复测](https://gitcode.com/kechanghao/AgentsHub/blob/a19b0f2a34163cef79d55a90b021aada81d6b0d3/docs/evidence/2026-12-16-score-simulation/README.md#演练后修正)覆盖两版肺炎病例，相关回归 210 项通过，工程样本 12/12。后文的平台及角色评分结果来自修正前批次。

**12 月 16 日[工程复测与逐次时延](https://gitcode.com/kechanghao/AgentsHub/blob/a19b0f2a34163cef79d55a90b021aada81d6b0d3/docs/evidence/2026-12-16-close/README.md)**　历史源码 a19b0f2。复合问答 12/12，真实平台五例闭环 5/5。浏览器五批首次正确且满足时限分别为 23/24、24/24、0/24、24/24、24/24。第三批有效正文全部超过 5 秒，重启隔离应用后连续两批达标，平台耗时波动原因未确认。[分项评分演练](https://gitcode.com/kechanghao/AgentsHub/blob/a19b0f2a34163cef79d55a90b021aada81d6b0d3/docs/evidence/2026-12-16-score-simulation/README.md)两轮分别为 11/15、14/15，保留初次差异和复算材料。仓库 CI 回执、评分材料适用范围及现场结果待确认。

**2026 年 12 月 16 日交付候选**　[历史源码 a19b0f2](https://gitcode.com/kechanghao/AgentsHub/tree/a19b0f2a34163cef79d55a90b021aada81d6b0d3) · [O9 九批复核](https://gitcode.com/kechanghao/AgentsHub/blob/b941ec16a6b30df16c6f48356805d6903df4f30b/docs/evidence/2026-12-15-feedback/README.md) · [真实 Nexent 评分实跑](https://gitcode.com/kechanghao/AgentsHub/blob/545685d3165b4613b95ddfa72d001eb26a1bfdb8/docs/evidence/2026-12-15-score-live-synthetic/README.md) · [严格问诊评测](https://gitcode.com/kechanghao/AgentsHub/blob/0795a8a681badd834bbb601baf642cbb740473b1/docs/evidence/2026-12-15-dialogue-strict/README.md) · [五分钟教学演示](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-14-release/student-teacher.mp4)

**提交前复核**　[逐项记录与复算](https://gitcode.com/kechanghao/AgentsHub/blob/a19b0f2a34163cef79d55a90b021aada81d6b0d3/docs/evidence/2026-12-15-submission/README.md)。应用 5dba544 全量 1380 项通过，合成用例 12/12，实际 Nexent 五例闭环 5/5。两批问诊工程首测各 18/20，复测各 20/20。固定八问按原逐字标准为 21/24，收窄腹泻回答后首次 22/24，单独复跑 24/24。保留全部失败记录。正式抽检与真人评分待完成。

**此前默认五例复验**　新训练按病例版本冻结检查决策。开立无关检查且到模拟第 10 分钟仍未安排关键检查、遗漏关键检查、延误处置三类错误共 15/15 触发并定位，对照误触发 0/15。真实 Nexent 反馈首次成功且引用对应事件 15/15。10 分钟只用于教学模拟。隔离副本 pytest 1370 项、工程样本 12 组、师生浏览器流程 18 步、构建与依赖检查均通过，远端 CI 待回执。[数据、截图与复算方法](https://gitcode.com/kechanghao/AgentsHub/blob/ce302d1dcbc4cffd3188bc15e34ba895b03678cb/docs/evidence/2026-12-15-default-decisions/README.md)

**此前四项复核**（[数据与复算](https://gitcode.com/kechanghao/AgentsHub/blob/7f89d77afe68c77cffa23a84b01a2fcefb47817c/docs/evidence/2026-12-15-four-checks/README.md)）：AI 对照设定首测 16/20、修复后原题 20/20；AI 模拟五环节评分两批分别 12/15、15/15。五例独立合成草稿的错误触发与定位 15/15，对照误触发 0/15。同机干净应用副本复用已配置的 Nexent 2.8.4 租户，重新导入两份公开包、核对 V1，五例真实问诊、封存和反馈 5/5。正式问答抽检、至少三名学生与教师独立评分、评审环境部署与现场抽样仍待完成。

[12 月 15 日 O9 九批实测](https://gitcode.com/kechanghao/AgentsHub/blob/b941ec16a6b30df16c6f48356805d6903df4f30b/docs/evidence/2026-12-15-feedback/README.md)：135 次首次运行完成 130 次，五批达到 O9 工程判定；修复后的第 8、9 批连续两批各 15/15、五例方向一致、零重试。所有失败保留在逐批数据中。

**12 月 15 日真实 Nexent 评分实跑：**真实病人/反馈适配器完成 CASE-001 v3 的 9 条实际训练轨迹，项目规则评分器均给出 14/14。三个身份、病例和动作路径为合成工程样本；这是真实系统对真实业务轨迹产生的评分，不是三名真人学生的成绩或师生一致率。详见[实跑报告](https://gitcode.com/kechanghao/AgentsHub/blob/545685d3165b4613b95ddfa72d001eb26a1bfdb8/docs/evidence/2026-12-15-score-live-synthetic/README.md)。

历史基线 f6ebd16 的全量 pytest 通过 1364 项；[复合问诊实测](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-15-dialogue/README.md)与[容器恢复演练](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/docker-recovery.md)均使用合成训练。使用独立师生账号在真实 Nexent 上执行五例各三轮。修复流式读取时限前两批分别完成 15/15 和 14/15，修复后连续两批各 15/15，零重试。教师原稿与封存证据已核对。[四批记录](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-14-review/README.md)保留失败与适用范围。此前 O10 固定八问三轮 24/24 达到时限。严格整事实主集 49/100，开发留出 21/40（[当前逐题报告](https://gitcode.com/kechanghao/AgentsHub/blob/0795a8a681badd834bbb601baf642cbb740473b1/docs/evidence/2026-12-15-dialogue-strict/README.md)），语音合成样本逐句匹配 11/20。本批使用教学草稿和合成身份。

### 历史记录

**2026 年 12 月 14 日联调。** 新版工程及安装基线 [e779e38](https://gitcode.com/kechanghao/AgentsHub/tree/e779e38cb4ed839161911bed614cf5e27cd1a380) 含前端构建、[复测记录](https://gitcode.com/kechanghao/AgentsHub/blob/e779e38cb4ed839161911bed614cf5e27cd1a380/docs/evidence/2026-12-14-release/README.md)和[五分钟师生演示](https://gitcode.com/kechanghao/AgentsHub/blob/e779e38cb4ed839161911bed614cf5e27cd1a380/docs/evidence/2026-12-14-release/student-teacher.mp4)。视频用合成教学数据和规则模拟器。真实 Nexent 五例三轮 O9 首批 14/15，CASE-002 第二轮反馈 502，第二批 15/15 且五例方向一致。O10 首答正确且五秒内可见、正确保存且六十秒内完成均 24/24。以下保留各批次原始结果。

**2026 年 12 月 13 日持久配置后复测。** Northbound 每用户会话上限持久设为 2,000 后，当批 O9 五例三轮完成 13/15，CASE-003 问诊 502、CASE-005 反馈 504，仅 3/5 病例完成且方向一致，整批未通过；同配置 O10 release-24 首答正确且 ≤5 秒为 24/24、完整正确保存且 ≤60 秒为 24/24，首正文 P50/P95 为 1951.5/3379.9 ms。前一批在持久设置前 O9 为 15/15，仍按独立批次保留。两批均为合成病例/账号的真实 Nexent 工程运行，不代表临床审核或真人评测。该批次的平台回执未提供模型 ID 或推理档。[持久配置后 O9/O10 证据](https://github.com/kechanghao666/ai-digital-patient-clinical-reasoning-training/blob/codex/feedback-protocol-fix/docs/evidence/2026-12-13-persistent-config-retest/README.md) · [配置变更前批次](https://github.com/kechanghao666/ai-digital-patient-clinical-reasoning-training/blob/codex/feedback-protocol-fix/docs/evidence/2026-12-13-post-storage-live-retest/README.md)。

**2026 年 12 月 13 日复测。** 工程 `2049464` 的两批真实学生网页首答均为 24/24 首次正确、5 秒内显示正文，且 60 秒内完成并核对保存。O9 五批完成数为 14/15、1/15、14/15、0/15、0/15，重复稳定性仍未通过。[本次复测与逐轮记录](https://gitcode.com/kechanghao/AgentsHub/blob/016a868e28f0a3988d53a224edad8493e8c04f29/docs/evidence/2026-12-13-o9-o10-retest/README.md)。本包仍为阶段版。安装基线 `016a868` 含反馈工具参数修正，已通过离线验证；上述真实测量来自 `2049464`，修正后的包须另做目标实例复验。

课题 1。学生针对合成病例进行问诊、开检查、读回报、写病历和提交诊疗推理。训练封存后系统按病例版本和量表评分，反馈智能体生成五环节教学草稿，由所属班级教师复核。教学模拟环境，非真实患者，不用于真实诊疗。

## 导入与运行

| 文件 | 用途 |
| --- | --- |
| `agent.json` | 数字病人。从当轮病例候选中选择事实；服务端校验后保存并显示回答。 |
| `feedback/agent.json` | 封存反馈。按病史采集、检查选择、鉴别诊断、诊断、治疗生成评语；事件和教学依据由服务端校验。 |
| `mcps/mcp-config.example.json` | 项目鉴权 MCP 注册示例。密钥在目标环境中配置。 |
| [IMPORT.md](IMPORT.md) | 模型、MCP、知识库映射和操作步骤。 |
| [CHECKLIST.md](CHECKLIST.md) | 复现实测、指标与评审待办。 |

Nexent v2.8.4。随包角色配置记录的病人模型为 Spark X2.5-1.7B、反馈模型为 Spark X2.6-4B；这不是最终型号选型结论。最新 O9/O10 回执没有记录实际模型型号和推理档，目标租户型号绑定、三档出站参数、双用户隔离及统一对话型号仍待平台管理员核验。病人只接收服务端授权的本轮候选，不挂载教学知识库。反馈角色具备三个反馈 MCP 工具和平台知识库检索能力，运行时使用 compact 协议；本次验证仅向反馈角色绑定本项目教学依据库。

1. 从[配套开源工程](https://gitcode.com/kechanghao/AgentsHub/tree/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8)检出固定版本 `3d0343adb1fa2d3decfaf2136888c6f57d3c87a8`。使用 Python 3.11 创建虚拟环境，运行 `python -m pip install --require-hashes -r requirements.lock`。前端使用 Node.js 24，在 `web` 目录运行 `npm ci`、`npm run build`。
2. 按 [IMPORT.md](IMPORT.md) 配置真实模式、鉴权 MCP、模型与知识库。分别导入、核对并发布两个角色。产品后端设置 `NEXENT_PATIENT_PROTOCOL=single`、`NEXENT_FEEDBACK_PROTOCOL=compact`，角色名填写目标平台实际发布的内部名称。
3. 从产品根目录启动 `python -m backend.app.mcp_server` 和 `python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000`。两进程共用本次训练的数据目录和可信回合库。教师建班布置任务，学生完成并封存训练，教师在反馈复核页面可查看模型草稿。模型超时或提交不合规时，页面保留失败状态。

## 证据与披露

[使用手册](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/user-guide.md) · [部署与账号](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/deployment.md) · [5 分 17 秒模拟器演示](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-16-delivery/student-teacher.mp4) · [AtomGit 工程记录](https://gitcode.com/kechanghao/AgentsHub/tree/topic1/development)

病例和教学轨迹均为合成数据。病例与依据为教学草稿，问答抽检及学生与教师评分对照待完成。项目采用 MIT 许可；模型由服务方提供，仓库不分发模型权重。Codex 用于工程实现、模拟测试与文档整理。依赖、模型与内容来源详见[第三方资源及 AI 使用披露](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/third-party-and-ai-disclosure.md)。

2026 年 12 月 8 日历史批次，五个合成病例连续三批共 24 次从学生点击到有效正文为 1.73–4.43 秒。[该批问诊记录](https://github.com/kechanghao666/ai-digital-patient-clinical-reasoning-training/blob/016a868e28f0a3988d53a224edad8493e8c04f29/docs/evidence/2026-12-08-patient-latency/README.md)与后续批次分开计数。2026 年 12 月 10 日晚间复测，首个有效正文 ≤5 秒为 9/24，完整且正确保存 ≤60 秒为 24/24；五例各三轮训练均完成且教师能读取原稿，结论方向一致 4/5。首字与重复稳定性仍待达标。[12 月 10 日复测](https://github.com/kechanghao666/ai-digital-patient-clinical-reasoning-training/blob/f03759884f2953e4711ea706a0ec4233114a3ba4/docs/evidence/2026-12-10-o9-o10-formal/README.md)单列应用基线、分母与失败情况。

同机新建的独立 Nexent 实例完成了五例训练。浏览器八问的回答与保存记录全部一致，7/8 在 5 秒内显示，最慢 5.0299 秒。现场按部署文档在干净环境演示。[独立实例逐例记录](https://github.com/kechanghao666/ai-digital-patient-clinical-reasoning-training/blob/016a868e28f0a3988d53a224edad8493e8c04f29/docs/evidence/2026-12-08-independent-nexent/README.md)
