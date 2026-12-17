# AI数字病人临床思维训练

课题 1 · 教师布置病例，学生完成问诊、开单、病历书写和诊疗决策。系统按五个环节评分。教师复核训练轨迹、成绩和反馈，学生查看发布结果。

**教学模拟环境，非真实患者，不用于真实诊疗。评分与反馈仅供参考，以带教医师意见为准。**

安装版支持即时模拟报告、分段问诊、教师裁定与有效成绩回读。[本轮问答、五例师生与真实平台记录](https://gitcode.com/kechanghao/AgentsHub/blob/46c7fb7c00b8812da2f916fbbcd637b978b4d6ff/docs/evidence/clinical-closure/README.md)。132 个扩展专科情境仅供合成练习，独立于五例验收范围。

[固定安装源码 637b5ca](https://gitcode.com/kechanghao/AgentsHub/tree/637b5ca26234c0864bbfa922f9dddc49925a6afd) · [部署手册](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/deployment.md) · [使用手册](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/user-guide.md) · [历史演示视频（5 分 17 秒）](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/evidence/2026-12-16-delivery/student-teacher.mp4)

## 导入与运行

| 文件 | 用途 |
| --- | --- |
| `agent.json` | 数字病人。从当轮病例候选中选择事实；服务端校验后保存并显示回答。 |
| `feedback/agent.json` | 封存反馈。按病史采集、检查选择、鉴别诊断、诊断、治疗生成评语；事件和教学依据由服务端校验。 |
| `mcps/mcp-config.example.json` | 项目鉴权 MCP 注册示例。密钥在目标环境中配置。 |
| [IMPORT.md](IMPORT.md) | 模型、MCP、知识库映射和操作步骤。 |
| [CHECKLIST.md](CHECKLIST.md) | 复现实测、指标与评审待办。 |

Nexent 2.8.4。随包病人角色使用 Spark X2.5-1.7B，反馈角色使用 Spark X2.6-4B。目标实例需重新绑定模型、工具和知识库。病人仅接收当轮授权候选，不挂载教学知识库；反馈角色使用九份教学依据。无自定义 Skill 依赖。统一型号和[三档推理](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/evidence/2026-12-16-nexent-effort/README.md)属于独立联调配置。

1. 从[配套开源工程](https://gitcode.com/kechanghao/AgentsHub/tree/637b5ca26234c0864bbfa922f9dddc49925a6afd)检出固定版本 `637b5ca26234c0864bbfa922f9dddc49925a6afd`。使用 Python 3.11 创建虚拟环境，运行 `python -m pip install --require-hashes -r requirements.lock`。前端使用 Node.js 24，在 `web` 目录运行 `npm ci`、`npm run build`。
2. 按 [IMPORT.md](IMPORT.md) 配置隔离数据目录和[账号](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/local-accounts.md)，启动 MCP，导入知识库和两份角色工作副本，核对并发布。产品后端配置 `NEXENT_MODE=nexent`、目标实例角色名、`NEXENT_PATIENT_PROTOCOL=single` 和 `NEXENT_FEEDBACK_PROTOCOL=compact`。
3. 保持 MCP 服务运行。API 使用相同数据目录和可信回合库，在工程根目录运行 `python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000`。核对 `/health` 和首轮工具提交，再完成教师布置、学生封存、教师发布及学生读回。

## 证据与披露

[使用手册](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/user-guide.md) · [部署与账号](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/deployment.md) · [5 分 17 秒模拟器演示](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/evidence/2026-12-16-delivery/student-teacher.mp4) · [AtomGit 工程记录](https://gitcode.com/kechanghao/AgentsHub/tree/topic1/development)

病例和教学轨迹均为合成数据。病例与依据为教学草稿，问答抽检及学生与教师评分对照待完成。项目采用 MIT 许可；模型由服务方提供，仓库不分发模型权重。Codex 用于工程实现、模拟测试与文档整理。依赖、模型与内容来源详见[第三方资源及 AI 使用披露](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/third-party-and-ai-disclosure.md)。

[设计说明](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/technical-plan.md) · [历史截图及原始记录](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/evidence/2026-12-16-delivery/README.md) · [工程报告](https://gitcode.com/kechanghao/AgentsHub/blob/46c7fb7c00b8812da2f916fbbcd637b978b4d6ff/docs/test-report.md)
