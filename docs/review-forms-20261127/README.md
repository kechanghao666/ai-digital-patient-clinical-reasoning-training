# 人工评审准备包（尚未开始正式评测）

病例/量表/知识的文件指纹已固定在 [manifest.json](manifest.json)。这是可填写材料，不是已完成的预登记或评审。平台最终配置尚未冻结；正式执行前由独立评审人员确认并冻结题目、许可披露事实、错误场景、评分容差、聚合方法、失败与缺失的处理规则，记录签署时间。若内容或版本改变须产生新清单，不能覆盖原评测依据。

- [20 轮问答表](问答抽检_20轮_待填写.csv)：暂按每科 4 个空槽位组织，独立评审可调整分配后冻结。问题和答案未代填；20 轮≥95%意味着至少19轮符合已确认判定规则。不得把开发者20题自动规则结果重新命名为独立抽检。失败/超时保留，分母处理在执行前确认。
- [至少3名学生评分表](学生专家评分_至少3人_待填写.csv)：3个计划槽位×5环节，不是3名已参加学生。教师先独立打分，再填系统原分；一致率分母、分项容差与聚合公式未确定之前，不给85%结论。身份映射和填写后的实际材料放受限目录。
- [错误决策演进表](错误决策演进_待临床定义.csv)：5病例×6路径，共30个待审槽位；正常/例外不自动计入“错误决策触发率”的分母。临床人员确认行为、证据、时间、后果和例外后才建规则；遗漏分支不得从分母静默排除。

4个肺炎评分差异与10个教学歧义场景维持原分类，单独待教学裁定；不得为提高一致率把正式抽样中出现的同类失败事后删掉。本包不含实际医学意见、学生成绩或签名。逐项定位见[五专科医学审核与验收记录](../clinical-review-and-evaluation.md)的两张展开表，原分类和分母不变。

## 交接前核对

```powershell
.\.venv\Scripts\python.exe scripts/check_review_package.py --require-blank --report local-only/review-package-check.json
.\.venv\Scripts\python.exe scripts/summarize_evaluation_forms.py --forms-dir docs/review-forms-20261127 --report local-only/review-baseline.json
```

第一条核对冻结病例文件/量表/知识清单哈希、三张表的表头与计划行数，并确认真实表单仍为空。第二条对空表跑出基线；每个比率的 `numerator` 和 `denominator` 分别给出分子、分母，`policy` 说明计算口径；`row_numbers` 用于回查参与该比率的 CSV 行，被排除行及原因见 `invalid_rows`。正式填写后仍用同一汇总器，不得另建分母或手工改百分比。汇总器的临时合成副本边界由 `docs/evidence/2026-11-29-review-handoff/synthetic-rehearsal.json` 及 `tests/test_delivery_and_forms_tools.py` 覆盖。
