# 第一阶段 O/M 逐项审计（2026-12-02）

同日后续复核见[接续记录](../../第一阶段接续-20261202.md)。AtomGit 快进同步成功，第 71 楼可读取，全量复跑 1005 项通过。以下保留此前批次及其访问条件。

本审计对照[官方需求归档](../official-20261127/requirements.md)、[官方公告归档](../official-20261127/announcement.md)、[当前覆盖表](../../第一阶段覆盖表.md)及本仓库现存代码和证据。官方条款、项目工程目标、通行实践和可选项分开标注。工程样本、CI、模拟器与开发者自测均不视为临床审核、真人试用或官方验收。

**版本边界：** 本轮验证的应用源码 commit 为 `2a0c87838a927a23dca2f0052240db79af6835bc`；该 SHA 的 GitHub verification、Python tests/sample runner/compileall、frontend typecheck/build/demo、dependency audit 与 web 检查均通过。本审计更新仅改文档，PR #1 后续 head/CI 以 GitHub 实时状态为准。AtomGit Fork `topic1/development` 仍为 `7070a2a52bdbc003280fd644f4b1d4423b6a5058`：目标是源分支祖先，但非交互推送因 GCM 无法取得密码而失败，远端复核未变化。用户已授权 Nexent 目标 `http://127.0.0.1:3000`、导入/发布及无数值上限的已配置模型调用；仍需其安全登录并提供真实平台导出/tenant 映射。官方 Nexent 导出、导入、发布、临床/学生评测及官方验收均未因此改变。

| 项 | 分类与要求 | 当前状态 | 未关闭项 / 责任方 | 证据与复核位置 |
| --- | --- | --- | --- | --- |
| O1 | **官方**：Nexent 双智能体编排、工具调用与知识能力 | 已实现但未达标 | 用户已授权 `http://127.0.0.1:3000`、导入/发布及配置模型调用。授权项目路径现可访问；其中 `local-only/20261201-nexent-zero/delivery` 的两个角色文件通过结构/凭据模式检查，但名称仍为 candidate、model ID 未绑定、来源未证实，随附记录为 0 次新外部模型请求且未导入目标实例。Nexent UI 当前要求登录；正式导出来源、MCP 扫描、模型/知识重绑和发布均未完成。 | [平台就绪、授权和精确阻塞](../2026-12-02-platform-readiness/README.md)、[当前工作树验证](current-worktree-validation.md)、[导出清单](../../../deliverables/AgentsHub/行业智能体/医疗/AI数字病人临床思维训练/CHECKLIST.md)、[集成代码](../../../backend/app/) |
| O2 | **官方**：至少五个不同专科结构化病例，教师可新增 | 工程口径已实现；正式教学未达标 | 5 个唯一病例、11 个版本均为草稿；临床内容、审核人资质和发布须由合格审核人/校方确认。`7070a2a` 是早期样本批次，不是当前最终源树身份。 | [病例与教师回归](../../../tests/test_teacher_cases.py)、[最终 12 组源指纹](../2026-12-02-engineering-samples-12-final/summary.json) |
| O3 | **官方**：只回答授权事实，20 轮抽检一致率至少 95% | 已实现但未达标 | 修订 oracle 后的 20/20 为同一开发者模拟器回归，不能作为盲测；独立评审、医学判定、真实模型/学生样本未完成。 | [O3证据及边界](../2026-12-02-o3-question-coverage/README.md)、[规范化报告](../2026-12-02-o3-question-coverage/after-oracle-revision-canonical.json)、[独立盲评准备协议](../../review-forms-20261127/o3-independent-blind-test-protocol.md) |
| O4 | **官方**：五例全流程闭环并现场随机抽一例 | 工程模拟已完成；正式验收未达标 | 12 组本地规则模拟器样本不是 Nexent 五例、教师实际复核或评审现场随机。需在同一授权实例完成并留存每例训练号及反馈来源。 | [五病例与12样本报告](../2026-12-02-engineering-samples-12-final/summary.json)、[专项测试](../../../tests/test_five_specialties.py)、[演示索引](../../demo-20261209.md) |
| O5 | **官方**：五环节分项、扣分理由、改进建议及轨迹回放 | 工程口径已实现；临床准确性未验证 | 临床建议和模型对时序的解释仍须专家逐项核验；真人评分对照未进行。 | [评分代码](../../../backend/app/scoring.py)、[验证批次](../2026-12-02-continuation-validation/README.md)、`tests/test_score_reviews.py` |
| O6 | **官方交付建议/课题场景**：学生自主选检并覆盖不当检查 | 已实现但未达标 | 自主开单、无关检查中性结果及费用评分已有工程实现；“不当检查导致演进”的适用条件和例外须由临床人员定义，不能自行补医学因果。 | `backend/app/main.py`、`web/src/Training.tsx`、`tests/test_cases_config.py`、[临床决策审阅](../../clinical-decision-review.md) |
| O7 | **官方**：明显错误决策触发率 100%，反馈指出错误环节 | 已实现但未达标 | 现有规则仅覆盖有限延误分支，不能证明所有明显错误都触发；须经临床人员确定行为、条件、时限、后果、例外并逐例审核。 | `tests/test_cases_config.py`、[错误决策审计](../2026-11-29-error-decision-audit/README.md)、[最终工程样本](../2026-12-02-engineering-samples-12-final/summary.json) |
| O8 | **官方**：至少十组正常、异常或边界样本 | 证据不足 | 工程夹具 12/12 通过，不代表 10 组正式临床/教学样本；正式预期须经专业人员确认并冻结。 | [12组逐例输入输出及限制](../2026-12-02-engineering-samples-12-final/summary.json)、`scripts/run_engineering_samples.py` |
| O9 | **官方**：相同输入独立运行三次，结论方向一致 | 证据不足 | 12 个相同输入各独立运行三次，36 个模拟会话逐项结果一致，[对应训练与指纹](o9-three-runs.json)。正式 Nexent 三次独立运行仍待实测。 | [历史反馈完成记录](../2026-11-12-trusted-feedback-completion.json)、[续接验证边界](../2026-12-02-continuation-validation/README.md) |
| O10a | **官方**：单次交互首个有效正文 ≤5 秒 | 未达标 | 最近真实单问 7.6735 秒；历史候选三问 9.920/8.187/8.338 秒。无新真实延测。 | [真实单问时点](../2026-12-01-engineering-handoff/browser-real.json)、[候选三问](../2026-11-27-o10a-candidate-real-three-turns.json)、[阻塞](../2026-12-02-platform-readiness/README.md) |
| O10b | **官方**：单次交互完整回答可见且持久化 ≤60 秒 | 证据不足 | 最近真实样本仅 n=1；页面正文与保存事件匹配，但不足以证明稳定性。历史候选 3/3 不能替代当前版本测量。 | 同 O10a 记录；后续按[平台复验步骤](../2026-12-02-platform-readiness/README.md)记录请求关联、失败和超时 |
| O11 | **官方**：干净环境一次部署成功；现场随机至少三条 | 已有工程证据，未达标 | 仅有同机/托管环境合成部署证据；独立机器与正式现场随机尚未执行。本轮已准备[操作员 runbook 与空白记录表](o11-live-runbook-and-forms.md)，不代表实测。 | [历史干净克隆](../2026-11-25-clean-copy-deployment.json)、[部署指南](../../deployment.md)、[本轮 runbook](o11-live-runbook-and-forms.md) |
| O12 | **官方公告**：完整可点击前端，无占位按钮 | 工程口径已实现；覆盖证据不完整 | 主流程及局部无障碍检查有合成证据；尚未逐路由完测所有错误/空态、真实课堂和完整无障碍。本轮新增[路由与验收矩阵](o12-ui-path-matrix.md)。 | [UI路径矩阵](o12-ui-path-matrix.md)、[浏览器探针](../2026-12-02-continuation-validation/browser-probe.json)、[UI工作区](../../ui-workspace.md) |
| O13 | **官方**：仅自造/脱敏数据、醒目教学提示、来源/许可/AI披露 | 已实现但未达标 | 正式包缺两份经审查导出。授权项目目录中的 candidate 包仅通过结构/凭据模式检查；名称、空 model ID、零外部调用和未导入记录均不足以证明它来自 Nexent 正式导出，因此没有复制到公开包。传递依赖许可、临床指南条款和早期 AI 工具标识仍待核实。见本轮[公开内容审计](o13-public-content-audit.md)。 | [披露表](../../third-party-and-ai-disclosure.md)、[包验证器结果与范围](o13-public-content-audit.md)、[当前工作树验证](current-worktree-validation.md)、[导出清单](../../../deliverables/AgentsHub/行业智能体/医疗/AI数字病人临床思维训练/CHECKLIST.md) |
| O14 | **官方公告/需求包**：源码、依赖锁、测试、部署、使用资料、报告、设计说明、3–8分钟视频及上游 PR 合入 | 已实现但未达标 | 工程材料与 219.88 秒模拟器视频存在；12/1 台账记载已在报名楼提交中期视频/过程分支，但本轮不能实时确认链接。GitHub PR #1 `2a0c878...` 的 CI 全绿，但它不是 AgentsHub 上游 PR。AtomGit 推送因非交互 GCM 缺少凭据失败；当前本地 candidate JSON 不作为正式导出，Nexent UI 仍需所有者登录，正式同版本包、上游 PR 合入和验收申请均未完成。 | [交付物索引与差距](o14-delivery-inventory.md)、[当前工作树验证](current-worktree-validation.md)、[视频说明/哈希](../../demo-video-script.md)、[正式导出门禁](../../release-gate-20261129.md) |
| O15 | **可选加分**：语音问诊 | 未实现；不是必需缺陷 | 不阻塞第一阶段必需工程项；如纳入后续范围，须另验可编辑转写、错误恢复和隐私披露。 | 无语音模块；当前覆盖表 O15 行 |
| M1 | **项目工程目标**：科室/亚专科参考目录及校方启用 | 已实现但未达标 | 34/143 来源差异、原始材料归档及真实院校清单未闭合；不得代填校方设置。 | [目录来源范围](../../科室目录来源与范围.md)、`tests/test_department_catalog.py`、[专项验证](../2026-12-02-continuation-validation/README.md) |
| M2 | **项目工程目标**：病例副本、发布/停用/恢复、差异/回滚与审计 | 已实现但未达标 | 本轮新增教师可见内容 diff 和“从较早版本创建新草稿”的回退，保留原版本、清除审核字段、记原因/操作者/来源并支持同请求重放；未自动发布。停止后恢复/归档、防篡改审计和真实审核身份仍缺。 | `backend/app/case_store.py`、`backend/app/teacher_api.py`、`web/src/pages/teacher/CaseManager.tsx`、`tests/test_case_copy_publish_visibility.py`、`web/e2e/teacher-panel.mjs`；后端病例专项 22 项、合成教师浏览器探针 49 项通过。 |
| M3 | **项目/校方目标**：学期、课程、小组、轮转、带教、补考与成绩历史 | 已实现但未达标 | 基础学期/课程/分组和跨期复用已实现；轮转、带教、补考和历史成绩口径须校方决定。 | `tests/test_roster.py`、`tests/test_roster_templates.py`、[验证记录](../2026-12-02-continuation-validation/README.md) |
| M4 | **项目治理目标**：角色、资质、权限和敏感操作审计 | 已实现但未达标 | 管理员/教研角色、全覆盖审计、日志治理和审核人真实资质证明未闭合；由授权方提供身份/权限决定。 | `tests/test_accounts.py`、`tests/test_reviewer_qualifications.py`、[账号审计边界](../../第一阶段覆盖表.md) |
| M5 | **项目运维目标**：备份恢复、告警与修复 | 已实现但未达标 | 同机合成数据恢复已验证；异机/生产/在线恢复、Windows ACL、监控告警和修复工具未验证或未实现。现有 `/health` 只返回服务状态和适配器模式，不定义告警接收方、SLA 或安全修复动作；未在缺少运维策略时擅自创建自动修复。 | [备份恢复实现](../../../backend/app/backup_restore.py)、`scripts/restore_drill.py`、`backend/app/main.py` 的 `/health`、`tests/test_data_backup_restore.py`、[历史干净克隆](../2026-11-25-clean-copy-deployment.json) |
| M6 | **项目部署目标**：独立部署、升级、HTTPS/守护及恢复 | 已实现但未达标 | 生产迁移、升级、异机部署、反向代理/HTTPS/守护和现场故障恢复未验证。 | [部署指南](../../deployment.md)、[历史干净克隆](../2026-11-25-clean-copy-deployment.json) |
| M7 | **官方来源要求 + 项目治理目标**：教学依据、版本和临床审核 | 已实现但未达标 | 依据仍有草稿及专科覆盖不足；条款映射、审核签字、撤回/历史适用范围须临床人员确认。 | [知识资产清单](../../../knowledge/teaching_basis/manifest.json)、`tests/test_knowledge_provenance.py`、`tests/test_knowledge_coverage.py` |
| M8 | **通行教学评测实践**：专家与学生效果评估 | 证据不足 | 真实学生/专家量表、信度效度和队列结果均未采集；须先确认分母与判定规则。 | [评审/表单工具回归](../2026-12-02-continuation-validation/README.md)、`tests/test_delivery_and_forms_tools.py` |
| M9 | **通行体验/无障碍实践**：设备、键盘、缩放和流程恢复 | 证据不足 | 本轮补充 390/320 px 触屏仿真完整流程各 34/34，并修复 320 px 下页面宽度被拉大的问题；真机、软键盘、屏幕阅读器、完整无障碍和真实学生试用仍未完成。 | [M9移动视口探针](m9-mobile-viewport-probe.md)、[键盘验证](../2026-11-29-student-keyboard/validation.json)、[UI路径矩阵](o12-ui-path-matrix.md) |
| M10 | **项目隐私治理目标**：去标识化、留存/删除、审计和许可证 | 已实现但未达标 | 班级限定导出和生成审计存在；删除/保留策略、通用访问审计、防篡改和完整许可/NOTICE 审核未闭合。未执行删除。 | [披露与许可状态](o13-public-content-audit.md)、`tests/test_sensitive_access.py`、`tests/test_teacher_export.py` |
| M11 | **通行教师效率实践**：模板、批量任务与跨学期复用 | 已实现但未达标 | 工程模板和批量复用已通过回归；真实教师流程和校方规则未验证。 | `tests/test_roster_templates.py`、[验证记录](../2026-12-02-continuation-validation/README.md) |
| M12 | **项目观测/第二阶段成本目标**：调用量、失败率、P95、成本 | 已实现但未达标 | 工程统计和按次数预算实现；真实 token、费用与正式平台 P95 未取得，保持 unknown。 | `backend/app/integration/turns.py`、`scripts/turn_stats.py`、[阶段二验收表](../../阶段二模型能力验收表.md) |

## 官方时限和本轮交付附件

- [官方来源/时限实时核验边界](official-current-deadline-check.md)
- [当前工作树验证与 Nexent 候选边界](current-worktree-validation.md)
- [O11 操作员 runbook 与现场空白随机记录表](o11-live-runbook-and-forms.md)
- [O12 UI 路径矩阵](o12-ui-path-matrix.md)
- [O13 公开内容审计](o13-public-content-audit.md)
- [O14 交付物清单](o14-delivery-inventory.md)

**结论：** O1–O14 均未达到可无条件宣称正式验收完成的证据标准；O15 是可选项。M1–M12 的工程实现和证据不等于校方、临床、真人或生产运维验收。用户/负责人需要处理的外部动作集中列于各行，尤其是提供平台正式导出与目标实例、安排合格临床/学生评审、确认截止口径及提交上游 PR。
