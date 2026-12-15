# 课题 1 提交前复核 · 2026 年 12 月 15 日

应用代码 `5dba544`，评测工具和分表采集更新至 `4cc3596`。本次使用模拟病例。按[原始要求](../official-20261127/requirements.md#topic-01)和[流程](../official-20261127/announcement.md)核对。原 [MR !254](https://gitcode.com/ModelEngine/AgentsHub/merge_requests/254) 等待合入。仓库 CI 需远端结果。本机复跑和评审现场记录分开统计。

## 验收证据

| 项目 | 可复核结果 |
|---|---|
| 五例闭环 | [Nexent 逐例记录](five.jsonl) 5/5。按 CASE-001 至 005 依次 14、17、17、16、17 分。使用原有租户与已配置双角色。本轮在同机独立应用库运行，历史[两角色回导](../2026-12-15-four-checks/README.md)另计。 |
| 随机演练 | [抽取结果](draw.json)先于执行保存。[通用三组](random.json) 3/3，[CASE-003 浏览器](browser.json)师生 18/18，合成账号、模拟器。三组抽取在 5905e97，页面在 5b3fbde，最终版复跑[全部样本](samples.json) 12/12。 |
| 评分与错误定位 | [分开采集](../../review-forms-20261127/README.md)已用历史 AI B 组三份轨迹验证，零容差 15/15。缺项、重复、非数值与版本不符均拒绝。等候至少三名学生和教师独立评分。[默认病例](../2026-12-15-default-decisions/README.md)历史记录复算 15/15 触发且定位、0/15 误触发，真实反馈关联 15/15。 |
| 安装与本地检查 | 同机独立克隆、Python 3.11 新环境按锁文件校验哈希。最终应用 pytest 1380 项通过，377.23 秒。pip check、编译、npm ci、类型检查、构建、npm audit 和 pip-audit 通过。构建与跟踪版仅换行差异。前端和依赖未变。 |
| 媒体与说明 | [操作演示](../2026-12-14-release/student-teacher.mp4) 5 分 00.08 秒，全片解码通过。[部署](../../deployment.md)、[使用](../../demo-20261209.md)、[许可和 AI 说明](../../third-party-and-ai-disclosure.md)、[知识依据](../../../knowledge/scoring_basis/manifest.json)。 |

## 问诊对照

[首测 A](first-A.json) 和 [首测 B](first-B.json) 均为模拟器 18/20。A 多答当时活动和腹痛相关情况。B 单问恶心时带出呕吐，另有一题生成标注时漏填尿痛原子。保留[原题](../../../evaluation/dialogue_check_20261215.json)及[更正记录](../../../evaluation/dialogue_check_corrected_20261215.json)。B 针对已知能力设计，题面去重不能保证能力独立。

[回归 A](regression-A.json) 和 [回归 B](regression-B.json) 各 20/20。每组五个连续会话，重复三次并核对保存和重放。[Nexent A](live-A.jsonl) 使用 5b3fbde，[Nexent B](live-B.jsonl) 使用 5dba544，各 20/20 与参考正文一致且保存和重放正确。API 总时间和首字时间分开统计。正式 20 轮仍由评审抽取并对照设定判断。

按整条事实计算的[主集](strict-main.json) 47/100 和[已用于开发的留出集](strict-holdout.json) 21/40。两集合计范围外事实 0，三次重复及保存均 140/140。相对上次 49/100，单问腹泻及小便疼时收窄了回答，整条事实指标下降。其余仍有部分命中、缺乏对应设定及未回答，需要结合原题分析。

| Edge 固定八问 × 3 | 正确、保存且达时限 | 最慢正文 / 回读（毫秒） |
|---|---:|---:|
| [12 月 9 日原逐字标准](original.jsonl) | 21/24 | 4049 / 4076 |
| [只答腹泻，首批](focused.jsonl) | 22/24 | 5701 / 5719 |
| [相同新标准，单独运行](solo.jsonl) | 24/24 | 3362 / 3378 |

原标准还要求“排便基本正常”。[新标准](../../../evaluation/focused_latency_20261215.json)仅改该问的期望文本，保留原有 5 秒与 60 秒限制。新标准首批有两次首答超过 5 秒。无法从单独运行成功推出稳定达标或确定超时原因。

## 现场操作和复算

按部署指南安装。在工程根目录运行以下命令，第一条只核对已存记录。后两条使用新输出目录，现场按抽取结果替换用例和病例。

```powershell
python docs/evidence/2026-12-15-submission/recheck.py
python scripts/run_engineering_samples.py local-only/site-samples --sample SIM-11 --sample SIM-09 --sample SIM-12
python web/e2e/demo.py local-only/site-case --case CASE-003
```

真实平台按部署手册启用隔离的演练模式。执行 `node web/e2e/acceptance-live.mjs local-only/site-latency --focused-history`。去掉最后一个参数可复跑旧标准。教师按相同病例和量表评分，再与系统原分对照。可选用项目分表工具统计。保留失败、缺失和首次请求。

## 合入后申请草稿

> 申请验收课题 1「AI 数字病人临床思维训练」。成果已通过 [MR !254](https://gitcode.com/ModelEngine/AgentsHub/merge_requests/254) 合入 main。请查阅[工程及复核记录](https://gitcode.com/kechanghao/AgentsHub/blob/topic1/development/docs/evidence/2026-12-15-submission/README.md)，其中列有部署步骤、演示视频、测试数据和复算方法。请安排现场用例抽取和评分对照。

仅在主办方合入后由报名人在原 MR 评论或活动帖使用，附实际合入记录。该草稿尚未发送。
