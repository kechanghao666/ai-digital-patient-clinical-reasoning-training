# AI 数字病人临床思维训练

[部署与启动](docs/deployment.md) · [教师与学生操作](docs/user-guide.md) · [演示视频](docs/evidence/2026-12-16-delivery/student-teacher.mp4) · [测试报告](docs/test-report.md) · [交付包](deliverables/AgentsHub/行业智能体/医疗/AI数字病人临床思维训练/README.md)

本项目基于 Nexent 提供模拟问诊、检查开单、病历、评分与教师复核。病例均为教学模拟数据，不用于真实诊疗。

## 版本与交付

| 用途 | 入口 |
|---|---|
| 安装与现场演示 | [固定源码 ee287e2](https://gitcode.com/kechanghao/AgentsHub/tree/ee287e2f5f26544f651f31b11865f5601504d082) · [双角色导入](deliverables/AgentsHub/行业智能体/医疗/AI数字病人临床思维训练/IMPORT.md) |
| 查阅测试原文 | [复测记录 633c207](https://gitcode.com/kechanghao/AgentsHub/blob/633c207cbbab0d0e1fec820f2d690ee0365b8366/docs/evidence/clinical-closure/README.md) · [交付核对表](deliverables/AgentsHub/行业智能体/医疗/AI数字病人临床思维训练/CHECKLIST.md) |
| 查看最新工程 | [GitCode 过程分支](https://gitcode.com/kechanghao/AgentsHub/tree/topic1/development) · [GitHub main](https://github.com/kechanghao666/ai-digital-patient-clinical-reasoning-training/tree/main) · [持续集成](https://github.com/kechanghao666/ai-digital-patient-clinical-reasoning-training/actions/workflows/ci.yml) |

[本轮修订与实测](docs/evidence/clinical-closure/README.md)包括五例师生复测、问答原文与耗时、三批真实平台结果、手机问诊和班级复核截图。完整工程按有权限的教师发布流程开放考核；内置草稿仅用于演练。

按[部署指南](docs/deployment.md)安装后端，按[账号说明](docs/local-accounts.md)创建教师账号。启动 API 后打开其地址（例如 `http://127.0.0.1:8000/`），主界面由 [React 前端](web/README.md)提供。`frontend/` 是兼容的 Streamlit 前端。服务默认自动选择已配置的 Nexent 或星火直连，无授权时使用本地模拟。真实 Nexent 的配置见[集成说明](docs/nexent-integration.md)。

官方[交付 PR #254](https://gitcode.com/ModelEngine/AgentsHub/pull/254)已提交。[官方要求与待办](docs/官方要求核对.md)列出当前交付范围和验收指标。[现场步骤](docs/acceptance-plan.md)涵盖部署、随机演示、问答抽检与评分对照。

[三阶段产品扩展清单](docs/产品扩展清单.md)记录 82 项研发与维护任务。验收以主仓合入和评审为准。

[专科练习实测与限制](docs/evidence/specialty-practice/README.md)：132 个专科情境可选基础、进阶和挑战，均为合成练习。生产环境通过部署配置单独开放。

新部署的 Compose 在未配置机构科室时提供五科入门练习。专科训练按开训版本评分，复合问诊只计实际回答的内容。详见[教学流程复测](docs/evidence/curriculum-revision/README.md)与[问诊、处置评分和师生工作台复测](docs/evidence/teaching-v2/README.md)。

## 本机体验深度问诊

安装锁定依赖后，在项目根目录运行 `python scripts/start_practice.py`，打开 `http://127.0.0.1:8019/`。有讯飞 MaaS 配置时可显式加 `--maas-file KEY.txt`，仅在本机读取。进入病例库 → 训练难度 → 深度情境，开发环境启用全部参考科室后可选 [137 例深度情境](docs/evidence/deep-cases/README.md)。问诊区顶部显示当前配置，每轮回答另标实际来源。已有本机 Nexent 租户时，可执行 `python scripts/start_practice.py --local-nexent` 同时启动练习和 MCP，见[本机登录与练习](docs/deployment.md#本机-nexent-登录与练习)及[真实平台复测](docs/evidence/deep-cases/README.md)。

[运行方式与隔离数据](docs/deployment.md) · [11 项产品改进及验证范围](docs/evidence/product-maturity/README.md)。开发分支的产品扩展与课题固定安装版分别记录。

## 本地复现

在过程分支或 GitHub 主分支安装锁定依赖后，在工程根目录执行。复测数据晚于安装版，单独复算时请使用 633c207 或更新提交：

```console
python scripts/verify_delivery_package.py
python docs/evidence/clinical-closure/recheck.py
python scripts/run_engineering_samples.py
python web/e2e/demo.py
python web/e2e/demo.py --practice-pair
```

浏览器演练需 Node.js、web 依赖和 Chrome 或 Edge。模拟器与真实 Nexent 批次分开记录。[截图与分项证据](docs/evidence/2026-12-16-delivery/README.md)包含五专科运行、时延、错误决策及评分演练的原始入口。

## 文档

| 用途 | 文档 |
|---|---|
| 学生/教师日常操作 | [使用手册](docs/user-guide.md) |
| 新版前端设计与构建 | [设计规范](docs/web-redesign-spec.md)、[web/README](web/README.md) |
| 评测集、测试报告与演示脚本 | [问诊评测](evaluation/README.md)、[测试报告](docs/test-report.md)、[演示视频脚本](docs/demo-video-script.md) |
| 同类软件设计研究 | [设计研究与取舍](docs/software-design-study.md) |
| 查看当前完成项、不足与下一步 | [官方办理](docs/官方要求核对.md)、[产品任务与限制](docs/产品扩展清单.md) |
| 理解架构与约束 | [技术方案](docs/technical-plan.md) |
| 查看三阶段开发记录 | [开发计划](docs/milestones.md) |
| 核对指标与最终交付物 | [验收计划](docs/acceptance-plan.md)、[第一阶段官方要求与证据台账](docs/官方要求核对.md) |
| 查阅病例设定、教学依据与评分例子 | [决策资料](docs/clinical-decision-review.md)、[评分场景](docs/clinical-review-and-evaluation.md) |
| 配置平台、MCP及反馈链 | [Nexent集成](docs/nexent-integration.md)、[配置字段草案](docs/agent-config-draft.md) |
| 运行验证及维护依赖 | [测试说明](docs/testing.md) |
| 核对来源、许可与AI使用 | [第三方资源与AI工具披露](docs/third-party-and-ai-disclosure.md) |
| 查看版本变化 | [更新记录](CHANGELOG.md) |

源码采用 [MIT License](LICENSE)，第三方资源依各自许可。
