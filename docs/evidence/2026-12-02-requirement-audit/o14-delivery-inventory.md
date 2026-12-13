# O14 交付物索引与差距（2026-12-02）

## 2026-12-13 当前状态增补

本轮在当前提交 `af3f550` 运行 `python scripts/verify_delivery_package.py`，得到 `problems=[]`、患者与反馈角色 JSON 均为 `structure_checked`、`offline_verified=true`、退出码 0；机器可读结果、源提交及文件指纹见[审计记录](../2026-12-13-delivery-package-check/package-audit.json)。这更新下文 12 月 2 日所记“缺失/退出码 2”的历史状态。检查器自身明确排除导出来源、线上绑定、知识范围和目标实例发布，因此仍需从 Nexent 实例取得可核查导出回执并完成目标环境回导、发布与真实调用。

O8 工程样本也在本提交重新执行 12 组，报告见[本次复跑](../2026-12-13-engineering-samples-recheck-2/README.md)；它是确定性模拟器证据，不计作正式临床或学生评测。

本轮依赖许可增补与边界见[第三方与 AI 披露](../../third-party-and-ai-disclosure.md)。官方 MR 的评论/合入状态以官方接口可读取的最新回执为准；本地离线通过不代表官方已经合入或验收。

同日后续复核见[接续记录](../../第一阶段接续-20261202.md)。AtomGit 快进同步成功，第 71 楼可读取，全量复跑 1005 项通过。以下保留此前批次及其访问条件。

此表追踪公告/需求包所列交付内容与最终状态。工程 GitHub PR、AtomGit 过程分支、AgentsHub 上游 PR 和正式验收是不同环节，不相互替代。

| 交付项 | 可复核位置 | 当前状态 |
| --- | --- | --- |
| 源码及依赖锁 | 仓库源码、`requirements.lock`、`web/package-lock.json` | 已存在；源码提交 `2a0c87838a927a23dca2f0052240db79af6835bc` 已推送至 GitHub PR #1 |
| CI / 测试 | GitHub PR #1；[历史验证摘要](../2026-12-02-continuation-validation/README.md)；[当前工作树验证](current-worktree-validation.md) | GitHub 对 `2a0c87838a927a23dca2f0052240db79af6835bc` 的 verification、Python tests/sample runner/compileall、frontend typecheck/build/demo、dependency audit 与 web 检查均通过。单独本地 Python 3.11.18 全量套件为 1004 passed、1 个 socket-loop 超时（同测隔离 1/1 通过）；M2 22 项、教师浏览器 49 项、M9 两视口各 34 项及 12 组模拟器样本 12/12 通过。完整本地 suite 不记为全绿；工程 CI 不等于临床/官方验收 |
| Nexent 患者与反馈导出 | `deliverables/AgentsHub/行业智能体/医疗/AI数字病人临床思维训练/agent.json`、`feedback/agent.json` | 两份角色 JSON 在位，2026-12-13 离线检查为 `structure_checked`；导出来源、模型/知识绑定、目标实例导入和发布尚未由独立回执确认，文件指纹见[O13 增补](o13-public-content-audit.md) |
| MCP 配置/导入说明 | 包目录 `mcps/mcp-config.example.json`、`IMPORT.md` | 示例与说明在位；不包含实际授权/资源 ID，目标实例导入未完成 |
| 部署手册 | [部署指南](../../deployment.md)、[O11 runbook](o11-live-runbook-and-forms.md) | 文档在位；历史同机合成部署已通过；独立机器、正式 Nexent 与现场抽样未执行 |
| 使用手册/页面截图 | [使用手册](../../user-guide.md)、[UI 工作区索引](../../ui-workspace.md) | 在位；以合成数据为主，真实用户及完整无障碍复核未完成 |
| 评测集、结果与限制 | `evaluation/`、[O3报告](../2026-12-02-o3-question-coverage/README.md)、[五例/样本报告](../2026-12-02-engineering-samples-12-final/summary.json) | 工程样本和历史评测在位；独立 O3 盲测、临床判定、真人学生评价未完成 |
| 测试/设计说明 | [测试报告](../../test-report.md)、[技术方案](../../technical-plan.md)、[Nexent 集成说明](../../nexent-integration.md) | 在位；文档报告中不同日期与基线需按原证据解读，不可合并成单次验收 |
| 许可证/第三方与 AI 披露 | `LICENSE`、[披露清单](../../third-party-and-ai-disclosure.md)、`web/dist/assets/third-party-licenses.txt` | 基础文件在位；传递依赖、NOTICE、早期 AI 工具标识和知识条款仍待核实，见[O13审计](o13-public-content-audit.md) |
| 3–8 分钟演示视频 | [本地 3:39.88 模拟器视频及脚本](../../demo-video-script.md) | 文件长度/哈希已核；不是 Nexent 真实模型演示。11/27 文档记载尚未提交，12/1 官方楼台账记录本人已提交中期视频链接；当前访问状态因官方页面 HTTP 418 未能复核。 |
| GitHub 工程 PR / CI | [当前仓库 PR #1](https://github.com/kechanghao666/ai-digital-patient-clinical-reasoning-training/pull/1) 与 `codex/feedback-protocol-fix` | PR #1 仍开放；应用源码 commit `2a0c87838a927a23dca2f0052240db79af6835bc` 截至 2026-12-02 的相关 CI 全部通过。本次后续提交仅刷新审计文档，其最新 head/CI 以 GitHub 实时状态为准。PR #1 不是 AgentsHub 上游 PR；CI 绿灯不等于正式验收 |
| AtomGit 过程分支 | Fork `kechanghao/AgentsHub:topic1/development` | 目标 `7070a2a52bdbc003280fd644f4b1d4423b6a5058` 是当前源分支祖先。已尝试非交互快进推送，但 GCM 无法取得密码（`fatal: unable to get password from user`）；复核后远端仍为原 SHA。需项目所有者在本机完成 AtomGit/GCM 登录，再按覆盖表所列命令重试 |
| AgentsHub 上游 PR 合入 | 官方 AgentsHub `main` | **未提交/未合入**。须先取得真实导出并构造仅含目标智能体目录的上游 PR，维护者合入后再申请验收 |
| 正式验收与临床/学生评审 | [官方要求台账](../../官方要求核对.md)、[专业审核表](../../clinical-review-and-evaluation.md) | 尚未申请；医学审核、≥3 名学生与专家一致率评估及现场抽样均待真人执行 |

## 2026-12-02 历史包验证器摘要（已由 12 月 13 日增补更新）

`scripts/verify_delivery_package.py`：`problems=[]`，当前公开包中的两份经审查导出均 `missing`，`offline_verified=false`，退出码 `2`。脚本的文件结构/模式检查通过部分不能覆盖导出来源、角色重绑、目标实例导入、资源披露、临床审核或主办方验收。

## Nexent 登录与 candidate 状态（2026-12-02）

用户已授权目标 `http://127.0.0.1:3000/zh/workbench` 的导入/发布及使用已配置模型，且无需另设数值额度上限；本轮没有提交登录凭据或改变平台状态。UI 显示 Nexent 欢迎登录/注册入口。授权项目中的 candidate JSON 不视作平台最终导出，不进入公开包。仍需授权操作者安全登录、从真实来源实例导出两角色文件、确认患者 `$.agent_info.3.tenant_id` 与反馈 `$.agent_info.2.tenant_id` 的目标值，并核对角色/模型/工具/知识绑定，之后才可进行脱敏、导入、发布及 O10 实测。

## 2026-12-02 历史结论（当前状态见文首增补）

交付骨架和大部分工程文档已准备，但当前包**不可离线验证，也不是正式候选交付包**。解除此项需 Nexent 操作者提供两份实际导出、目标实例导入/重绑/发布回执；随后由负责人推送 AtomGit 过程分支、提交 AgentsHub 上游 PR，并按官方流程申请验收。当前不满足“第一阶段已全部完成”的结论。
