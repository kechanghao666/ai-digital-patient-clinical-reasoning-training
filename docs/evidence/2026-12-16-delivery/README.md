# 课题 1 · 12 月 16 日交付复验

功能基线 6b78aa1。以下相对链接指向同一份源码。演示使用临时账号、合成病例和规则模拟器。

| 必需材料 | 入口 |
|---|---|
| 前端 | [源码及构建](../../../web/README.md) · [依赖锁](../../../web/package-lock.json) |
| 后端及智能体 | [源码](../../../backend/app/) · [依赖锁](../../../requirements.lock) · [平台与工具配置](../../nexent-integration.md) |
| 知识库 | [依据与适用范围](../../评分依据清单.md) · [数据](../../../knowledge/scoring_basis/manifest.json) |
| 模拟数据 | [病例](../../../cases/) · [演练脚本](../../../web/e2e/demo.py) |
| 部署 | [从零部署](../../deployment.md) · [账号](../../local-accounts.md) |
| 操作与截图 | [使用手册](../../user-guide.md) · [登录](01-login.png) · [问诊](05-training-intake.png) · [复盘](08-review.png) · [教师复核](12-teacher-score-review.png) |
| 演示视频 | [师生闭环](student-teacher.mp4) |
| 测试报告 | 下表及[现场抽检步骤](../../acceptance-plan.md) |

[原始条款](../official-20261127/requirements.md#topic-01) · [设计说明](../../technical-plan.md) · [来源与许可](../../third-party-and-ai-disclosure.md)

## 本次运行

运行 python web/e2e/demo.py local-only/acceptance-6b78aa1 --record（复跑换新目录）。[浏览器检查 19/19](browser.txt)，10 轮问诊、开单及回报、封存、教师裁定与发布、学生读回均通过。视频 5 分 17 秒，1440 × 900。临时数据目录已删除。录制模式不含非录制模式的全部异常用例。

## 历史批次复算与正式判定

| 项目 | 已有结果 | 尚需核对 |
|---|---|---|
| 5 专科 | [平台封存与反馈 5/5](../2026-12-16-nexent-followup/README.md) | 现场随机抽取 1 例 |
| 20 轮 ≥95% | [两组模拟首轮各 18/20，修正后平台各 20/20](../2026-12-15-submission/README.md)；[另批平台 16/20、复测 20/20](../2026-12-15-four-checks/README.md) | 评审按设定表判定，至少 19 轮一致 |
| ≥3 名学生分项一致率 ≥85% | [角色演练 11/15、14/15](../2026-12-16-score-simulation/README.md) | 尚无可核实的独立人工对照结论；见[对照程序](../../../scripts/compare_stage_scores.py) |
| 错误触发与定位 | [五例三类错误 15/15，正常误触发 0/15，反馈关联 15/15](../2026-12-15-default-decisions/README.md) | 适用于所列分支 |
| 重复运行和时延 | [最近两批反馈各 15/15，末批问诊 24/24；含历史失败批次](../product-followup/README.md) | 当前终端真实平台预检缺配置，非本版重测 |

运行 scripts/verify_product_followup.py 及各批次目录下的 recheck.py 复算历史结果。正式部署、现场随机用例和评审结论以活动方记录为准。产品扩展独立见[逐项清单](../../产品扩展清单.md)。
