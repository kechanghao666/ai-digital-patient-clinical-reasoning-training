# 2026-12-13 非平台复核

比较基线 f7d67dc。全量执行 1194 项通过，最后一次既往史修复后自然问诊专项 60 项通过。前端类型检查、构建、正式空表与哈希检查通过。

## 问诊与评分

[问答](dialogue.json)用 scripts/run_dialogue_eval.py 默认集和 --set evaluation/dialogue_holdout_set.json 各重复三次。整事实由 48 到 50/100、18 到 20/40。未命中任何目标片段由 5 到 1、7 到 2。范围外和泄露均 0。两组均用于开发。保留时间与亲属资料缺口。另以 scripts/run_o3_spotcheck.py 核对冻结题 20/20。

[复合评分](disputes.json)用 scripts/audit_compound_scores.py 覆盖 8 版本、22 复合事实、110 场景。中间版既往史被截断，差异增至 10。修复后 94 符合、6 差异、10 歧义，重放与幂等通过。按 index、verdict、score_total 与干净基线比较差异 0。CAP 35、36、39、40 和 DKA 68、72 为评分差异。报告 index 从 1 开始。

[演进](review.json)用 scripts/rehearse_local_review.py 跑五例各三条合成路径。延误 9 次触发、6 次对照，五环节、开单、分支、事件引用各 15/15。[20 个待裁定槽位](decisions.json)不计入正式分母。

## 教师模型

临时合成班级，进程注入 PHASE2_API_KEY。运行 python scripts/teacher_live_acceptance.py local-only/新文件.json 和 node web/e2e/teacher-panel.mjs --live-ocr。默认浏览器使用模拟响应。

[接口实测](teacher-api.json)八条直接主题检索和重排各 8/8 首位，跨病例、环节过滤及无效候选拒绝通过。OCR 返回 ocr_bad_response，接口批次未通过。

[浏览器末轮](browser.json)共 68 项通过，其中一次真实 OCR 请求。四字段命中，脚本按合成图校对，教师保存并刷新读回唯一修订，原分未变。调试期间先误传文档地址，纠正后出现无可用响应、字段不匹配和控件定位超时。改按环节定位控件。单次成功不能证明持续稳定。
