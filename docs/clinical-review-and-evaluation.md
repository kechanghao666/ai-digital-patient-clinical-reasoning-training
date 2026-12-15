# 五专科病例资料与评分场景

正式指标见[官方清单](官方要求核对.md)。下表记录合成病例的内容范围和资料来源。病例与评分依据保留原有草稿状态。

| 病例 | 病例内容 | 参考资料 |
| --- | --- | --- |
| CASE-001 心内 | 核对心电图回报与处置顺序、延误起点、评分引用的可见证据 | [2025 ACS 指南，STEMI 再灌注章节](https://www.jacc.org/doi/10.1016/j.jacc.2024.11.009) |
| CASE-002 普外 | 核对影像与外科会诊的适用条件、复杂与非复杂病例差异、延误是否有明确因果 | [WSES 2025 版指南，诊断与处置章节](https://doi.org/10.1001/jamasurg.2025.6218) |
| CASE-003 神经 | 核对起病、最后正常和到诊时钟，区分明确和不明时间，并审核影像及评分所需证据 | [2026 AHA/ASA 指南，急诊评估和影像章节](https://www.ahajournals.org/doi/10.1161/STR.0000000000000513) |
| CASE-004 呼吸 | 核对病例人群、诊断证据与严重度判定，检查配置是否能覆盖例外 | [ATS 成人 CAP 指南，诊断与管理问题](https://doi.org/10.1164/rccm.202507-1692ST) |
| CASE-005 内分泌 | 核对血钾证据、补液与胰岛素动作拆分、监测与例外，明确哪些缺项触发复核 | [2024 成人高血糖危象共识，Potassium 与治疗监测](https://pmc.ncbi.nlm.nih.gov/articles/PMC11272983/) |

## 历史评分场景

[110 项工程演练](evidence/2026-12-14-close/scores.json)包含 8 项评分差异和 10 项教学歧义。[场景索引](evidence/2026-12-14-close/score-review-18.csv)保留原分和分类。下方是前一批开发集中的部分场景。

### 4 个肺炎评分差异逐项索引

依据固定报告 [`o3_compound_post_c5c50ce.json`](../evaluation/reports/o3_compound_post_c5c50ce.json) 的记录字段 `index`（从 1 起算，数组位置为 index − 1）。下表只展开既有 4 行 `deviation_rubric_asked_no_credit`，不改变分类、分母或判定。

| 报告行 | 病例/版本 | 场景 | 问句与实际回答 | 量表与当前分 | 历史争议 |
| --- | --- | --- | --- | --- | --- |
| `index=35` | CAP-001 v1 | `S3_one_shot_dyspnea` | “有没有气短或呼吸困难？”→“活动后气短。” | `f_dyspnea`“询问气短和呼吸困难”；0/1，仅取得 `f_dyspnea#a1` | 只问一句并得到“活动后气短”，是否应满足 1/1；还是必须追问活动耐量/呼吸困难程度？ |
| `index=36` | CAP-001 v1 | `S2_dyspnea_two_questions` | “有没有气短？”→“活动后气短。”；“呼吸困难吗？”→“活动后气短。” | 同上；0/1，两次回答均只指向 `f_dyspnea#a1` | 分两轮换说法是否算问齐；重复同一片段是否应视为未新增证据？ |
| `index=39` | CAP-001 v2 | `S3_one_shot_dyspnea` | “有没有气短或呼吸困难？”→“活动后气短。” | 同上；0/1，仅取得 `f_dyspnea#a1` | 同 v1 单问口径；是否需要按版本分别冻结？ |
| `index=40` | CAP-001 v2 | `S2_dyspnea_two_questions` | “有没有气短？”→“活动后气短。”；“呼吸困难吗？”→“活动后气短。” | 同上；0/1，两次回答均只指向 `f_dyspnea#a1` | 同 v1 分轮口径；是否允许将重复回答计为完成度？ |

### 10 个教学歧义场景逐项索引

依据同一固定报告 的 `for_teaching_review` 行。下表只展开既有 10 行，不改变分类或分母；`evidence_events` 为该行实际封存事件。

| 报告行 | 病例/版本 | 场景 | 已记录问句与回答 | 当前判定 | 原始证据 | 历史争议 |
| --- | --- | --- | --- | --- | --- | --- |
| `index=37` | CAP-001 v1 | `S1c_dyspnea_then_vague` | 气短问→“活动后气短。”；“后来呢？”→发热寒战 | 0/1 | `runs[36].turns`、`evidence_events[0]` | “后来呢”转到无关症状，是否影响气短问诊完整度？ |
| `index=41` | CAP-001 v2 | `S1c_dyspnea_then_vague` | 同上；v2 追问得到起病信息 | 0/1 | `runs[40].turns`、`evidence_events[0]` | 同场景不同版本追问内容不同，是否应分别计分？ |
| `index=78` | DKA-001 v1 | `S2b_generic_stop_medication` | 诱因问→“三天前感冒发烧。”；“有没有停药？”→“胰岛素自己停了两天。” | 2/2 | `runs[77].turns`、`evidence_events[0]` | 泛问“停药”得到胰岛素停药，是否足以满足“胰岛素是否中断”？ |
| `index=84` | DKA-001 v2 | `S2b_generic_stop_medication` | 同上 | 2/2 | `runs[83].turns`、`evidence_events[0]` | 同 v1；是否要求明确说出“胰岛素”？ |
| `index=87` | STROKE-001 v1 | `S1c_onset_time_then_vague` | 起病时间问→“上午9点半……”；“后来呢？”→肢体症状 | 2/2 | `runs[86].turns`、`evidence_events[0]` | “后来呢”是否可作为起病时间问诊的合格追问？ |
| `index=91` | STROKE-001 v2 | `S1c_onset_time_then_vague` | 同上 | 2/2 | `runs[90].turns`、`evidence_events[0]` | 同 v1；是否因追问内容不同而改变？ |
| `index=95` | STROKE-001 v1 | `S1c_afib_then_vague` | 房颤问→“有房颤好几年。”；“后来呢？”→高血压史 | 1/1 | `runs[94].turns`、`evidence_events[0]` | 追问转到高血压，是否影响房颤问诊计分？ |
| `index=99` | STROKE-001 v2 | `S1c_afib_then_vague` | 同上 | 1/1 | `runs[98].turns`、`evidence_events[0]` | 同 v1；是否要求区分“有房颤”和“规律服药”？ |
| `index=105` | STROKE-001 v1 | `S2b_surgery_without_trauma_word` | 抗凝、出血、手术三问；出血问回答含“没有外伤” | 1/1 | `runs[104].turns`、`evidence_events[0..1]` | 未明问“外伤”但回答主动提及，是否满足“手术外伤史”量表？ |
| `index=110` | STROKE-001 v2 | `S2b_surgery_without_trauma_word` | 同上 | 1/1 | `runs[109].turns`、`evidence_events[0..1]` | 同 v1；主动披露是否应改变计分或仅记录为额外信息？ |
