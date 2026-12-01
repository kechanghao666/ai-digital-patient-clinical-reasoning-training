# O14 交付物索引与差距（2026-12-02）

此表追踪公告/需求包所列交付内容与最终状态。工程 GitHub PR、AtomGit 过程分支、AgentsHub 上游 PR 和正式验收是不同环节，不相互替代。

| 交付项 | 可复核位置 | 当前状态 |
| --- | --- | --- |
| 源码及依赖锁 | 仓库源码、`requirements.lock`、`web/package-lock.json` | 已存在；提交 SHA 与 PR/CI 状态须在最终发布时刷新 |
| CI / 测试 | GitHub PR #1；[历史验证摘要](../2026-12-02-continuation-validation/README.md)；[当前工作树验证](current-worktree-validation.md) | 历史 1005 passed 属于旧源树；本轮 Python 3.11.18 全量 1004 passed、1 个本地 socket-loop 超时（同测隔离 1/1 通过），前端 typecheck/build、M2 22 项、教师浏览器 49 项、M9 两视口各 34 项及当前 12 组模拟器样本 12/12 通过。完整 suite 不能记为全绿；均不等于临床/官方验收，GitHub 新 SHA CI 待复核 |
| Nexent 患者与反馈导出 | `deliverables/AgentsHub/行业智能体/医疗/AI数字病人临床思维训练/agent.json`、`feedback/agent.json` | **当前正式包仍缺失有来源证明的导出副本**。授权项目 `local-only/20261201-nexent-zero/delivery` 下的两个 candidate JSON 通过结构/凭据模式检查，但角色名仍为候选、model ID 未绑定、来源未证明；随附记录为 0 次新外部调用且未导入目标实例。审查记录每个角色各有一个 tenant 映射路径待解决。未复制到正式包。 |
| MCP 配置/导入说明 | 包目录 `mcps/mcp-config.example.json`、`IMPORT.md` | 示例与说明在位；不包含实际授权/资源 ID，目标实例导入未完成 |
| 部署手册 | [部署指南](../../deployment.md)、[O11 runbook](o11-live-runbook-and-forms.md) | 文档在位；历史同机合成部署已通过；独立机器、正式 Nexent 与现场抽样未执行 |
| 使用手册/页面截图 | [使用手册](../../user-guide.md)、[UI 工作区索引](../../ui-workspace.md) | 在位；以合成数据为主，真实用户及完整无障碍复核未完成 |
| 评测集、结果与限制 | `evaluation/`、[O3报告](../2026-12-02-o3-question-coverage/README.md)、[五例/样本报告](../2026-12-02-engineering-samples-12-final/summary.json) | 工程样本和历史评测在位；独立 O3 盲测、临床判定、真人学生评价未完成 |
| 测试/设计说明 | [测试报告](../../test-report.md)、[技术方案](../../technical-plan.md)、[Nexent 集成说明](../../nexent-integration.md) | 在位；文档报告中不同日期与基线需按原证据解读，不可合并成单次验收 |
| 许可证/第三方与 AI 披露 | `LICENSE`、[披露清单](../../third-party-and-ai-disclosure.md)、`web/dist/assets/third-party-licenses.txt` | 基础文件在位；传递依赖、NOTICE、早期 AI 工具标识和知识条款仍待核实，见[O13审计](o13-public-content-audit.md) |
| 3–8 分钟演示视频 | [本地 3:39.88 模拟器视频及脚本](../../demo-video-script.md) | 文件长度/哈希已核；不是 Nexent 真实模型演示。11/27 文档记载尚未提交，12/1 官方楼台账记录本人已提交中期视频链接；当前访问状态因官方页面 HTTP 418 未能复核。 |
| GitHub 工程 PR / CI | 当前仓库 PR #1 与 `codex/feedback-protocol-fix` | 本轮开始前 PR #1 head 为 `25877309b977de553d9ff9c97bcf4b0869ab50d2`；PR #1 不是 AgentsHub 上游 PR。新提交后的 head 与 CI 待推送复核，任何 CI 绿灯均不等于正式验收 |
| AtomGit 过程分支 | Fork `kechanghao/AgentsHub:topic1/development` | 本轮只读 `ls-remote` 确认为 `7070a2a52bdbc003280fd644f4b1d4423b6a5058`；比 GitHub 旧工程分支落后。待本轮提交后安全认证推送并核对 SHA |
| AgentsHub 上游 PR 合入 | 官方 AgentsHub `main` | **未提交/未合入**。须先取得真实导出并构造仅含目标智能体目录的上游 PR，维护者合入后再申请验收 |
| 正式验收与临床/学生评审 | [官方要求台账](../../官方要求核对.md)、[专业审核表](../../clinical-review-and-evaluation.md) | 尚未申请；医学审核、≥3 名学生与专家一致率评估及现场抽样均待真人执行 |

## 包验证器本轮摘要

`scripts/verify_delivery_package.py`：`problems=[]`，当前公开包中的两份经审查导出均 `missing`，`offline_verified=false`，退出码 `2`。脚本的文件结构/模式检查通过部分不能覆盖导出来源、角色重绑、目标实例导入、资源披露、临床审核或主办方验收。

## Nexent 登录与 candidate 状态（2026-12-02）

当前授权目标 `http://127.0.0.1:3000/zh/workbench` 显示 Nexent 的欢迎登录/注册入口；本轮没有提交登录凭据或改变平台状态。授权项目中的 candidate JSON 不视作平台最终导出，不进入公开包。只有在授权操作者登录、从真实来源实例导出、确认患者 `$.agent_info.3.tenant_id` 与反馈 `$.agent_info.2.tenant_id` 的目标值，并核对角色/模型/工具/知识绑定后，才可进入脱敏、独立导入与发布步骤。

## 结论

交付骨架和大部分工程文档已准备，但当前包**不可离线验证，也不是正式候选交付包**。解除此项需 Nexent 操作者提供两份实际导出、目标实例导入/重绑/发布回执；随后由负责人推送 AtomGit 过程分支、提交 AgentsHub 上游 PR，并按官方流程申请验收。当前不满足“第一阶段已全部完成”的结论。
