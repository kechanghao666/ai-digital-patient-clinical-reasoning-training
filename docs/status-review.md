# 项目交付状态

当前安装版以[交付包](../deliverables/AgentsHub/行业智能体/医疗/AI数字病人临床思维训练/README.md)为准。查看[官方办理与待验收事项](官方要求核对.md)、[产品范围](产品扩展清单.md)和[运行记录](test-report.md)。

## 历史批次（版本与提交状态仅适用于记录时点）

**工程分支补测**　[真实 Nexent 肺炎问诊](evidence/2026-12-16-nexent-followup/README.md)首次 4/6，候选片段修正后三轮合计 18/18，五专科封存及反馈 5/5。官方 PR 原安装版为 `a19b0f2`，下列旧批次结果按原版本保留。

2026 年 12 月 16 日。[官方 PR #254](https://gitcode.com/ModelEngine/AgentsHub/pull/254) 的成果提交为 `c9ee96b`，固定安装版本 `a19b0f2`，待维护者合入。工程在 [AtomGit](https://gitcode.com/kechanghao/AgentsHub/tree/topic1/development) 和 [GitHub PR #1](https://github.com/kechanghao666/ai-digital-patient-clinical-reasoning-training/pull/1) 同步维护。见[当前工程复核](test-report.md)、[官方办理](官方要求核对.md)、[产品扩展](产品扩展清单.md)与[现场步骤](acceptance-plan.md)。

[提交前复核](evidence/2026-12-15-submission/README.md)记录了 5/5 例真实 Nexent 工程闭环、12/12 组工程样本和 18/18 步浏览器演练。问答两批首测各 18/20，修订后同题各 20/20，时延有过超时。合成评分演练和正式学生样本分开统计。[错误决策记录](evidence/2026-12-15-default-decisions/README.md)覆盖默认病例，15/15 触发并定位。

## 历史记录

历次测试和版本进展可查阅[证据目录](evidence/README.md)、[项目推进记录](项目推进记录.md)及[原复盘全文](https://gitcode.com/kechanghao/AgentsHub/blob/13a6d629213986bdc39f65f1726acd2a73cebb86/docs/status-review.md)。旧记录中的待办已停止使用。

## 新增确定问题

本轮未新增已确认的业务缺陷。N10问诊评分事实不可达、N11内部/公开编号冲突已修复并纳入现有回归；此标题保留供既有文档链接使用，不把已关闭问题重新列为待修。

## 一手资料核对及适用范围

- 活动公告正文已通过官方讨论detail接口取得；明确报名评论成功回复、D后3自然日启动、D后30自然日Demo、至少每7自然日仓库更新及PR合入后验收等要求。[活动公告](https://gitcode.com/org/ModelEngine/discussions/26)
- 本人[报名评论](https://gitcode.com/org/ModelEngine/discussions/26#discussion-comment-04b2a88f096e4185bf2c00955fc9986e)新增回复ID为d1f69995e666488d81b7fd1789c02020；账号atomgit_01，2026-11-09 09:17:11+08。原文：“恭喜您报名成功，可以开始开发，并将提交的PR同步到本评论下。”未查私信或内部权限。
- 需求包映射见[验收计划](acceptance-plan.md)。平台/人员/正式交付证据不能由测试数量替代。
- [2024高血糖危象共识](https://pmc.ncbi.nlm.nih.gov/articles/PMC11272983/)和[AHA/ASA 2026卒中指南](https://www.ahajournals.org/doi/10.1161/STR.0000000000000513)仅为既有候选来源，本轮未重新做临床指南系统检索、医学批准或中国适用性审核。
