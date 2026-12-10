# 正式平台包与发布条件核对（2026-11-29）

## 2026-12-02 续接核验

本机 Nexent Docker 服务组仍在运行；`http://127.0.0.1:3000` 的只读 HEAD 返回 200。但交付目录内病人 `agent.json` 与反馈 `feedback/agent.json` 仍缺失，目标实例导入、知识绑定和当前发布版本未核验。当前 PowerShell 进程没有 `NEXENT_BASE_URL`、`NEXENT_API_KEY`、`MCP_SERVICE_TOKEN` 或两个 agent 名称变量；这不检查也不推断其他受保护配置。Edge 当时有用户操作，Computer Use 的两次本地 UI 导航均被中断，没有平台状态变更。未进行真实调用或消耗预算。逐项只读观测及恢复步骤见[2026-12-02平台就绪核验](evidence/2026-12-02-platform-readiness/README.md)。

12 月 1 日晚间已选定两份本地复验候选，脱敏副本通过文件检查及本机容器导入格式校验。用户已授权项目使用所配置的九个模型。独立实例的导入、知识绑定和五例运行仍待完成。见[12 月 1 日晚间工程交接与复跑记录](evidence/2026-12-01-engineering-handoff/README.md)。

**12 月 1 日更新。** AtomGit 与 GitHub 过程发布已经完成。受保护位置已有七份历史导出候选，待选定正式角色及实例资源映射；交付目录内仍缺两份最终公开配置。下列 11 月 29 日的 Fork 待推送记录保留为历史快照。见[当前交付状态](status-review.md)。

本页只记录核对事实与待授权动作，不代替平台导出、实例导入或官方验收。接手基线：`codex/feedback-protocol-fix` 的 `8a8aa0192c19523556bbdac712a8d8aaa0083947`；本轮核对提交 `85650e59eab04bbcb66eb63da860f3915343f5f7`；实际运行环境为 Windows 11、Python 3.11.18、Node 24.18.0。

## 1. 当前事实

| 条件 | 核对结果 | 证据 |
| --- | --- | --- |
| 获授权的病人平台导出原件 | 未取得；`agent.json` 缺失 | `deliverables/AgentsHub/行业智能体/医疗/AI数字病人临床思维训练/agent.json` 不存在 |
| 获授权的反馈平台导出原件 | 未取得；`feedback/agent.json` 缺失 | 同一交付目录下 `feedback/agent.json` 不存在 |
| 交付包离线验证 | 不通过（缺两份导出，验证器 exit 2） | `docs/evidence/2026-11-29-release-gate/verify-delivery-package.json` |
| 独立 Nexent 实例与导入权限 | 未提供实例地址、管理员账号或导入授权 | 仓库与本机环境无对应受保护配置；不以模拟器替代 |
| 新增真实模型调用额度 | 0；未取得新预算 | 历史首字 ≤5 秒仍为 0/3，三问 9.920/8.187/8.338 秒；本轮不请求供应商 |
| AtomGit Fork 远端 | `https://atomgit.com/kechanghao/AgentsHub.git` 的 `main` = `1cf9655cc212d64876071617292a5e0721d103e7` | 只读 `git ls-remote` |
| AtomGit Fork 本地 | `c6e560e12a232949f570919e16ad31501c70483b`，`main` 干净，领先远端 3 个提交 | 本地 Fork 工作副本；三个提交作者均为柯长浩 |
| AtomGit 推送认证 | 缺失；`git push --dry-run` 无法读取用户名（未反复重试） | 本机凭据助手未提供 AtomGit 可用凭据 |
| GitHub 过程仓库 | `origin/codex/feedback-protocol-fix` 与本地基线一致；PR #1 open | GitHub CLI 认证为 `kechanghao666`；PR `#1` 标题“完善可信问诊反馈、数据隔离及可复盘教学工作台” |

本机未找到其他可归属的 AtomGit Fork 工作副本；上述 Fork 状态来自受保护工作目录中的真实 Git 仓库。Fork 的 3 个未发布提交是发布事项，不是 GitHub 分支 CI 的一部分。

## 2. 原件、权限与预算清单

两份获授权的平台原件到位后即可在受保护目录进行离线脱敏、资源映射和包验证。目标实例权限用于后续导入与重绑，调用预算用于真实运行，现场抽取由评审记录。分别保留每一步的实际结果。

| 类别 | 需要的原件/权限 | 核验要点 |
| --- | --- | --- |
| 病人导出 | 授权平台实际导出的病人智能体 JSON（含 `agent_id`、`agent_info`、`prompt`） | 导出时间、实例、版本号、提示词 SHA-256、原始字节哈希；放入受保护目录，不入仓库 |
| 反馈导出 | 授权平台实际导出的反馈智能体 JSON（review_tool 或 compact 协议之一） | 与病人导出的角色、版本、模型和知识库分别核对；不得混用协议 |
| 平台权限 | 目标实例的导入/发布/工具扫描/知识库挂载权限 | 至少一名管理员或授权操作者；记录账号与操作时间，不记录口令/令牌 |
| 模型额度 | 病人、反馈与嵌入模型的实际可用额度和计费口径 | 先做连通性验证，再跑五病例与性能测量；额度不足时只记录为未测 |
| MCP 部署 | 同目录 `APP_DATA_DIR`、`INTEGRATION_DB_PATH`、`KNOWLEDGE_DIR`，可达的 MCP URL 与 Bearer 令牌 | 令牌只放受保护服务配置；`MCP_SERVICE_TOKEN` ≥16 字符 |
| 现场与验收 | 评审抽取单、操作者、设备/浏览器/实例版本、时间 | 12 月 9 日通用随机 ≥3 条与专项随机 1 例另行记录 |

## 3. 两个角色的目标配置（导入时逐项记录）

| 项目 | 病人智能体 | 反馈智能体 |
| --- | --- | --- |
| 平台工具 | 仅 `get_turn_context`、`submit_fact_selection` | `review_tool`：`get_sealed_review`、`search_teaching_basis`、`submit_feedback`；`compact`：仅 `submit_feedback` |
| 教学知识库 | 不挂载 | 挂载 `knowledge/teaching_basis/`（9 份教学草稿） |
| `allow_chat_metadata` | `true` | `true` |
| 模型 | 目标实例实际可用并授权的病人模型；记录实际 ID | 目标实例实际可用并授权的反馈模型；记录实际 ID |
| 后端协议/环境 | `NEXENT_MODE=nexent`、`NEXENT_PATIENT_AGENT`、`NEXENT_BASE_URL`、`NEXENT_API_KEY` | `NEXENT_FEEDBACK_AGENT`；`NEXENT_FEEDBACK_PROTOCOL=review_tool` 或 `compact`，不得混用 |
| 发布产物 | 平台导出的公开副本 `agent.json` | 平台导出的公开副本 `feedback/agent.json`；另记录工具/知识库/元数据绑定 |

## 4. 原件到位后的执行顺序

1. **保全原件**：把两份平台导出放入受保护目录，记录来源实例、导出时间、授权人、原始字节 SHA-256；不复制到仓库或临时目录。
2. **脱敏与映射**：运行 `scripts/prepare_delivery_exports.py --patient <病人原件> --feedback <反馈原件> --review-out <审查工件>`；实例专属的 tenant、内部 URL、知识库 ID 等逐项用 `--map` 人工映射，凭据残留在包验证阶段拒绝写出。
3. **包验证**：运行 `scripts/verify_delivery_package.py`，要求 `offline_verified=true`；核对两份导出结构和 MCP 示例，只把公开副本放入交付目录。
4. **独立实例导入**：按 `deliverables/.../IMPORT.md` 注册 MCP、导入两个角色、重新扫描工具、绑定模型/知识库、开启 `allow_chat_metadata` 并发布；逐项填写 `CHECKLIST.md` 第 4 节。
5. **闭环复验**：在目标实例按 `CASE-001` 至 `CASE-005` 跑五个完整闭环；记录训练号、病例版本、封存点、五环节评分与反馈来源。另按 `demo-20261209.md` 保留 12 月 9 日现场通用随机 ≥3 条和专项随机 1 例。
6. **性能与指标**：仅在获得新增额度后重测首字 ≤5 秒与完整回答 ≤60 秒；保留失败与超时，不得用模拟器成绩替代真实平台。20 轮问答、≥3 名学生评分和错误决策分母按 `review-forms-20261127/README.md` 与 `clinical-review-and-evaluation.md` 执行。
7. **发布边界**：主办方联系、上游 PR 合并、正式验收申请分别按实际授权处理；在获得明确授权前不代发消息、不申请验收、不合并上游。

## 5. 本轮结论

正式平台包仍不可发布：两份授权导出、独立实例与新增额度均缺。前三项离线工作可继续完成；平台导入、真实模型复测、五病例真实闭环和官方验收不得以本页或工程 CI 替代。