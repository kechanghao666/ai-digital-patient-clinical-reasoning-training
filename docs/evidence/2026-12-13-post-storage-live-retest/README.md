# 2026-12-13 晚间 Nexent 真实复测

本批为 12 月 13 日晚间独立于当日下午失败批次的新运行。使用合成病例、合成学生和隔离业务库；结果仅证明本批运行，不代表临床审核、真实课堂、异机部署或官方验收。

## O9：五例三次独立训练

冻结计划要求 STEMI、APPY、STROKE、CAP、DKA 五例各运行三次，保持病例版本并逐项比较评分结论方向。使用 Nexent 模式、病人协议 `single`、反馈协议 `compact`；运行角色名为 `clinical_patient_17b_lowlatency` 与 `clinical_reasoning_release_feedback`。平台回执不含模型 ID 或推理档，均记为未记录。

- 五例均为 3/3 完成，共 15/15；教师端五环节反馈原稿均通过验证。
- 失败 0、重试 0；五例的评分项方向均一致。
- 复核脚本 `scripts/o9_three_runs.py --summarize` 从原始 Nexent 报告重算，`formal_o9_pass=true`、`formal_errors=[]`。

## O10：release-24 首答、正确性与保存

- 首次尝试 24/24 正确且有效正文在 5 秒内可见。
- 完整答案及其保存事件均在 60 秒内核对成功，24/24。
- 失败 0、重试 0、同会话重放 0；首正文 P50/P95 为 1950.9/2686.5 ms。
- 型号 ID 与推理档未出现在回执，均记为未记录。

## 证据与复算

- [O9 聚合明细](o9-summary.json)及[可读报告](o9-report.md)保留每个病例、评分项、运行号和证据事件引用。
- [O10 逐问摘要](o10-summary.json)及[可读报告](o10-report.md)保留冻结分母、回答、保存事件、计时及平台提交边界。
- 原始运行保存在操作者本机的 `local-only/o9-real-1797158221863730100/o9-report.json` 与 `local-only/o10-formal-followup-1797158769537448700/o10-rows.json`。SHA-256 分别为 `011b2a427353806a18180ea5ac6dd6a1ffb4502669b0f910a74abc353f90f373` 与 `93f27ba2fb19c74d99f26073d5ab3e3d23d5ecc15e9e05e8c371ec47824146f0`；原件不在公开包内。
- O9 汇总源文件 SHA-256：`9895d040656f0df93cff7be576fef7563ffb21c495f58a825b13ee76876068d0`。O10 汇总源文件 SHA-256：`d239b810bef009d5cf9003274b8cc5bafafa290d1b6e6030a9998dcabc080080`。（复制进本目录后内容未改。）
- 复核命令：`python scripts/o9_three_runs.py --summarize <原始 O9 报告> --out <新目录>`；`python scripts/summarize_o10_latency.py <原始 O10 rows.json> --out <新目录>`。本次两条汇总命令均退出码 0，结果分别为 O9 正式汇总通过、O10 release-24 通过且无批次错误。

## 环境状态与边界

批次运行时磁盘空间充足、Elasticsearch healthy。运维记录显示 O9 和 O10 分别临时提高 Northbound 会话上限用于复测，结束后恢复默认 1000；原始 O9/O10 JSON 未序列化该环境变量，因此此值来自运维记录，不是批次 JSON 字段。19:23 后已在生产 `docker-compose.prod.yml` 为 Northbound 固定 `MAX_CONVERSATIONS_PER_USER=2000`，仅重建 Northbound；Compose 校验通过、容器环境值为 2000、`/nb/v1/health` 返回 healthy。变更前文件 SHA-256 `5656e2dc0777acf312e91af9744333b852bd408b18931b182f22e27717124978`，变更后 `87c6cfa2a5695b6b4f21f6ec738e5992a4f773dd75256bc05f2d22fcd91cd2c8`。这项持久配置发生在本批 O9/O10 后，需由下一批模型复测确认；没有删除任何会话、索引或失败证据。

O9/O10 通过只关闭了模型响应一致性和短时性能这两项工程指标。临床签审、独立问答评审、学生/专家对照、错误决策评审、目标医院科室确认、正式课堂试点、异机恢复、官方 MR 合入及验收仍未关闭。
