# 独立实例复验清单

**12 月 14 日追加复测**　[安装源码 5471873](https://gitcode.com/kechanghao/AgentsHub/tree/5471873cfc43fe97ff7057caa1a88dd324e4249a) · [逐批结果](https://gitcode.com/kechanghao/AgentsHub/blob/5471873cfc43fe97ff7057caa1a88dd324e4249a/docs/evidence/2026-12-14-close/README.md)。Nexent 会话容量调整后，24 问首次正确、五秒内可见且六十秒内保存均通过。带班级的五例三轮复测依次完成 13、15、15 次，每批 15 次。后两批均五例方向一致，先前的容量和超时失败另列。医学审核、正式教学和目标实例验收待完成。

**2026 年 12 月 14 日联调。** 新版工程及安装基线 [e779e38](https://gitcode.com/kechanghao/AgentsHub/tree/e779e38cb4ed839161911bed614cf5e27cd1a380) 含前端构建、[复测记录](https://gitcode.com/kechanghao/AgentsHub/blob/e779e38cb4ed839161911bed614cf5e27cd1a380/docs/evidence/2026-12-14-release/README.md)和[五分钟师生演示](https://gitcode.com/kechanghao/AgentsHub/blob/e779e38cb4ed839161911bed614cf5e27cd1a380/docs/evidence/2026-12-14-release/student-teacher.mp4)。视频用合成教学数据和规则模拟器。真实 Nexent 五例三轮 O9 首批 14/15，CASE-002 第二轮反馈 502，第二批 15/15 且五例方向一致。O10 首答正确且五秒内可见、正确保存且六十秒内完成均 24/24。平台档位实传、目标实例重新导入、临床与真人教学评审待验证。以下保留各批次原始结果。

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
| `agent.json`、`feedback/agent.json` | ✅ | 12 月 8 日从来源工作台导出，当时的两个公开副本通过平台导入格式校验；12 月 13 日反馈参数修正后已做离线校验，待回导 |
| skills/ | N/A | 未使用平台 Skill |
| mcps/ | ✅ | 代码在 `backend/app/mcp_server.py`，示例配置已提供 |

在当前产品分支根目录运行 `python scripts/verify_delivery_package.py`，报告写到标准输出。缺任一角色导出、有结构错误或命中凭据模式时退出码为 2。检查同时核对两个根角色的工具名、来源和聊天元数据开关。反馈角色可额外使用平台内置知识检索。将审查工件写在公开包目录之外。目标租户、知识可见范围和实际绑定在独立实例复验。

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

原双工具交付包首次通过 2/5；首次失败的三例各单独复验一次，3/3 通过。真实学生浏览器单问从点击到可见正文 9.1661 秒，响应头到达为 9.1641 秒，页面正文与保存事件一致。首字目标为 5 秒，本次未达到。真实平台连续稳定性和独立干净实例复现仍待验证。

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
| 首个有效正文 ≤5 秒 | 持久配置后 release-24：24/24 | 2026-12-13，首次回答正确且达时；首正文 P50/P95 为 1951.5/3379.9 ms。型号 ID/推理档未从平台回执取得。 |
| 完整且正确保存 ≤60 秒 | 持久配置后 release-24：24/24 | 2026-12-13，显示结果与保存事件一致；失败及重试均为 0。 |
| 五例各三轮结论方向一致 | 持久配置后最新批次未通过 | 15 轮中 13 轮完整、2 轮失败，只有 3/5 病例方向一致；CASE-003 问诊 502、CASE-005 反馈 504。配置变更前的 15/15 O9 成功批次另存，不替代本批。 |
| 20 轮问答一致率 ≥95% | ❌ | 未开展独立盲测/专家评审 |
| ≥3 名学生与专家分项一致率 ≥85% | ❌ | 未开展 |
| 明显错误决策触发率 100% | ❌ | 临床分支未最终审核 |

见[持久配置后 O9/O10 证据](https://github.com/kechanghao666/ai-digital-patient-clinical-reasoning-training/blob/codex/feedback-protocol-fix/docs/evidence/2026-12-13-persistent-config-retest/README.md)、[配置变更前 O9/O10 批次](https://github.com/kechanghao666/ai-digital-patient-clinical-reasoning-training/blob/codex/feedback-protocol-fix/docs/evidence/2026-12-13-post-storage-live-retest/README.md)、[更早失败批次](https://gitcode.com/kechanghao/AgentsHub/blob/016a868e28f0a3988d53a224edad8493e8c04f29/docs/evidence/2026-12-13-o9-o10-retest/README.md)及[12 月 10 日历史批次](https://github.com/kechanghao666/ai-digital-patient-clinical-reasoning-training/blob/f03759884f2953e4711ea706a0ec4233114a3ba4/docs/evidence/2026-12-10-o9-o10-formal/README.md)。反馈导出回导及最终目标实例仍须复验。

## 8. 已知缺失与开放项

- 12 月 8 日的两份公开导出已在同机独立实例重绑、发布并完成五例复测。当前反馈导出修正了 `search_teaching_basis.stage` 参数，需要在目标实例重新验证。异机冷部署与评审现场抽样仍待执行。
- 已获模型调用授权。本批次使用真实模型完成同实例回导、师生复验与单问测量。
- 医学审核、临床分支、教学歧义（CAP 4 评分差异 + 10 待审场景）待裁决。
- 学生/专家真实评测、上游 PR 合入与验收申请按活动流程办理。
