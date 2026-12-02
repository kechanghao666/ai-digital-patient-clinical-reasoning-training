# 第三方资源与AI工具披露

2026-12-02 逐项比对 Windows 项目环境和两个锁文件。94 个 Python 版本条目中有 91 个适用于此环境，版本全部匹配，90 个在安装清单中找到许可或声明文件。其余三个版本条目受平台或 Python 版本条件限制。35 个 npm 条目中安装了 10 个，9 个在包根目录找到相应文件，25 个未安装条目均为可选。接续复核 fastmcp-slim 及 Windows 的 esbuild 二进制包随附声明、目标部署平台依赖和拟实际分发的文件。[包名、版本、文件路径和指纹](evidence/2026-12-02-requirement-audit/dependency-notice-inventory.json)

2026-11-28 核对浏览器生产包。构建会把 React、React DOM、Scheduler 三个实际打包的运行时依赖所附 LICENSE 全文写入 [third-party-licenses.txt](../web/dist/assets/third-party-licenses.txt)，与构建工具生成的版权注释一起分发。此项仅覆盖这三个前端包；Python 传递依赖、模型与知识资产仍按各自来源核对。

2026-11-27晚间补核：[依赖元数据清单](evidence/2026-11-27-evening-audit/inventory.json)含94个Python锁定依赖和35个npm锁条目（含不同平台可选包）。React/React DOM 19.2.0为MIT，TypeScript 5.9.3为Apache-2.0，esbuild 0.28.2为MIT，playwright-core 1.65.1为Apache-2.0，按随包元数据记录。部分Python许可元数据未知或未安装，清单不是完整许可兼容性/NOTICE审核。

本项目采用MIT许可。正式交付前须按实际锁定版本、传递依赖及知识资产补齐许可与NOTICE；此文不代表完整许可审计已通过。

| 当前直接依赖 | 用途 | 上游许可标识，最终以版本随附文本为准 |
|---|---|---|
| FastAPI | 业务API | MIT |
| Pydantic | 数据校验 | MIT |
| Uvicorn | 服务启动 | BSD-3-Clause |
| Streamlit | 学生训练与教师病例管理界面 | Apache-2.0 |
| HTTPX | 平台HTTP调用与接口测试 | BSD-3-Clause |
| pytest | 自动测试 | MIT |
| Requests | 前端请求 | Apache-2.0 |
| FastMCP 4.1.6（及其传递依赖 mcp、httpx2、authlib、cryptography 等） | 可信MCP服务 | Apache-2.0为主，传递依赖许可以锁定版本随附文本为准，正式交付前补审 |

参考官方Nexent/AgentsHub规范不等于已复用或集成其全部代码。后续增加模型、MCP、数据或知识资源时记录版本、来源、用途及许可。

前期调研清单中的候选项目不等于实际依赖或已授权资产。复用代码、模型或数据前分别核对许可与署名；许可不明或非商业限制的资产不得直接并入本项目MIT交付物。病例维持自造模拟数据，不导入真实患者病历。

## AI辅助

- OpenAI Codex：用于方案整理、代码与文档辅助生成、工程复核、测试和仓库同步准备；负责人需理解和审核成果。
- 其他开发agent的具体工具、模型和环节尚未全部核实，负责人在正式交付前补齐，不写成“未使用其他工具”。

早期开发记录将部分代码、测试和病例草稿归于“Zed内置智能体，模型Claude Sonnet 5.5”；该工具及模型标识尚未取得可核对记录，须由负责人确认后纳入正式披露，不作为已核实事实。教学依据条目为AI辅助自行概括，仅给出公开指南题名，条款与内容均待医学审核者对照原文。

2026-11-08的规则边界修复、学生与教师界面、反馈及评分复核、知识覆盖提示、回归测试及文档更新由OpenAI Codex辅助完成；本轮未生成真实医学审核或人员评测结果。

AI内容不等于医学审核或真实评测。当前病例为自造模拟夹具，状态draft，没有伪造审核人、日期或专家金标准。

2026-11-11隔离联调实际使用Nexent镜像v2.8.4、qwen-plus和qwen3.7-text-embedding；接口主机为maas.qianwenaiapi.com，实际许可、套餐和额度以账号控制台为准。本轮真实问诊成功后，后续模型调用返回403 / AccessDenied.Unpurchased；不将接通记录等同持续授权或可用性保证。上传的9份教学依据均为工程草稿，未取得医学批准；正式教学资产与授权仍待审核。
