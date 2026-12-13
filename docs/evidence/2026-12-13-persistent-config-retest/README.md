# 2026-12-13 持久 Northbound 配置复测

本批在生产 Compose 持久设置 `MAX_CONVERSATIONS_PER_USER=2000` 后运行。O9 与 O10 使用新建隔离业务数据目录、合成学生/教师账号和真实 Nexent 平台角色；O9 与 O10 分别留存，O9 失败不影响 O10 的独立分母。

## O9：五例各三轮

- 冻结分母 15 次；完整训练 13/15，失败 2 次，未重试。
- CASE-003 第三轮问诊返回 HTTP 502；CASE-005 首轮反馈返回 HTTP 504。
- CASE-001、CASE-002、CASE-004 三例完成 3/3 且评分方向一致；CASE-003、CASE-005 未完成三轮。整批判定未通过。
- 两条失败行另被汇总器列出 `rubric_mismatch` / `teacher_original_unconfirmed` 校验错误，详见 [O9 汇总 JSON](o9-summary.json) 的 `formal_errors`；不能把本批描述成完全通过。
- Nexent runtime 在相邻时间窗记录到两条 `model_output_protocol_error` 标记（11:58:01Z、11:59:58Z），但没有可与这两次 O9 请求对应的 request ID；只能作为待查线索，不能据此认定 502/504 根因。
- 总结器结果：`formal_o9_pass=false`，`runs_completed=13`、`runs_failed=2`、`cases_consistent=3/5`。

## O10：release-24

- 首次回答正确且正文 ≤5 秒：24/24。
- 首次回答完整、正确且核对保存 ≤60 秒：24/24；失败、重试和同会话重放均为 0。
- 首正文 P50/P95：1951.5/3379.9 ms；完整结果 P50/P95：1951.5/3379.9 ms。
- Nexent 回执未给出模型 ID 或推理档，仍记为未记录。
- 总结器结果：`o10a_pass=true`、`o10b_pass=true`、`batch_errors=[]`。

## 复算与来源

- O9 汇总：`python scripts/o9_three_runs.py --summarize <原始 O9 报告> --out <新目录>`。
- O10 汇总：`python scripts/summarize_o10_latency.py <原始 O10 rows.json> --out <新目录>`。
- 本次汇总命令均退出 0；原始输入分别保存在操作者本机 `local-only/o9-real-1797162951392191700/o9-report.json` 与 `local-only/o10-formal-followup-1797163292671852500/o10-rows.json`。其 SHA-256 分别为 `A35C8A261AC4AC62A51342664A5C5A84CE42A7A015478A79950A83CE9CE929E7` 与 `FB04260048D8272C63B34791C6432D8D63229755D3C276523B6EFA683EA47D59`。公开目录只收纳脱敏汇总，不包含原始业务库或平台凭据。
- 上一批在持久设置变更前 O9 为 15/15；该结果保留于[上一批证据](../2026-12-13-post-storage-live-retest/README.md)，不与本批合并。另一次将尝试编号设为 50–52 的 O9 演练不符合冻结计划编号，保留在本地 `local-only`，不计入正式分母。

本次只证明上述合成样本在当批配置下的工程表现，不替代医学审核、真人学生/专家评测、目标医院验证或官方验收。
