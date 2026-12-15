# 五环节评分对照演练

同学一至三和老师一均为程序演练角色。每轮有三份新训练，分别对应 APPY-001、CAP-001、DKA-001 的第 2 版。先按量表记录角色评分，再读取系统原分。按分项等权、零容差统计。两轮使用不同训练轨迹，各自报告。是否可用作验收样本按活动组确认的范围办理。

| 轮次 | 量表评分和系统分 | 分项一致数 | 差异 |
|---|---|---|---|
| [第一轮](第一轮/评分汇总.csv) | [量表](第一轮/量表评分.csv) · [系统](第一轮/系统评分.csv) | [11/15，73.33%](第一轮/分项对照.csv) | 三项检查合理性未计入量表评分，另有一项肺炎病史差异 |
| [第二轮](第二轮/评分汇总.csv) | [量表](第二轮/量表评分.csv) · [系统](第二轮/系统评分.csv) | [14/15，93.33%](第二轮/分项对照.csv) | 肺炎病史采集的量表分为 2，系统分为 3 |

第二轮在开训前明确检查合理性占 1 分。两轮肺炎病例问到咳嗽咳痰，患者自行提到胸痛。量表评分按主动询问处理，系统按获得的事实给分，差异保留。没有回填首轮分数。

在工程根目录运行 `python docs/evidence/2026-12-16-score-simulation/recheck.py`，核对两份原分、训练编号、逐项对照和汇总。[教师与学生分表统计说明](../../review-forms-20261127/README.md)另列。分表工具已修正检查环节满分校验，原始成绩不变。

## 演练后修正

两轮评分均发生在此次修正之前。肺炎病例中的“咳得厉害时右侧胸口痛”属于胸痛信息。之前系统只因这句话含“咳”就连带披露了胸痛。修正后，两版病例仅问咳痰或重复问时只回答“咳黄绿色的痰。”，封存时不计整项。追问胸痛或一次明确询问两者可取得完整信息。病例、量表和已封存记录保持原样。五专科满分流程现明确询问胸痛。

[回归测试](../../../tests/test_ask_event_atoms.py)修正前复现多答。修正后问诊及五专科相关测试 210 项通过，隔离模拟工程样本 12/12。相同 140 问各跑 3 次，保存和答复一致性均为 140/140。与前一批比较，唯一发生变化的回答是开发留出集第 27 题“咳嗽有痰吗”。原整事实判定要求同时得到两段信息，因此严格主集保持 47/100，留出集由 21/40 变为 20/40。保留原标注与历史分数。该项修正只在本地模拟器复验，未重新执行平台抽测或师生对照。

在工程根目录使用空输出目录复现。

```powershell
python -m pytest -q tests/test_ask_event_atoms.py tests/test_five_specialties.py tests/test_dialogue_session_eval.py tests/test_dialogue_scope.py tests/test_compound_score_audit.py tests/test_patient_completion.py tests/test_natural_dialogue.py
python scripts/run_engineering_samples.py local-only/recheck-cap-samples
python scripts/run_dialogue_eval.py local-only/recheck-cap-main
python scripts/run_dialogue_eval.py local-only/recheck-cap-holdout --set evaluation/dialogue_holdout_set.json
```
