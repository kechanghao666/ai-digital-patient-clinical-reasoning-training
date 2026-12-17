# 从零启动与隔离复现

## 选定运行方式

在下文安装锁定依赖后，任选一种方式。以下预览用开发模式、演示身份和本机回环地址，只供个人体验。默认端口 8019，可传 `--port`。训练和科室配置写入 `local-only/practice-preview`，重启后沿用，首次启动启用参考科室。按 Ctrl+C 停止。不要用预览脚本运行正式考核或连接需要共享其他数据库的外部 MCP。

```powershell
# 无模型配置也可用；启动日志标明问诊、反馈来源
python scripts/start_practice.py
# 或显式指定首行为讯飞 MaaS Key 的本地文件，先检查再启动
python scripts/start_practice.py --maas-file KEY.txt --check
python scripts/start_practice.py --maas-file KEY.txt
```

| NEXENT_MODE | 选择策略 |
|---|---|
| auto（默认） | 有 NEXENT_API_KEY 时走 Nexent；其次看 SPARK_CHAT_API_KEY；均未提供才使用模拟。 |
| spark | 需 SPARK_CHAT_API_KEY，问诊与讲评使用 spark-x2.6-4b、none 档。 |
| nexent | 配置下文租户、两个角色、协议和可信工具。 |
| simulator | 强制模拟，便于离线教学与回归。 |

已有环境变量优先，例如之前显式设置过 simulator，切换时应先设置 `$env:NEXENT_MODE = 'spark'`。指定文件仅在本机预览时为对话与教师工具配置讯飞授权，不会生成 Nexent 租户授权。单独部署教师工具用 `TEACHER_MAAS_PRESET=1` 与 `PHASE2_API_KEY`。不要提交密钥文件。

用 `/health` 的 `role_configuration` 检查当前选择；incomplete 表示缺少角色配置，需补齐后重启。配置检查不发真实请求。问诊和反馈一旦进入真实路径，请求失败会报错，不会悄悄切换模拟。可原样重试，先确认封存记录和回执。核对方式见[产品实测](evidence/product-maturity/README.md)。

Compose 由宿主环境注入上述变量，`docker compose up -d --build clinical` 在本机 8180 提供应用，正式模式使用独立账号；按下文配置账号、科室与练习开放范围。Nexent 路线另设 `MCP_SERVICE_TOKEN`，执行 `docker compose --profile nexent up -d --build` 启动共享数据卷的工具服务。工具端口仅映射本机 8765，租户须能访问配置的工具地址。更改变量后重新执行 up。用 `docker compose ps` 核对服务，保留 clinical-data 卷。升级与回退按下文停写、恢复和对账步骤操作。

## 历史复建与基础安装

**2026-12-15 [隔离复建记录](evidence/2026-12-15-submission/README.md)**　应用 5dba544，使用新 Python 环境和独立应用库，复用已配置的 Nexent 租户。

运维人员可用 `python scripts/turn_stats.py --db <集成库> --max-cancelled 0 --max-tool-failure-rate 0 --max-p95-ms 55000` 做一次只读检查。三个上限均可单独设置，示例数值供演练。可按病例和 UTC 日期筛选。退出码 3 表示超过上限，4 表示没有足够观测且未发现超限，1 表示读库失败，2 表示参数错误。JSON 的 checks 逐项列明。取消回合包含工具调用前中断，工具失败率仅统计已记录调用，P95 仅统计有完成时间的回合。

Nexent 的 `NEXENT_FIRST_EVENT_TIMEOUT_S` 默认 20 秒，限制从请求开始到首个可解析事件的时间。后续流式读取使用 `NEXENT_TOTAL_TIMEOUT_S` 所限定的剩余时间，默认总预算 55 秒，包含结束请求的预留时间。首事件可能只有控制信息。学生看到首个有效正文的五秒指标仍按浏览器计时。

需要中文转写与患者朗读时，在基础依赖安装完成后按[语音模块安装与验证](voice.md)配置。

本指南面向单 API 进程、本机教学演练。主界面是 React，FastAPI 同源托管 `web/dist/`；`frontend/` 是兼容的旧 Streamlit 前端，不是当前主界面的启动入口。项目提供[独立账号与角色权限](local-accounts.md)。真实 Nexent 联调与本地模拟分别验收。

## 复建并核验师生流程

请保留仓库内的 `docs/evidence/comprehensive-review-20261127/SIM-01-trace.json` 至 `SIM-05-trace.json`。同机独立复建在 2026 年 12 月 14 日以 Python 3.11、锁文件、独立前端目录和 Edge 跑通五例。安装 Node 开发依赖并完成构建后，在根目录执行 `python web/e2e/demo.py local-only/fresh-005 --case CASE-005`，其他病例可用 CASE-001 到 CASE-004 和各自的新输出目录。脚本创建隔离的本地账号、合成班级和模拟器。以进程退出码、isolation.json 内的 browser_exit_code 及 run.json 各步骤为准。参见[五例复建明细](evidence/2026-12-14-final/rebuild.json)。

## 安装

使用 Python 3.11，并在仓库根目录通过锁文件安装后端依赖。Windows PowerShell：

```powershell
py -3.11 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.lock
& .\.venv\Scripts\python.exe -m pytest -q
```

Linux/macOS 使用 `python3.11 -m venv .venv`，后续解释器路径为 `.venv/bin/python`。部署时若 `web/dist/` 已随仓库提供，运行 API 不需要 Node.js 或单独启动前端服务器。仅在验证/重建前端产物时，需 Node.js 18+ 并在 `web/` 执行：

```powershell
Push-Location web
npm ci --no-audit --no-fund
npm run typecheck
npm run build
Pop-Location
```

重新构建后检查 `web/dist/` 与源码一致；不要提交 `node_modules/`。可选的十二组工程样本脚本会写入 `local-only/engineering-samples/时间戳/`，必须在隔离克隆中运行并先确认输出目录不存在；其病例、评分和反馈是未经医学审核的工程模拟，不能作为临床或正式验收证据。

## 本机合成演练

下例是**开发环境的隔离演练**，不是生产部署命令。先确认两个临时目录不存在；不要改用现存工作目录、`backend/data` 或用户数据库。`APP_ENV=development` 会让未发布草稿可用于开发测试；本机账号认证仍由 `APP_AUTH_MODE=local` 强制执行，不使用 demo 自填身份。示例仅启用与随仓库合成 STEMI 草稿对应的参考目录项，不代表任何学校的实际科室清单：

```powershell
$env:APP_ENV = 'development'
$env:APP_AUTH_MODE = 'local'
$env:NEXENT_MODE = 'simulator'
$env:APP_DATA_DIR = Join-Path $env:TEMP 'ai-digital-patient-local\data'
$env:INTEGRATION_DB_PATH = Join-Path $env:TEMP 'ai-digital-patient-runtime\integration.db'

# 仅为本地合成演练启用；真实部署须以院校确认清单为准
& .\.venv\Scripts\python.exe scripts\configure_department_catalog.py `
  --enabled-departments 03 --enabled-subspecialties 03.04
& .\.venv\Scripts\python.exe scripts\manage_accounts.py create student01 --role student --name '合成学生一'
& .\.venv\Scripts\python.exe scripts\manage_accounts.py create teacher01 --role teacher --name '合成教师一'

& .\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

`manage_accounts.py` 会交互式提示输入密码，不把密码放在命令行。浏览器打开 `http://127.0.0.1:8000/` 使用 React 主界面；健康地址为 `/health`，并可检查 `/api/auth/config` 为 `local`。`/health` 的 `status=ok` 只证明进程存活；`patient_adapter=simulator` 表示问诊使用本地模拟器、没有请求真实模型。不要为方便改成 demo 模式或把开发模式暴露到公网。

## 数据目录与备份

当前 React 主界面与 FastAPI 同源，不需要 `FRONTEND_API_URL`。仅兼容的旧 Streamlit 前端 `frontend/app.py` 使用此变量预设 API 地址；运行旧前端且 API 端口不是 8000 时，可在启动 Streamlit 的终端设置 `$env:FRONTEND_API_URL = 'http://127.0.0.1:8005'`，也可在页面“连接设置”修改。不要把模型密钥放入此地址。

`APP_DATA_DIR`包含`app.db`和`teacher_cases/`，默认集成记录在同目录`integration.db`。不设置时兼容原目录`backend/data`。相对路径始终从仓库根目录解析。显式`INTEGRATION_DB_PATH`优先于默认路径，API与MCP必须指向同一业务目录和同一集成库；知识目录亦须一致。

真实平台启动前可运行只读配置预检。它只输出配置是否存在或格式有效，不显示密钥、不创建目录或数据库，也不调用模型；可选 `/health` 检查单独读取运行服务状态。请在与 API/MCP 相同的受保护进程环境中运行，shell 环境和已运行服务的配置可能不同。HTTP 200 或 `/health` 显示 Nexent 只证明运行路径配置为该模式，不代替模型工具调用、学生训练和反馈落库实测。

```powershell
# 在受保护的 production 服务环境中执行；不会修改任何数据。
& .\.venv\Scripts\python.exe scripts\deployment_preflight.py

# 开发环境配置演练显式放宽 APP_ENV 检查，并独立读取 health。
& .\.venv\Scripts\python.exe scripts\deployment_preflight.py `
  --allow-development `
  --health-url http://127.0.0.1:8000/health
```

可选检索/OCR 服务须完整填写端点、凭据及型号，或全部留空；推理档 ID（如设置）须为不重复的正整数。工具不会读取 `.env` 文件，仅读取调用进程已提供的环境变量。开发演练要显式设置 `APP_AUTH_MODE=local`。推理档按整数比较，`01` 与 `1` 算重复。数据目录内部只支持默认文件名 `integration.db`，也可使用目录外的独立文件。知识目录应含 `teaching_basis/manifest.json`。退出码 1 表示存在错误，选配服务配置不全另列为 warning。

升级后新开考核会记录实际选中的病人角色。单次问诊优先使用 `NEXENT_PATIENT_AGENT_SINGLE`，未设置时使用通用角色。新考核首次生成反馈时，系统核对开训时的运行模式、反馈角色、协议及默认推理档和编号。配置变化返回 409 时，先按开训记录恢复服务配置，再重试原训练。已有反馈仍能回读。历史快照没有考核模式时，保留旧反馈行为，不从今天的配置补写历史数据。

环境变量在进程启动时生效，修改后须重启对应服务。示例`.env`不会自动加载。更换`APP_DATA_DIR`只是使用另一个目录，不会迁移、清空或覆盖旧训练。保留旧目录及原封存记录。当前备份工具只支持所有写入者停止后的离线备份；虽逐库使用 SQLite backup API，但**不提供或声称在线热备份**，也不能用简单文件复制代替。操作步骤和边界见下文。不要直接把旧格式数据库改名覆盖当前库。

测试启动时自动选择临时存储，样本复跑每组也使用独立数据库。真实平台演练仍应显式配置专用`APP_DATA_DIR`，不以测试隔离代替部署隔离。

## 生产环境开放合成自由练习

保持 `APP_ENV=production`、`APP_AUTH_MODE=local`。API 通过 `APP_SYNTHETIC_PRACTICE` 控制练习：

- `starter`（Compose 默认）：没有自定义科室配置时提供 03.02、04.05、05.03、07.04、12.01 五科示范练习。保存机构科室目录后退出示范模式，即使目录为空也不会自动填充。
- `0`（直接运行 Python 且未设置变量时的行为）：只开放符合发布和科室条件的内容。
- `1`：按已启用的科室开放合成练习。合成病例可以布置普通练习，不可用作生产考核。

Compose 在项目目录设置变量后运行 `docker compose up -d --build clinical`，保留原数据卷。用教师身份布置普通练习，切换考核应看不到示范病例。已有训练继续使用开训时的量表。

先按下文启用科室，使用学生账号登录病例库。示例：启用 04 和 04.05 后，SIM-0405 可选择基础或进阶。合成练习仍为草稿，不因此获准布置考试；教师自建草稿不进入此入口。若列表为空，检查账号、实际服务环境、科室配置和停训记录。关闭开关并重启后停止开放新的合成练习，不删除既有训练。

## 科室参考目录启用（部署管理员）

病例科室编码使用仓库内受控的《医疗机构诊疗科目名录》参考子集：34 个一级项、120 个有明确目录编码的命名二级项。重庆市卫生健康委 2024 年答复另报 34/143；当前口径为 **138 个编码已核对，另 5 个候选项的统计归属待核**（138 + 5 = 143 只是算术相等，官方逐项确认未完成），因此本子集不称完整国家目录。范围、来源、原文位置与排除理由见[科室目录来源与范围](科室目录来源与范围.md)。目录也不代表院校实际建制。生产数据目录缺少 `department-catalog.json` 时默认不启用目录项，因此学生病例列表为空、不能新建训练；先由部署管理员核对本校实际开设范围，再配置启用项。教师账号不能修改这份部署配置。

```powershell
# 查看当前状态；只读配置文件，不读取业务数据库
& .\.venv\Scripts\python.exe scripts\configure_department_catalog.py --show

# 示例：按本校确认结果完整替换启用项（不是推荐的通用医院建制）
& .\.venv\Scripts\python.exe scripts\configure_department_catalog.py `
  --enabled-departments 03,04 `
  --enabled-subspecialties 03.01,03.03,03.04,03.07,04.01

# 恢复上一份有效配置
& .\.venv\Scripts\python.exe scripts\configure_department_catalog.py --restore-previous
```

配置写入 `APP_DATA_DIR/department-catalog.json`，每次替换前保留 `.previous`；部署前应备份数据目录并由管理员核对操作者与启用范围。验证：运行 `--show`，检查教师病例表单选项与学生病例筛选；停用项应阻止新布置和新开训，但不得删除既有训练、事件或封存评分，已开始训练仍可继续。科室启用不等于病例医学审核或发布。

2026-11-25 M1 合成页面验收复跑：在 `962d318` 基线的未提交工作树运行更新后的浏览器探针，Windows 10.0.26300、Python 3.11.18、Node v24.18.0、Edge 158.0.4370.33；`APP_ENV=development`、`APP_AUTH_MODE=local`、`NEXENT_MODE=simulator`，临时启用 3 个 L1/8 个 L2。5/5 检查通过：教师页面暂选无病例 `05/05.01` 且未保存，学生页未显示空 `05`，`03/03.04` 筛选 1 行，开发模式未筛选前仍有 5 行，无脚本错误。证据为[复跑脱敏摘要](evidence/2026-11-25-department-catalog-browser-final.json)，旧摘要保留未覆盖；本次临时数据已清理。开发模式的 5 行是随仓库草稿，不是生产已发布数或本校配置。生产式模拟审核、错父级拒绝、发布后 1 个合成版本可训、停用后不可新训且封存记录保留由 `tests/test_department_catalog.py` 覆盖；模拟审核不是真实医学审核。

## 真实Nexent配置

单次工具协议（`NEXENT_PATIENT_PROTOCOL=single`）的默认、关闭推理和低档问诊共用单轮预算 `NEXENT_PATIENT_TIMEOUT_S`（默认 15 秒，正有限数），同时受全局 `NEXENT_TOTAL_TIMEOUT_S` 限制；高档、双工具和反馈沿用全局预算。等待期间只认可信工具提交。超时后检查平台回滚、工具提交及保存状态；未收到有效答案时原样重试，已显示答案而同步失败时只刷新。不要将请求截止时间当作回答速度达标证明。

1. 在目标Nexent实例配置可用模型，实际调用验证，不能只凭模型列表显示available。目标实例模型/工具资源ID须重新绑定。
2. 从受保护的服务配置加载`NEXENT_BASE_URL`、`NEXENT_API_KEY`、`NEXENT_PATIENT_AGENT`、`NEXENT_FEEDBACK_AGENT`和`MCP_SERVICE_TOKEN`；不得放入源码或截图。
3. API与MCP使用相同`APP_DATA_DIR`、`INTEGRATION_DB_PATH`及`KNOWLEDGE_DIR`。MCP令牌至少16字符，配置详见[字段清单](agent-config-draft.md)和[Nexent集成](nexent-integration.md)。
4. 在已设置上述环境的终端执行`python -m app.mcp_server`，工作目录为`backend`；默认监听127.0.0.1:8765。平台容器需使用可达地址和Bearer鉴权，按现有部署的端口转发方式验证工具可达。
5. 导入平台导出的病人与反馈配置，重新扫描工具并发布。本交付包设置 `NEXENT_PATIENT_PROTOCOL=single`，病人仅绑定 `submit_fact_selection`；设置 `NEXENT_FEEDBACK_PROTOCOL=compact`，反馈绑定 `get_sealed_review`、`search_teaching_basis`、`submit_feedback` 和内置知识库检索。注册服务扫描出的五个工具不等于每个角色的启用范围。旧版双工具病人及 review_tool 流程请按对应版本单独配置。
6. 设置`NEXENT_MODE=nexent`并重启API。执行[中期演示](stemi-demo.md)及五科场景，检查可信工具、事件、重复请求和首个有效回答时间。平台健康探测、HTTP 200或一个成功问题不能证明完整验收。

此前已验证隔离目录下API与MCP共享数据及十二组模拟闭环，真实五科各一次问诊成功。独立账号的启用、开通及撤销见[账号指南](local-accounts.md)。现场按[验收步骤](acceptance-plan.md)随机演示。

## 病例审计和恢复边界（2026-11-25 补充）

病例教师资产目录现在还包含 `case-audit.jsonl`：记录草稿保存、结构校验、送审、撤回、发布等病例生命周期动作的操作者 ID、时间、状态、科室及来源编号；停止新训练记录来自集成数据库并在教师时间线合并显示。审计不写入病例事实正文或患者问答。复制来源保存在病例版本字段中，修订时来源保持不变。

- 备份教师病例时必须将 `teacher_cases/` 内的病例 JSON 与 `case-audit.jsonl` 作为同一批次保留；同时备份 `department-catalog.json` 及其 `.previous`。当前可复现方式见下文离线白名单工具；旧说明中的“在线 backup”不代表已实现或验证热备份。
- 当前病例审计不是防篡改日志，不覆盖一般敏感数据访问；功能启用前的历史操作不会回填。账号管理、资质登记/启停及导出生成已有各自审计，随账号库备份。新发布版本绑定当前教师账号与已登记外部核验的有效资质，旧审核人声明不回填。外部医学资质与病例审核仍由真人负责，操作见[账号指南](local-accounts.md)。不得只凭日志声称全站审计或已完成医学审核。
- 审计追加失败时应用会尝试回滚本次病例文件及 JSONL 尾部；若回滚本身失败会返回需停止操作并从备份恢复的错误。本轮已在同机临时干净克隆中按下文验证合成数据恢复；这不证明真实业务或生产数据可恢复。不可在现有业务目录注入故障或执行覆盖式恢复。
- **历史计划（编写时尚未执行）**：停掉隔离 API → 在新目录恢复 → 核对教师病例、来源、审计、科室配置、训练事件和封存评分。后续实际合成数据演练已完成，记录见下文及证据 JSON；它不等于生产恢复演练。禁止将备份直接覆盖现有目录；有差异时保留两份并先调查。
- 本章的生产部署与恢复操作供运维使用。课题验收按[官方要求](官方要求核对.md)在干净环境一次部署成功。

## 离线白名单备份与隔离恢复（2026-11-25）

`backend/app/backup_restore.py` 与 `scripts/backup_restore.py` 提供标准库实现的离线快照和新目录恢复。CLI 只读取命令行传入的目录路径，不加载 `.env`、进程模型密钥或其他应用设置。必须明确指定当前实际的 `APP_DATA_DIR`；若运行实例设置了自定义 `INTEGRATION_DB_PATH`，备份时也必须显式传入，否则工具会在缺少默认 `integration.db` 时拒绝，而不会猜路径。

```powershell
# 示例路径须替换为经核对的服务路径；所有 API、MCP 和其他写入者必须先停止。
$DataDir = 'D:\clinic-app\data'
$BackupDir = 'E:\restricted-backups\snapshot-2026-11-25'
& .\.venv\Scripts\python.exe scripts\backup_restore.py backup `
  --data-dir $DataDir `
  --destination $BackupDir `
  --confirm-services-stopped

# 如果服务使用自定义集成库，在备份命令中加：--integration-db 'D:\clinic-runtime\integration.db'

# 独立核验已完成的快照，24 小时仅为示例。省略 --max-age-hours 时不限制时长。
& .\.venv\Scripts\python.exe scripts\backup_restore.py verify --source $BackupDir --max-age-hours 24
if ($LASTEXITCODE -ne 0) { throw '备份完整性、时间或读取异常，请检查备份和系统时钟' }

# 恢复只接受从未存在过的新目录；即使目标为空也拒绝覆盖。
$RestoreDir = 'D:\clinic-app\restore-2026-11-25'
& .\.venv\Scripts\python.exe scripts\backup_restore.py restore `
  --source $BackupDir `
  --target-data-dir $RestoreDir `
  --confirm-services-stopped

# 恢复后的集成库被集中放在 $RestoreDir\integration.db，启动服务时两项都须指向新目录。
$env:APP_DATA_DIR = $RestoreDir
$env:INTEGRATION_DB_PATH = Join-Path $RestoreDir 'integration.db'
```

备份包含 `app.db`、存在时的 `accounts.db`、配置的集成 SQLite 库、`teacher_cases/` 下格式有效的病例版本 JSON 与 `case-audit.jsonl`，以及存在且有效的 `department-catalog.json` 和 `.previous`。外置 `INTEGRATION_DB_PATH` 在备份中记为 `integration.db`，恢复时统一落到新数据目录下。未知数据目录项（包括上传目录、临时文件、任意密钥/配置文件）不进入快照，工具会**拒绝整个备份并报告未允许项目**；不要为通过备份而删掉未知源文件，先人工鉴别和另行保护。

SQLite backup API 对每个库分别产生可校验快照，完成 `PRAGMA integrity_check`；一致的跨库/病例文件时点依赖于备份前停止 API、MCP 和所有写入者。此实现不支持在线并发写入时点的一致性，也未验证热备份。恢复先校验清单 SHA-256、SQLite 完整性、病例 JSON/审计 JSONL/科室配置，再在目标父目录建立临时 staging 并发布为新目录；损坏、失败或已存在目标时不会合并或覆盖现存数据。专项还通过暂存复制故障注入验证受控报错、清理 staging 且不发布目标。恢复会清空副本 `accounts.db` 中的 `login_sessions`，避免在其他位置签发的有效 bearer 会话因还原而复活；账号、密码哈希和其他业务记录保留。

备份未加密、未签名；SHA-256 仅检测与清单不符的损坏，不证明来源真实性。文件白名单不包含模型密钥文件或上传图片，但备份含训练记录、病例草稿/审计，以及账号密码哈希和令牌哈希，按敏感数据保护。POSIX 文件模式会收紧到目录 `0700`/文件 `0600`；Windows 依赖备份父目录继承的 NTFS ACL，本轮未审计该 ACL。须将备份放在受控目录并由运维另行设置访问控制/静态加密。该工具不自动制定保留期限或轮转/删除备份；部署方须按院校的数据保留与隐私政策确定保留代数、保管位置和到期处置，不应在新备份及恢复校验完成前删除唯一可用副本。恢复前后仅在本机自动临时目录用合成训练、评分、病例来源、审计和科室当前/上一版配置复验（见[专项测试](../tests/test_data_backup_restore.py)）；未用现有业务目录、`backend/data`、真实数据库或病例原件，也未验证异机/生产恢复。

## 2026-11-25：干净克隆部署与隔离恢复演练

在 Windows 11（10.0.26300 x86_64）新建临时干净克隆，基线提交 `513073e125e4ef1f5f0acc979c043827a6dd2f8e`；Python 3.11.18、Node v24.18.0、npm 11.16.0。Python 使用锁文件 `pip install --require-hashes -r requirements.lock` 并通过 `pip check`；前端在 `web/` 执行 `npm ci --no-audit --no-fund`、`npm run typecheck`、`npm run build`，均成功，构建产物与提交内容一致。Node 仅用于本次前端重建验证；服务以本地模拟器和 `local` 认证在 loopback 启动，健康检查、React 页面和认证配置检查通过。

浏览器合成师生流程 13/13；包含学生登录、病例入口、问诊、检查、封存评分和教师复核。合成教师另从 `STEMI-001@3` 复制合成草稿，保留来源并只产生 `draft_saved` 审计；未送医学审核或发布。停止 API、MCP 与所有写入者后，按上文 CLI 备份至新目录并恢复至另一个从未存在的目录。清单 7 项；恢复前后训练事件、封存评分、集成库、教师病例版本/来源/审计、科室当前/上一版配置一致；旧登录会话清零，旧 bearer 得到 401，新合成教师登录得到 200。缺少停机确认、损坏快照、非空目标均受控拒绝且不覆盖目标；专项测试另覆盖 staging 故障及未知上传目录拒绝。

本轮实际记录、命令摘要及边界见[演练证据](evidence/2026-11-25-clean-copy-deployment.json)，专项和全量测试见[测试报告](test-report.md)。演练只在同一台 Windows 主机的临时克隆和合成数据上完成，不是异机部署、生产部署/恢复或在线热备份证明。未验证 Windows ACL、静态加密、异地保管、监控告警、RPO/RTO、保留轮转，也未运行真实模型或临床评审。

## 机构管理、升级与故障恢复

用与服务相同的启动环境执行下列命令。一个实例对应一个机构目录，同时核对 APP_DATA_DIR、INTEGRATION_DB_PATH、病例目录和端口。不同机构不得共用可写文件。运行管理台需要 Python 自带的 Tk 和桌面环境，无图形界面时继续使用原命令行工具。

~~~powershell
python scripts/operations_console.py --check
python scripts/operations_console.py --smoke
python scripts/operations_console.py
python scripts/watch_training.py local-only/health.jsonl --port 8000 --live --northbound --interval 30 --samples 0
~~~

先确认 local-only 目录存在。默认监测仅查本机健康接口，--live 另查 single/compact 协议。--northbound 需要本机 Docker 读取权限，仅检查 nexent-northbound 最近两倍采样间隔（至少 60 秒、最多 2000 行）的会话上限报错，不保留日志正文，不把多条消息当多个失败。日志不可用会报告 unknown；没有匹配也不代表模型端到端成功。0 表示持续到 Ctrl+C。每条记录含时间、HTTP 状态或错误类型和建议。账号页按当前机构账号名启停；停用同步结束该账号登录。留存操作仅删除已过期登录及到期尝试计数，审计同事务写入。教学记录和成绩不随登录清理。目录 JSON 中 organization 可按编码填写 name、aliases 和二级科目的 parent；启用二级时参考上级和映射上级都必须启用。教师从系统设置选班进入成绩快照预演教学方案。

本机运维台使用一机构一实例。打开前及操作前检查数据库、科室配置在本机构目录内且路径互不重复；共享硬链接和目录外的集成库会被拒绝。服务允许单独指定集成库，若部署在外部路径，请继续使用明确指定库路径的命令行工具。切换机构要关闭旧窗口并按对应实例的环境重新启动。数据留存页分别填写训练、可信回合、成绩快照的天数（各 1–3650），预览只显示计数，先写访问审计。教学数据无预设清除期限。

问诊 502 排查：若平台已有最终文本但记录为 nexent_submission_missing，检查同一回合的工具计数与 rollback。single 协议仅在出现回滚、无工具记录、回合仍开放且时限充足时按原编号恢复一次；nexent_empty_selection_retry 记录首次耗时，selection_retry_ms 标出恢复。若仍失败，请用原问题和请求编号重试。已提交的回答按原记录回读。不同于启动时的工作目录错误，此路径不接受模型正文作为患者答案。

模型编号由本机运维台「模型配置与用量」导出为教学数据目录外的新 .env 文件，只导出非空的共用默认和关闭、低、高档四个正整数编号。用原 API 启动命令附加 --env-file <路径>，已有同名进程变量优先；留空不会撤销已有绑定。在同一部署环境核对有效值，重启后复测问诊、反馈和考核冻结。回退时去掉 --env-file 并恢复原环境。模型选择文件与租户授权、真实回执分开核对。

若问诊集中出现 502、上游 500 且未收到首事件，查看 Northbound 是否报告 Conversation history limit reached，核对磁盘和实际会话需求。单独调整该服务 MAX_CONVERSATIONS_PER_USER，使用原 Compose 项目、相同镜像、挂载和环境文件。先核对 config --hash nexent-northbound 与运行配置相符，再仅改目标数值，执行 config --quiet、up -d --no-deps --pull never --no-build nexent-northbound。复核容器实际值、/nb/v1/health、真实问诊及封存反馈；回退时先确认使用量低于旧值。不得删除既有会话来通过测试。

| 存取方 | 数据与兼容约束 |
|---|---|
| 身份、教学组织、预算与审计 | accounts.db；由账号、教学管理和预算模块读写。清理失败时登录与审计一起回滚。 |
| 训练与评分 | app.db；由 SessionRepository 保存事件、病例版本、封存点及原始评分；任务关系由 accounts.db 的 assignment_sessions 关联。已开训按原版本回读。 |
| 平台与复核 | integration.db 可单独指定；可信回合、反馈、异议与裁定由各自存储管理，分开保存封存原分与裁定版本。 |
| 病例与组织 | teacher_cases 和 department-catalog.json；新版本另存，院内名称不覆盖病例原始编码。 |
| 浏览器 | 本机偏好、活动用时、预演按账号保存。未保存病历仅限同标签页、同账号、同训练恢复，关闭标签可能丢失。 |

升级前停写并按上文备份、校验，在独立目录恢复。运行 python scripts/verify_release_restore.py local-only/check-upgrade --baseline 4af8abd 可在新目录复现合成双向演练。比对班级、任务、封存成绩、未完成训练和复核版本。升级失败时先停写，保留新写入的数据，核对旧程序能否读取新副本后再切换；不以旧快照覆盖后来提交的记录。该演练不代表不同数据库具备跨库原子性。

问诊出现 502 时先核对服务端 patient_selection_failed 的 kind 和上游 HTTP。auth/403 应核实角色和租户模型授权，切回获准的角色默认配置后复测。504 查超时阶段；网络中断先回读训练，未确认时用原请求标识重试。平台首事件时间不等于可见正文，也不等于模型纯推理时间。服务端 patient_timing 分列平台总耗时、首事件、可信完成和本地持久化。平台 HTTP 200 后的流内错误需核对 turn_boundaries 与 turn_calls。若仅工作目录初始化失败，single 问诊及 compact 反馈在首秒内、无模型或工具事件、未可信提交时可复用原回合与总时限重试一次。反馈另查回合仍开放且无工具调用；workspace_retry_ms 非空须单列为恢复。

## 四类模型联调前检查

讯飞教师服务预设：在后端进程中设置 TEACHER_MAAS_PRESET=1，由运行环境注入 PHASE2_API_KEY，重启教学后端。仅对[预设](../backend/app/integration/selected_models.py)中的讯飞地址和对应型号补充共享凭据，服务专用凭据优先。改用其他地址或型号时单独配置该服务。移除预设并重启可恢复原配置。预设不更改 Nexent 租户或对话角色。

教师联调使用合成数据，会产生真实调用。安装测试依赖、Edge 和 web 依赖后在项目根目录运行以下命令，每次选择新的输出文件。浏览器脚本启动临时后端，问诊用模拟器；真实四类接口联合结果另见[记录](evidence/2026-12-16-four-models/README.md)。

    python scripts/check_ocr_repeatability.py local-only/checklist-run.jsonl
    python scripts/teacher_live_acceptance.py local-only/teacher-run.json
    node web/e2e/teacher-panel.mjs --live-teacher

在已加载教学服务环境变量的终端执行：

    python scripts/deployment_preflight.py --selected-models --health-url http://127.0.0.1:8000/health

端口按实际实例替换。M03 检查双角色共用编号，M10 检查三档的独立编号或发布角色对，M13 检查三项教师服务地址、授权字段和选定型号。此开关只用于完整联调；仅支持部分档位的租户仍可按普通部署运行。浏览器登录不会自动配置教学服务。通过后仍需核对平台实际型号、双用户请求及师生页面结果。

### 三档回执适配

可选的本机联调路径见[三档实测](evidence/2026-12-16-nexent-effort/README.md)。仅用于本项目文本智能体。适配进程单独设置 PHASE2_API_KEY、SPARK_BRIDGE_KEY（独立随机值，至少 32 字符）、SPARK_BRIDGE_RECEIPTS（本机可写、父目录已存在的私有 JSONL 文件）。项目根目录执行：

```powershell
.venv/Scripts/python.exe -m uvicorn app.spark_bridge:create_app --factory --app-dir backend --host 127.0.0.1 --port 8776 --no-access-log
```

在 Nexent 新增 OpenAI 兼容模型，名称 spark-x2.6-4b，Docker Desktop 本机地址 http://host.docker.internal:8776/v1，密钥仅用 SPARK_BRIDGE_KEY。健康检查通过后，用病人 single、反馈 compact 的副本各发布三档，每个角色在该模型的 extra_params.__custom__.reasoning_effort 指定 none、low 或 high。该适配只向固定讯飞 Responses 地址发送请求；需要完成状态、型号及档位一致。低、高档紧凑反馈中模型选复练环节，程序按封存证据生成五项评语，再由可信工具提交。关闭档保留原模式。

本机已发布名称按 clinical_patient_low_1216、clinical_feedback_low_1216 命名，将 low 换为 none、high 即其余四个。按下述方式注入教学后端，确保其 APP_DATA_DIR、INTEGRATION_DB_PATH 与 MCP 一致。重启需先启适配和 MCP，再启教学后端；恢复旧角色时先撤去六个角色变量再重启后端，确认没有在用的冻结考核后再停适配。

**按发布角色切换推理档位**：Nexent 2.8.4 北向运行接口可选模型编号，但没有逐请求的推理强度字段。若使用智能体独立参数，在租户内为同型号、同工具和相同协议的病人及反馈角色分别设好对应档位，发布并核对供应商实际参数。以低档为例，仅设置 `NEXENT_SPARK_LOW_PATIENT_AGENT` 和 `NEXENT_SPARK_LOW_FEEDBACK_AGENT` 为该档的两个已发布名称，不再填 `NEXENT_SPARK_LOW_ID`。关闭及高档将 LOW 换成 NONE 和 HIGH。不同档位不要复用名称。未配置的档位不展示；未填共用编号且配置了 NONE 时，默认和新考核使用 NONE 对应角色。考核期间保持角色版本不变。移除相应变量并重启可恢复原策略。

配置预检只验证映射结构，不联网。M03_shared 仅核查显式编号，若由角色自身绑定则须另查发布记录。两个用户分别选择低、高档并发问诊，对照 turn_id、请求角色和平台出站记录，另用新封存训练在教师端首次生成反馈。requested_agent 和 requested_effort 表示发出的请求，不等于供应商已执行。

### 专科病例双智能体隔离复验

内置专科练习及深度情境按应用版本加载。更新 `specialty_cases.tsv`、`deep_histories.tsv` 或相关规则后，同步重启 API 和 MCP 进程；不要只更新一端。教师病例文件在工具绑定回合时重新读取。

本机自动复验（在已配置服务环境的项目根目录执行）：

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/check_specialty_rounds.py --local-live
```

该命令使用本机 5013 端口，优先使用进程环境中的角色，没有时从下方示例角色文件补齐。每批单独启动临时 MCP，默认使用 streamable-http；平台登记 SSE 时设置 MCP_TRANSPORT=sse。先跑 SIM-0405 基础版，验证 12 次问诊和 1 次反馈真实回执，再分别运行基础、进阶和深度情境三批，每批 137 例（5 个核心病例在进阶批沿用基础版本）。任一批失败即停止，结果写入 local-only/specialty-live- 开头的独立目录。预检缺授权时不创建结果目录。仅做离线单例自检可用 `python scripts/check_specialty_rounds.py 新文件.json --smoke`，该结果不计入真实回执。

### 本机 Nexent 登录与练习

使用隔离师生账号复验五例三轮时，先停止占用 8765 的预览实例，再运行
`python scripts/rehearse_o9_accounts.py --tenant-login "本机安装记录路径" --out local-only/o9-new`。
仅适用于已发布相应角色、已注册本机 MCP 的测试租户。每批使用不存在的输出目录；保留首次运行记录，核对 summary.json 的完成数、独立会话、方向一致性及 runs.jsonl 中的封存事件与教师原稿。执行结束后恢复预览。省略两个参数仅执行离线账号演练。两种模式均使用合成教学身份，不替代真人独立评分。

已安装 v2.8.4 且已发布两个角色时，可直接复用现有租户。在 Docker Desktop 中启动 Nexent，打开 `http://127.0.0.1:3000`，选择登录。用安装记录中的租户管理员邮箱和密码登录已有租户，进入智能体列表核对发布状态。医院训练页面使用独立的演示身份。项目的问诊需要后端签发当轮工具授权，直接在智能体调试窗提问无法代替训练。

在项目根目录执行以下命令，按提示输入邮箱和密码。默认使用本机 `local-only/shared-1216-run/shared-roles.env`，也可用 `--roles-file` 指定自己的角色配置。角色文件只需 NEXENT_PATIENT_AGENT_SINGLE、NEXENT_FEEDBACK_AGENT、NEXENT_PATIENT_PROTOCOL=single 和 NEXENT_FEEDBACK_PROTOCOL=compact。

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/start_practice.py --local-nexent
```

可选 `--tenant-login` 指向项目外已有的 UTF-8 安装记录，取“租户管理员：”和“租户管理员密码：”两行。脚本只通过回环地址正常登录，不写出授权，不新建或重置 API 密钥。它从本人可复制的个人 API 配置和可编辑的 digital_patient_trusted 的自定义 Authorization 头取得服务配置。要求 MCP 已启用，地址为 `http://host.docker.internal:8765/mcp`，北向服务为本机 5013。仅需预检可加 `--check`，预检不代表模型请求成功。其他部署方式请使用下方服务环境变量。

打开 `http://127.0.0.1:8019/`，输入演示身份 → 病例库 → 深度情境 → 进入病例 → 发送问句。检查回答下方的“Nexent 选取事实”；提交并评分后选择生成反馈，教师复核前隐藏内容。练习库保存在 local-only/nexent-preview，与普通预览分开。Ctrl+C 停止练习和配套 MCP。与批量联调共用 8765，不能同时启动。批量联调默认串行，`--workers` 可指定 1 至 4 个独立会话并发，失败样本可用 `--live --start-mcp --challenge --breadth --retry-breadth 首轮完整报告路径` 在新输出文件中重新验证，需提供原服务环境与角色配置。

本机 Nexent v2.8.4 的两个授权入口：

- NEXENT_API_KEY：测试租户「个人信息 → 生成 API 密钥」返回的 Access Key。不是讯飞模型 Key。
- MCP_SERVICE_TOKEN：「MCP 仓库 → 我的 MCP → 对应数字病人服务 → 编辑」中登记的 Authorization Token 或自定义请求头 Authorization 中 Bearer 后面的值。本机安装使用自定义请求头。需与服务端配置一致；不要擅自更换共享服务的令牌。

由测试租户管理员将两项注入运行脚本的进程环境。若已有历史角色文件，但脚本仍报告缺少这两项，说明只加载了角色与协议；不用重新配置模型。不能用历史接口快照、浏览器会话或日志代替服务授权。联调是否完成以真实回执为准。

在项目根目录运行，使用已配置的测试租户。首次先确认本机 Nexent 对外服务地址、已发布的角色及其协议，并确保平台登记的 MCP 地址能到达本机测试端口（默认 8765）。服务进程需已获得 NEXENT_API_KEY 和与平台登记一致的 MCP_SERVICE_TOKEN。无需在浏览器保持登录。不要把授权值放入命令、角色文件或报告。

```powershell
$env:NEXENT_BASE_URL = "http://127.0.0.1:5013"
python scripts/check_specialty_rounds.py local-only/live-basic.json --live --start-mcp --roles-file local-only/shared-1216-run/shared-roles.env
python scripts/check_specialty_rounds.py local-only/live-advanced.json --live --start-mcp --advanced --roles-file local-only/shared-1216-run/shared-roles.env
python scripts/check_specialty_rounds.py local-only/live-challenge.json --live --start-mcp --challenge --roles-file local-only/shared-1216-run/shared-roles.env
```

上例使用本机已有角色文件，其他环境用自己的路径，或已注入角色和协议时省去 --roles-file 参数。脚本仅加载角色与协议，环境变量优先。每次用新输出路径。--start-mcp 在回环地址启动测试 MCP，与应用共享同一临时训练库和回合库，退出时停止服务。若端口已占用，不要停止正式服务；改用平台已登记的独立测试端口并设置 MCP_PORT。每次检查 137 例，基础、进阶各需 1,589 次问诊，深度情境需 2,007 次；各批还需 137 次反馈的真实回执。预检失败不降级为模拟运行。
