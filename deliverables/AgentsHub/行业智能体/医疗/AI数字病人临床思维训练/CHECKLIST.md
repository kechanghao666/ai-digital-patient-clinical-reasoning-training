# 独立实例复验清单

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
| `agent.json`、`feedback/agent.json` | ❌ | **须从 Nexent 平台实际导出；当前缺失** |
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
| 平台连通性 | ⚠️ | 需在目标实例注册并测试 |

## 4. 智能体配置（待平台导出后逐项核对）

| 项 | 状态 | 要求 |
|---|---|---|
| 病人智能体名称/版本 | ❌ | 由 两份平台导出分别提供；仅启用 `get_turn_context`、`submit_fact_selection` |
| 反馈智能体名称/版本 | ❌ | 由 两份平台导出分别提供；按协议启用反馈工具 |
| 模型 | ⚠️ | 目标实例须实际可用并授权 |
| 知识库挂载 | ⚠️ | 仅反馈智能体挂载教学依据库 |
| `allow_chat_metadata` | ⚠️ | 两智能体均须为 `true` |
| 导出脱敏 | ❌ | 平台导出后运行 `scripts/prepare_delivery_exports.py` 生成公开副本并产出脱敏审查工件；工具本身已就绪并用合成导出测试覆盖 |

## 5. 五病例完整闭环

| 病例 | 模拟器轨迹 | 真实平台验证 | 现场抽取 |
|---|---|---|---|
| CASE-001 STEMI-001 v3 | ✅ | ⚠️ | 🎲 |
| CASE-002 APPY-001 v2 | ✅ | ⚠️ | 🎲 |
| CASE-003 STROKE-001 v2 | ✅ | ⚠️ | 🎲 |
| CASE-004 CAP-001 v2 | ✅ | ⚠️ | 🎲 |
| CASE-005 DKA-001 v2 | ✅ | ⚠️ | 🎲 |

模拟器轨迹见 [`docs/demo-20261209.md`](https://github.com/kechanghao666/ai-digital-patient-clinical-reasoning-training/blob/c7460cd83ce2c09d627a35ee7d324bf8ef0ad32e/docs/demo-20261209.md)。

## 6. 现场随机抽取记录（12 月 9 日）

| 类型 | 数量 | 抽取内容 | 结果 | 备注 |
|---|---|---|---|---|
| 通用现场随机 | ≥3 | 待评审抽取后填写 | — | 每次抽取须从同一病例版本定位问诊、开单、回报、病历、封存、评分与反馈 |
| 课题专项随机 | 1 | 待评审抽取后填写 | — | 从五科病例中抽取 |

## 7. 性能与验收指标

| 指标 | 当前状态 | 说明 |
|---|---|---|
| 首字 ≤5 秒 | ❌ | 真实候选三问 0/3；需新预算复测 |
| 完整回答 ≤60 秒 | ⚠️ | 候选三问 3/3，稳定性待更大样本验证 |
| 20 轮问答一致率 ≥95% | ❌ | 未开展独立盲测/专家评审 |
| ≥3 名学生与专家分项一致率 ≥85% | ❌ | 未开展 |
| 明显错误决策触发率 100% | ❌ | 临床分支未最终审核 |

## 8. 已知缺失与开放项

- `agent.json`（病人）和 `feedback/agent.json`（反馈） 尚未从 Nexent 平台最终导出。
- 真实模型授权、额度与实例导入未执行。
- 医学审核、临床分支、教学歧义（CAP 4 评分差异 + 10 待审场景）待裁决。
- 学生/专家真实评测、演示视频官方发布、上游 PR 合入与验收申请由负责人处理。
