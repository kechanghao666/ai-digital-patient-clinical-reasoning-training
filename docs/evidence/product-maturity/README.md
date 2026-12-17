# 产品改进实测

基于 5cb2ddb 的开发分支。所有病例与输入均为合成教学材料。[脱敏统计](metrics.json)保留批次、适配器耗时和检查结果，不含请求正文、回执标识和个人数据。以下是工程测试，不是临床有效性或官方验收结论。

## 11 项改动与边界

| 项目 | 行为与核验方式 |
|---|---|
| 真实模型 | 自动选择 Nexent、星火直连或模拟。若配置了真实路线，不在请求失败时切换模拟。星火从当轮允许披露的事实中选编号，后端口语化并保存；讲评由模型选重点，规则据封存事件组织文字。教师可查每次回执的型号、推理档、耗时和已返回的用量。 |
| 患者对话 | 新增职业、诉求、就医经过、含糊指代与复述。询问亲属不能直接取得患者本人的对应事实；数量追问须联系上一轮。非病史回答可由本地澄清。18 轮专项含 14 次真实请求和 4 次本地应答。 |
| 精品病例 | SIM-0405、0503、20、28、0306、1102 各有独立 v6，保留 v5 基础和 v4 进阶；原会话继续按版本读取。六例每例 17 轮固定问诊，其中两条专科追问单列评分。 |
| 生理关联 | 四个急性情境按采样时病程返回关联报告，干预后新结果不改写旧结果；另外两例为非急性复评。仅对设定项目联动，没有用通用生理模型模拟全部检查。 |
| 临床决策 | 急性情境支持针对性处置和急诊联合处置，错误决策后补救须新检查再床旁复评。四例分别执行两轮，旧报告不能复用。自拟路径须教师判断。 |
| 评分合理性 | 深度模式诊断前无证据只能得一半，补检查后须重新提交；未复评的补救限制处置分，纠正后保留原错误。核对原始事件、时序和教师裁定。 |
| 教师助手 | 备课提纲、未填字段、提前泄题提示、异议与失分优先队列均来自现有数据。检索和重排各 8/8 命中前三；OCR 四项字段和列关系通过，重复确认不重复保存，原成绩不变。 |
| 成长记录 | 首页展示本人封存练习的分环节得分率、最近及前一组比较，关联复盘。采用最新教师裁定，排除考核。 |
| 语音 | 医学疑似错词提示、数字与否定词的发送确认、追加分隔、回听、原文恢复和撤销；错误响应、麦克风权限、打断及连续对话在浏览器复验。原始转写仍有误识别。 |
| 运维 | 本机预览启动与首页 200、Compose 可选 MCP 配置、Docker 镜像构建、重启、隔离恢复和原成绩核对。Docker Hub 超时后用本机 Debian 12 / Python 3.11 缓存基础镜像构建；没有验证全新网络冷拉取。 |
| 使用体验 | 难度对应主诉与版本、慢响应提示、反馈待复核状态。师生流程 36/36，390 像素键盘流程 35/35（含错误登录与网络失败），1366、768、390、320 像素的开单、复查与刷新通过。 |

## 真实调用分母

| 批次 | 通过 | 问诊回执 | 讲评回执 | 问诊适配器中位 / P95 / 最慢（ms） |
|---|---:|---:|---:|---:|
| 星火，基础病例广度 | 137/137 | 137 | 137 | 453 / 906 / 12719 |
| 星火，深度较早批 | 6/6 | 96 | 6 | 453 / 1266 / 1954 |
| 星火，深度扩充批 | 6/6 | 102 | 6 | 476.5 / 1406 / 50937 |

广度测试每例一次开场、检查、封存及讲评，专科例另有鉴别、诊断与处置，不代表 137 例全部多轮联调。每批独立计算，适配器耗时包括请求、读取及回执校验，P95 取排序后的向上取整位次。广度和深度扩充批各 1 次超过 5 秒，不能据此声称浏览器首正文稳定达标。早期一次供应商回执标识因字符格式被拒；现在只留摘要，仍校验型号、推理档、完成状态和选择范围。此次未取得 Nexent 租户及 MCP 服务授权，两个导出文件仅完成离线结构校验。

模拟回归：基础、进阶运行各 137 例、1589 轮；其中五个核心病例沿用各自适用版本。深度 6 例、102 轮。浏览器另以星火直连验证 SIM-0405 复合问句、实际来源、补救复查及讲评发布前不可见。

语音使用两批各 20 条合成样本，Whisper 整句 11/20、12/20，字符编辑 22/156、21/156。Paraformer 本机对照各 13/20、11/156；未更换分发模型。上述均为校对前结果，不能代替真人、方言及嘈杂环境评价。

后端全量 1480 项通过。随后新增跨主题追问测试和教师回执展示，复跑相关 41 项通过，未将两次测试相加。前端类型检查、构建和新增回听操作通过。

## 复现

在已安装依赖的根目录执行。输出使用新路径。星火两条命令需显式配置 SPARK_CHAT_API_KEY，会产生真实调用。Nexent 运行方式见[部署手册](../../deployment.md)。

```console
python -m pytest -q tests/test_immersive.py tests/test_spark_direct.py tests/test_assessment_feedback.py tests/test_voice.py
python scripts/check_specialty_rounds.py basic.json
python scripts/check_specialty_rounds.py advanced.json --advanced
python scripts/check_specialty_rounds.py challenge.json --challenge
python scripts/check_specialty_rounds.py breadth.json --breadth --spark
python scripts/check_specialty_rounds.py deep.json --challenge --spark
python scripts/verify_delivery_package.py
npm --prefix web run typecheck
npm --prefix web run build
python web/e2e/demo.py local-only/teacher-student-new
```

[语音复现](../../voice.md) · [病例与复核操作](../../user-guide.md)。浏览器专项：将 BASE 设为已启用参考科室的独立本机演示实例，运行 `node web/e2e/specialty-recheck.mjs`。默认要求模拟器，TEST_SPARK=1 时要求星火直连并仅跑 1366 宽度。

## 设计参考

- 患者自述与追问：[胸膜疾病](https://www.nhlbi.nih.gov/health/pleural-disorders/symptoms)、[异位妊娠](https://www.nhs.uk/conditions/ectopic-pregnancy/symptoms/)、[阵发心动过速](https://www.nhs.uk/conditions/supraventricular-tachycardia-svt/)、[感染相关全身症状](https://www.nhs.uk/conditions/sepsis/)、[肾小球疾病](https://www.nhs.uk/conditions/glomerulonephritis/)、[鼻炎](https://www.nhs.uk/conditions/allergic-rhinitis/)。仅参考症状描述；检查读数、演进节点和评分权重为教学情境设定。
- [W3C 状态消息](https://www.w3.org/WAI/WCAG22/Understanding/status-messages.html)与[纠错建议](https://www.w3.org/WAI/WCAG22/Understanding/error-suggestion.html)：无须移动焦点即可知道当前状态，识别建议由学生确认。
- [Docker Compose profiles](https://docs.docker.com/compose/how-tos/profiles/)：应用默认启动，可信工具按需要开启。
