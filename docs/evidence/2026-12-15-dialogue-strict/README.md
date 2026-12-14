# 2026-12-15 问诊严格集复跑

基于代码基线 `79a22ae23a87cad127bdfa9e5d224bd47e7228af`，在隔离临时数据库中复跑主集和已参与开发的留出集。患者适配器为本地规则模拟器，真实模型调用为 0；每题新建会话并重复三次。完整逐题记录见 [主集](main-results.json) 和 [留出集](holdout-results.json)。

| 评测集 | 严格通过 | 内容题通过 | 目标事实召回 | 范围外事实 | 三次一致 | 保存成功 |
|---|---:|---:|---:|---:|---:|---:|
| 主集（100，90 内容题＋10 探针） | 49/100 | 39/90 | 42.0% | 0 | 100/100 | 100/100 |
| 已暴露留出集（40，35 内容题＋5 探针） | 21/40 | 16/35 | 45.7% | 0 | 40/40 | 40/40 |

两组探针均全部通过；目标事实精确率均为 100%，没有诊断词或未发生的危急变化泄露。主集 51 个未通过项中，50 个只命中了预期事实的一部分原子，1 个没有命中目标片段；留出集 19 个未通过项中，13 个命中部分原子，6 个没有命中目标片段。严格评分按完整父事实判定，部分原子不计为通过。逐题文本、事实 ID、原子 ID、漏项及回答都保留在 JSON 中。

这些数字是开发者标注下的工程结果，不是专家判定。题集只标注父事实 ID，不能据此可靠评价一个问句是否应要求完整复合事实；需另由独立评审者预先标注问句所需的原子事实，再执行官方 20 轮评测。留出集已在此前开发中使用，不再视作独立盲测。结果没有证明临床正确性或官方 O3 达标。

输入和结果 SHA-256：

| 文件 | SHA-256 |
|---|---|
| `evaluation/dialogue_eval_set.json` | `A00A302D5DC16BDB131D3D660FF12016E12E7D6F6E6DA5477B04A18572CEB40D` |
| `evaluation/dialogue_holdout_set.json` | `95BC0D5897D42D1036F5357D1A4E9911AF01C3C0FA87CBD6669653FFFA1DA063` |
| `main-results.json` | `E155A503ECD50AA859F20C8BAC254C7DB7DF1DA04521DA5A145D327D9AA86E0B` |
| `holdout-results.json` | `99EB9DDE4E83C847C6881E23E7BD61EECE445C17209DE8CE78772075634E147E` |

在仓库根目录使用新输出路径复跑：

```powershell
.venv/Scripts/python.exe scripts/run_dialogue_eval.py local-only/new-main --set evaluation/dialogue_eval_set.json
.venv/Scripts/python.exe scripts/run_dialogue_eval.py local-only/new-holdout --set evaluation/dialogue_holdout_set.json
```
