# 历史三问逐段归因与本地假平台采集验证（2026-11-29）

本页只读取历史记录并用本地假 Nexent 验证采集命令；本轮真实模型调用 **0 次**，首字 ≤5 秒仍为 **0/3**。

## 历史记录选择

- 问题：有高血压吗？；`request_id`：`9e080615-96ce-4fc5-8009-58f1a53d0f0b`；来源：`docs/evidence/comprehensive-review-20261127/candidate-timings.json（原始浏览器记录 local-only/o10a-candidate/run.json）`。
- 同一记录可对上：请求 ID、回答正文、持久事件 ID、浏览器点击/响应/可见/绘制时点、服务端 `answer_validated_ms`/`api_ready_ms`。

## 能在同一时钟内计算的区间

| 时钟 | 区间 | 毫秒 |
| --- | --- | ---: |
| 浏览器 `performance.now()` | click_to_response | 9917.7 |
| 浏览器 `performance.now()` | response_to_visible | 1.8 |
| 浏览器 `performance.now()` | response_to_paint | 6.6 |
| 浏览器 `performance.now()` | click_to_visible | 9919.5 |
| 浏览器 `performance.now()` | click_to_paint | 9924.3 |
| API 进程 monotonic（以 request_entry 为 0） | api_request_entry_to_answer_validated | 9905 |
| API 进程 monotonic（以 request_entry 为 0） | api_request_entry_to_ready | 9905 |
| API 进程 monotonic（以 request_entry 为 0） | validated_to_ready | 0 |

浏览器响应头→正文插入仅 **1.8 ms**，正文渲染不是 9.9 秒的主段；服务端从请求进入到 `answer_validated` 为 **9905 ms**，但历史记录没有分阶段字段。

## 历史记录缺少的字段

- `server_stage_ms（request_entry/classified/adapter_returned/validated/saved）`
- `adapter trace 的 trusted_completion_ms（首次观察到提交）`
- `adapter trace 的 finalize_ms`
- `MCP turn_boundaries 的 submit_fact_selection_committed/rejected/not_open/failed`
- `first_event_ms 与平台事件/流关闭时点`

因此不能把 9.9 秒拆成模型、平台等待、适配器 finalize、校验和保存；平台步骤 1+2 合计约 **7.3 秒**是 runtime 汇总，与 API 时钟不同源，不能直接相减。跨来源剩余量级约 **2.6 秒**只能作为提示，不是精确归因。

## 本地假平台采集验证

- 命令：`NEXENT_MODE=fake OUT=<new-dir> node web/e2e/o10a-latency.mjs --three-turns`。
- 提交 `c6121620de8a66041ee0295a8ed8e118f4bae9b0`；检查 **10 项通过**，模型策略 `local fake Nexent; zero real model calls`。
- 第一轮 `request_id` `20e3a5e6-9cf3-4df6-ad4f-ec91e8898b60` 的 `server_timing.stages`：`{"request_entry": 0, "classified": 16, "adapter_returned": 485, "validated": 485, "saved": 500}`；`answer_validated_ms=485`，`api_ready_ms=500`。
- 该运行证明下次命令能输出同一请求 ID 下的 API 进程阶段；它是本地假 Nexent，不是供应商调用。

## 获批一次真实调用后能回答什么

- 能回答：API 进程内 classified→adapter_returned→validated→saved 哪一段占主要时延；是否只是模型适配器返回前的等待，还是校验/保存也有显著耗时。
- 仍不能回答：模型内部推理、平台事件唤醒、MCP 提交落库到 API 可见的单向网络，以及绘制物理时点；这些仍需 adapter trace、MCP turn_boundaries 或平台账单/日志。

真实采集命令（获批后、使用受保护环境变量）：

```powershell
NEXENT_MODE=nexent OUT=<new-dir> node web/e2e/o10a-latency.mjs --three-turns
```
## 单问入口与假平台样例

- 默认 `node web/e2e/o10a-latency.mjs` 的模拟器回放包含 5 次浏览器发送（首次 1、同会话后续 2、失败后重试 2），不是单问；`--three-turns` 为 3 次发送、2 个会话，失败只记录不自动重试。两者都不调用反馈接口。
- 本轮新增 `--single`：单会话、单次发送、无自动重试。可直接复制的本地假平台命令：

```powershell
$env:NEXENT_MODE='fake'; $env:OUT='local-only/new-single-fake'; node web/e2e/o10a-latency.mjs --single
```

获批真实调用后使用：

```powershell
$env:NEXENT_MODE='nexent'; $env:OUT='local-only/new-single-real'; node web/e2e/o10a-latency.mjs --single
```

（真实命令必须在已注入 `NEXENT_BASE_URL`、`NEXENT_API_KEY`、`NEXENT_PATIENT_AGENT`、`MCP_SERVICE_TOKEN` 的受保护终端执行。）

本次假平台样例：[`single-question-fake-run.json`](single-question-fake-run.json)，`request_id=0a87d786-9db9-480d-8f56-b3be8e2b49f3`。假平台计数 `patient=1`、`feedback=0`，反馈 HTTP 请求 0；浏览器时点、API `timing.stages`、适配器 trace（含 `trusted_completion_ms=436`、`finalize_ms=485`）和 MCP `submit_fact_selection` 边界均在同一请求下取得。样例未包含平台 runtime 步骤汇总、供应商用量/账单、物理显示测量，这些字段在真实平台采集时另行取得。
