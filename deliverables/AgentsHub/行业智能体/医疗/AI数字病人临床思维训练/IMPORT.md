# AI 数字病人临床思维训练 — Nexent 导入说明

**当前交付** · [固定源码 3d0343a](https://gitcode.com/kechanghao/AgentsHub/tree/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8) · [演示与分批记录](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-16-delivery/README.md) · [师生演示 5 分 17 秒](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/evidence/2026-12-16-delivery/student-teacher.mp4)。模拟器录制 19/19 项通过。正式抽检、人工评分对照及现场验收仍待确认。下文旧批次版本仅用于追溯。

[工程复查](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/test-report.md)：该安装版与功能版 `6fad331` 仅相差文档。全量 1450 项、工程样本 12/12、浏览器师生流程 30/30、配对再练及异议流程 11/11 通过。浏览器使用隔离模拟器。交付配置按两份导出文件重新绑定；独立环境的三档推理实验不属于默认导入配置。

本包已包含从来源平台导出的两个角色。部署者完成步骤 1–3 后，直接按步骤 5 导入本包内的工作副本。步骤 4 供发布者在角色配置变更后重新制作公开包时使用。

安装代码固定为 [3d0343a](https://gitcode.com/kechanghao/AgentsHub/tree/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8)。演示随包的五份合成草稿时，在隔离数据目录使用 `APP_ENV=development`，按部署手册配置账号认证。生产教学需使用已审核发布的版本。

## 核对工具参数

在目标平台将服务注册为 `digital_patient_trusted`，按服务地址发现工具。对照 [注册示例](mcps/mcp-config.example.json) 的 `tools[].inputs` 检查五份 JSON Schema。示例用于核对服务发现结果。导入角色后核对来源名和实际启用工具，single 病人仅启用 submit_fact_selection。反馈检索的 stage 可以省略或为 null，提交反馈的 use_stage_basis 缺省为 false。若工具未绑定，先修正注册名并重新扫描，再重新绑定和发布角色。

## 前置条件

1. 可访问的目标 Nexent 实例及版本号（记录于 `CHECKLIST.md`）。
2. 在目标实例验证获授权的模型并记录实际映射。本包使用 `spark-x2.5-1.7b`（病人）、`spark-x2.6-4b`（反馈）、`qwen3.7-text-embedding`（知识库，如使用）。
3. 实例网络可访问本项目自定义 MCP 服务。
4. 已准备环境变量（仅保存在受保护的服务配置，不进入源码）：
   - `NEXENT_MODE=nexent`（运行真实实例时）
   - `APP_DATA_DIR`、`INTEGRATION_DB_PATH`（API、MCP 共用的演练数据绝对路径）
   - `NEXENT_BASE_URL`
   - `NEXENT_API_KEY`
   - `NEXENT_PATIENT_PROTOCOL=single`、`NEXENT_PATIENT_AGENT`（已发布的内部名；若环境设置了 `NEXENT_PATIENT_AGENT_SINGLE`，同步指向该角色）
   - `NEXENT_FEEDBACK_AGENT`、`NEXENT_FEEDBACK_PROTOCOL=compact`
   - `MCP_SERVICE_TOKEN`

## 步骤 1：部署并注册自定义 MCP

1. 按本目录 README 取得固定版本产品源码，在产品仓库根目录安装锁定依赖：
   ```bash
   python3.11 -m venv .venv
   .venv/bin/python -m pip install --require-hashes -r requirements.lock
   ```
2. 使用 Node.js 24 在 `web` 中运行 `npm ci`、`npm run build`，返回项目根目录。设置 `MCP_SERVICE_TOKEN`（≥16 字符）。
3. 启动 MCP 服务：
   ```bash
   .venv/bin/python -m backend.app.mcp_server
   ```
   默认绑定回环地址；跨容器时按受控网络设置 `MCP_HOST`。默认端口 `8765`，streamable-http 路径 `/mcp`。
4. 在 Nexent 平台“MCP 仓库 → 我的 MCP → 远程 URL”添加 MCP：
   - 注册名：`digital_patient_trusted`，与两个导出的 `mcp_info[].mcp_server_name` 和 MCP 工具的 `usage` 保持一致。
   - 跨主机 URL：`https://<mcp-host>/mcp`。在反向代理终止 TLS，再转发到 MCP 服务。本机调试可使用回环地址 `http://127.0.0.1:8765/mcp`。
   - 传输：`streamable-http`
   - 自定义请求头：`Authorization: Bearer <MCP_SERVICE_TOKEN>`
5. 在平台启用此 MCP 服务，然后在工具目录执行扫描。2.8.4 的配置 API 可用 `POST /mcp/enable` 启用、`GET /tool/scan_tool` 同步目录，随后核对 `tools/list` 返回的五个工具及其 `inputSchema`。病人角色只绑定 `submit_fact_selection`，反馈角色绑定步骤 2 列出的三个 MCP 工具。注册示例中的工具列表供核对，参数以服务实际扫描结果为准。

## 步骤 2：核对待导入角色配置

### 病人智能体

- 内部名称示例：`clinical_patient_17b_lowlatency`（按目标实例命名）。
- 启用工具：仅 `submit_fact_selection`。后端随本轮问题传入已授权候选。
- 模型选 `spark-x2.5-1.7b`，病人角色输出预算 256 token。模型自定义请求参数为 `{"thinking":{"type":"disabled"}}`，迁移到不同编号的模型时应重绑该模型对应的覆盖项。
- 不挂载教学知识库。
- 必须设置 `allow_chat_metadata=true`。
- 提示词要点：见 [`docs/nexent-integration.md`](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/nexent-integration.md)。

### 反馈智能体

导入 `feedback/agent.json`，内部名称为 `clinical_reasoning_release_feedback`。启用元数据传递，核对三个 MCP 工具 `get_sealed_review`、`search_teaching_basis`、`submit_feedback` 及内置知识库检索，确认能访问步骤 3 的教学依据库。配套后端设置 `NEXENT_FEEDBACK_PROTOCOL=compact`。系统从封存快照构造本轮输入；智能体通过 `submit_feedback` 提交五项草稿，服务端绑定本案依据和事件。学生待复核页面与教师草稿的可见范围不同。

## 步骤 3：上传知识库

1. 创建目标索引并绑定嵌入模型，将 `knowledge/teaching_basis/` 下的 9 份 Markdown 教学草稿上传并提交处理。核对 9 个文件处理完成，查回索引分块与各文件名。
2. 关闭跨学生共享记忆。只向反馈智能体挂载该库；病人智能体不得挂载。
3. 记录实际知识库名称/ID，填入 `CHECKLIST.md`。

## 步骤 4（仅发布者）：导出并脱敏

1. 在平台导出病人与反馈智能体，将两个平台原件保存在受保护目录，再分别准备病人与反馈的公开副本。
2. 检查导出内容，移除或替换以下敏感字段后再用于公开导入：
   - API Key、MCP 令牌、模型密钥
   - 带访问凭证的 URL
   - 学生记录、个人字段
   - 对内部地址与实例专属资源逐项映射；保留导出内用于关联根智能体、工具与子项的结构。
3. 将检查过的两个文件分别放入本目录的 `agent.json` 和 `feedback/agent.json`，保留各自导出结构。只有实际完成目标实例导入，才更新导入状态。

## 步骤 5：在干净实例导入并验证

1. 在新实例注册同一 MCP（步骤 1）。在两个公开文件的工作副本中，将 `target-tenant` 和 `https://nexent.test/mcp` 分别改为目标租户与已注册的 MCP 地址。反馈角色另需把 `target-teaching-basis-index` 换成步骤 3 建成的教学依据库索引。核对根 `agent_id` 与 `agent_info` 的对应关系，保持工作副本内部引用一致。导入后记录平台分配的两个角色 ID，按目标模型重选 `model_ids`，同时核对 `model_params_override` 的键指向目标模型 ID。
2. 导入脱敏后的 `agent.json`（病人）和 `feedback/agent.json`（反馈）。
3. 逐项核对模型 ID、工具归属、知识库挂载和 `allow_chat_metadata`。对照扫描到的 `search_teaching_basis` 签名验证 `stage`：该参数可选，按环节检索时传字符串，没有环节时省略。整理平台导出副本时，若参数摘要同时含 `anyOf` 字符串/空值和顶层 `type: string`，删除冲突的顶层 `type` 并保留 `anyOf` 与空值默认值；不要显式传 `null`。
4. 确认两个角色均已发布且可用。2.8.4 导入时如已自动发布 V1，先核对发布版；如另改绑定，重新发布。若模型状态为未检测，先在模型管理中执行健康检查，重新查看角色可用状态，再跑五例。
5. 后端环境变量指向新实例智能体。生产配置使用 `APP_ENV=production` 和 `APP_AUTH_MODE=local`，在相同进程环境运行 `python scripts/deployment_preflight.py`，确认必填项通过后启动 API。可加 `--health-url http://127.0.0.1:8000/health` 核对运行服务。预检不调用模型，五例实测另行记录。
6. 运行五病例完整闭环（见 `CHECKLIST.md`）。

## 参考文档

- [`docs/nexent-integration.md`](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/nexent-integration.md)
- [`docs/agent-config-draft.md`](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/agent-config-draft.md)
- [`docs/deployment.md`](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/deployment.md)

可选语音由产品后端本地推理。按[安装说明](https://gitcode.com/kechanghao/AgentsHub/blob/3d0343adb1fa2d3decfaf2136888c6f57d3c87a8/docs/voice.md)另装依赖和授权模型，未启用时仍支持文字。
