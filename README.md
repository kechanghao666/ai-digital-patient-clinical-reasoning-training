# AI 数字病人临床思维训练

12 月 16 日 · [交付材料、当前界面截图、演示视频与分项结果](docs/evidence/2026-12-16-delivery/README.md)。历史批次按原版本保留。

本项目基于 Nexent 提供模拟问诊、检查开单、病历、评分与教师复核。病例均为教学模拟数据，不用于真实诊疗。

按[部署指南](docs/deployment.md)安装后端，按[账号说明](docs/local-accounts.md)创建教师账号。启动 API 后打开其地址（例如 `http://127.0.0.1:8000/`），主界面由 [React 前端](web/README.md)提供。`frontend/` 是兼容的 Streamlit 前端。默认规则模拟和真实 Nexent 的区别见[集成说明](docs/nexent-integration.md)。

官方[交付 PR #254](https://gitcode.com/ModelEngine/AgentsHub/pull/254)已提交。[官方要求与待办](docs/官方要求核对.md)列出当前交付范围和验收指标。[现场步骤](docs/acceptance-plan.md)涵盖部署、随机演示、问答抽检与评分对照。

[三阶段产品扩展清单](docs/产品扩展清单.md)记录 82 项研发与维护任务。可在 [GitHub PR #1](https://github.com/kechanghao666/ai-digital-patient-clinical-reasoning-training/pull/1) 查看工程检查，在 [AtomGit 过程分支](https://gitcode.com/kechanghao/AgentsHub/tree/topic1/development) 查阅过程记录。各分支进度和[本地复查结果](docs/test-report.md)按提交分别记录。官方成果目录使用固定安装版本，验收以主仓合入和评审为准。

## 文档

| 用途 | 文档 |
|---|---|
| 学生/教师日常操作 | [使用手册](docs/user-guide.md) |
| 新版前端设计与构建 | [设计规范](docs/web-redesign-spec.md)、[web/README](web/README.md) |
| 评测集、测试报告与演示脚本 | [问诊评测](evaluation/README.md)、[测试报告](docs/test-report.md)、[演示视频脚本](docs/demo-video-script.md) |
| 同类软件设计研究 | [设计研究与取舍](docs/software-design-study.md) |
| 查看当前完成项、不足与下一步 | [交付状态](docs/status-review.md)、[11-13全面复盘](docs/project-review-2026-11-13.md) |
| 理解架构与约束 | [技术方案](docs/technical-plan.md) |
| 查看三阶段开发记录 | [开发计划](docs/milestones.md) |
| 核对指标与最终交付物 | [验收计划](docs/acceptance-plan.md)、[第一阶段官方要求与证据台账](docs/官方要求核对.md) |
| 查阅病例设定、教学依据与评分例子 | [决策资料](docs/clinical-decision-review.md)、[评分场景](docs/clinical-review-and-evaluation.md) |
| 配置平台、MCP及反馈链 | [Nexent集成](docs/nexent-integration.md)、[配置字段草案](docs/agent-config-draft.md) |
| 运行验证及维护依赖 | [测试说明](docs/testing.md) |
| 核对来源、许可与AI使用 | [第三方资源与AI工具披露](docs/third-party-and-ai-disclosure.md) |
| 查看版本变化 | [更新记录](CHANGELOG.md) |

源码采用 [MIT License](LICENSE)，第三方资源依各自许可。
