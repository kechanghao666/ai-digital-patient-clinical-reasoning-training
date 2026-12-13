# 2026-12-13 非平台复核

最终全量复跑通过 1195 项，用时 266.40 秒。比较基线 f7d67dc。全量执行 1194 项通过，最后一次既往史修复后自然问诊专项 60 项通过。前端类型检查、构建、正式空表与哈希检查通过。

## 问诊与评分

[问答](dialogue.json)用 scripts/run_dialogue_eval.py 默认集和 --set evaluation/dialogue_holdout_set.json 各重复三次。整事实由 48 到 50/100、18 到 20/40。未命中任何目标片段由 5 到 1、7 到 2。范围外和泄露均 0。两组均用于开发。保留时间与亲属资料缺口。另以 scripts/run_o3_spotcheck.py 核对冻结题 20/20。

[复合评分](disputes.json)用 scripts/audit_compound_scores.py 覆盖 8 版本、22 复合事实、110 场景。中间版既往史被截断，差异增至 10。修复后 94 符合、6 差异、10 歧义，重放与幂等通过。按 index、verdict、score_total 与干净基线比较差异 0。CAP 35、36、39、40 和 DKA 68、72 为评分差异。报告 index 从 1 开始。

[演进](review.json)用 scripts/rehearse_local_review.py 跑五例各三条合成路径。延误 9 次触发、6 次对照，五环节、开单、分支、事件引用各 15/15。[20 个待裁定槽位](decisions.json)不计入正式分母。

## 延误与纠正

[25 个对照](controls-1213.json)通过 scripts/rehearse_local_review.py --controls 复现。五例各测未开单、额外目录检查、只计划未执行、提前执行和延误后执行，25/25 保留预期的等待事件及反馈引用。最后一组执行后五例状态仍为 deteriorating，历史事件保留。未给额外检查定性为错误，未定义补救疗效。

## 同图复测及选型

使用 scripts/check_ocr_repeatability.py 输出文件 --model 型号。四张图按正序、逆序各测一次。每次四字段，空响应按零命中。脚本在任何一次未全对时返回非零。24 次均有 HTTP 200 和对应型号回显。

| 型号 | 字段 | 整张匹配 | 耗时范围 ms |
| --- | --- | --- | --- |
| [xophunyuanocr](xophunyuanocr-1213.jsonl) | 30/32 | 6/8 | 1109–3000 |
| [xoppaddleocrv16](xoppaddleocrv16-1213.jsonl) | 28/32 | 6/8 | 704–1500 |
| [xopdeepseekocr](ocr-repeat1213.jsonl) | 21/32 | 4/8 | 578–937 |

按字段匹配优先，隔离教师脚本采用混元。仅比较合成表格，匹配会受排版影响。[混元接口](teacher-hy-1213.json)四字段、重复保存一版及原分保护均通过。[混元浏览器](browser-hy.json)67/68，原始字段匹配失败，校对后唯一修订和原分读取成功。未改变共享服务配置。

## 教师模型首批（DeepSeek-OCR，提交 57158c7）

临时合成班级，进程注入 PHASE2_API_KEY。运行 python scripts/teacher_live_acceptance.py local-only/新文件.json 和 node web/e2e/teacher-panel.mjs --live-ocr。默认浏览器使用模拟响应。

[接口实测](teacher-api.json)八条直接主题检索和重排各 8/8 首位，跨病例、环节过滤及无效候选拒绝通过。OCR 返回 ocr_bad_response，接口批次未通过。

[浏览器末轮](browser.json)共 68 项通过，其中一次真实 OCR 请求。四字段命中，脚本按合成图校对，教师保存并刷新读回唯一修订，原分未变。调试期间先误传文档地址，纠正后出现无可用响应、字段不匹配和控件定位超时。改按环节定位控件。单次成功不能证明持续稳定。
