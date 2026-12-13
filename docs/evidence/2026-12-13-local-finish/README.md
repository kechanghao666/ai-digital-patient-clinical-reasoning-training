# 2026-12-13 本地问诊和演进复核

不需要 Nexent 管理账号。在仓库根目录使用项目虚拟环境，输出目录或文件必须尚不存在。

| 验证对象 | 命令 | 结果 |
| --- | --- | --- |
| 主集 | `python scripts/run_dialogue_eval.py local-only/main-new` | 整事实 48/100，零范围外片段；未触及任何目标片段由 9 降到 5 |
| 已用于分析的留出集 | `python scripts/run_dialogue_eval.py local-only/holdout-new --set evaluation/dialogue_holdout_set.json` | 整事实 18/40，范围外片段 2 → 0。整事实召回率 0.4 → 0.3714，咳嗽加重腹痛问句只返回相关片段 |
| 冻结覆盖集 | `python scripts/run_o3_spotcheck.py --dataset evaluation/o3_question_coverage_20261202.json --report local-only/o3-new.json` | 模拟 20/20，非独立评审 |
| 三种合成学生路径 | `python scripts/rehearse_local_review.py local-only/review-new.json` | 五例各跑未开单、首项开单、全开单。每次等待两段 240 模拟分钟，不作处置。 |

[问答记录](dialogue.json) · [模拟演练明细](review.json)。问答每题新建会话重复三次。年龄、姓名、职业按片段披露，不因问到一个片段就计整项完成。检查命中按开单核对；9 组满足已有延误规则，6 组缺指定检查作对照。后者未触发只说明规则现状，不能证明漏检查没有影响。演练不评估反馈医学准确性，不模拟签名或专家分数，不能用于宣称正式错误决策触发率或评分一致率达标。
