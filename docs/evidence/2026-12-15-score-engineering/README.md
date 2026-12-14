# 评分与病情演进工程测试记录

**执行日期：2026-12-15**  
**代码基线：** `57414702a023678970390a4a00e4d67a480138c4`  
**环境：** Windows 本地 Python 3.11；隔离临时数据库；确定性规则模拟器；真实模型调用 0 次。

## 评分回归

执行：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_assessment_feedback.py tests/test_score_reviews.py tests/test_compound_score_audit.py -q
```

结果：**65 passed，42.51 秒**。

另对 APPY、CAP、DKA、STROKE 四例的 8 个版本、22 个组合评分事实执行 110 个独立问诊—封存—评分场景。逐场景的病例、量表项、患者回答、命中原子、封存得分和封存后重放结果见 [`o3_scored_compound_20261215.json`](../../../evaluation/reports/o3_scored_compound_20261215.json)。

| 工程核对结果 | 实测 |
|---|---:|
| 依现有量表文字可判定的场景 | 100 |
| 与量表文字一致 | 92 |
| 评分差异（均为“问句覆盖量表文字但未得分”） | 8 |
| 需教学判读、未计入一致性分母 | 10 |
| 110 个场景的封存后重放及分数保持 | 全部通过 |
| 重复请求幂等检查 | 全部通过 |

八个差异为：APPY-001 v1/v2 `f_gi` 各 1 项；CAP-001 v1/v2 `f_dyspnea` 各 2 项；DKA-001 v1/v2 `f_hx` 各 1 项。逐项得分及理由以原始 JSON 为准。本测试验证系统实际执行了什么分，不代表这些分数经临床或教学裁定正确。

四病例场景内自动计分累计（注意：这是重复独立场景的分数求和，不是学生成绩或病例总成绩）：APPY 16/34、CAP 10/20、DKA 20/42、STROKE 28/34。

## 病情演进回归

执行：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_exam_evolution.py tests/test_treatment_evidence.py -q
```

结合评分三套回归再次执行上述五套测试，结果为 **116 passed，47.59 秒**。这些是规则模拟器工程回归，不构成官方现场抽测或临床确认的“明显错误决策 100% 触发”结论。错误决策正式验收的分母和场景仍须按官方评审口径确定。

## 边界

本记录是工程验证，不能替代官方要求的 20 轮独立问答评审、至少 3 名学生与教师评分对照、现场随机抽测或官方验收。脚本将歧义场景单独保留，没有修改原分、病例内容或医学结论。
