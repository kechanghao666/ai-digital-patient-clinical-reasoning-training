# 一、二阶段复核｜2026-12-13

## 课堂故障恢复

运行 `python scripts/classroom_rehearsal.py local-only/新目录 --students 60 --workers 12 --inject-timeout`。
[合成班级计数](classroom.json)：60 人登录；注入 1 次超时，问诊首轮 59/60，原请求重试恢复 1 人；续训、封存及重复提交检查均 60/60。恢复后成绩不一致 0。仅同机隔离数据目录，真实模型调用为零。原报告在 local-only/recheck60-1213a/report.json。

## 教师能力留出复测

环境变量 PHASE2_API_KEY 由本机进程注入，运行 `python scripts/phase2_holdout.py local-only/新目录`。Pillow 使用微软雅黑，图片只含合成数据。22 次真实直连调用，22 次 HTTP 成功，22 次有匹配的型号回显。[逐次脱敏记录](rows.jsonl)按型号、题号和毫秒记录。没有重试或替换失败字段。

4 张同版式不同数值的检查单，后两张遮挡心率，每张检查血糖值和单位、血钾空栏、跨行氧合字段及心率或遮挡留空。DeepSeek-OCR 16/16，HunyuanOCR 14/16，PaddleOCR-VL-1.6 12/16。按本项目这套表格优先选用 **DeepSeek-OCR**，隔离实例配置 OCR_MODEL=xopdeepseekocr，OCR_BASE_URL=https://maas-api.cn-huabei-1.xf-yun.com/v2/chat/completions。未修改共享实例。字符串匹配会受排版影响，不能据此判定所有漏项都是医学内容错误。

Qwen3-Embedding-8B 在五条合成查询上都把预设目标排第一，Qwen3-Reranker-8B 对同一批候选重排后仍为第一，Recall@3 与 nDCG@3 均为 1，未观察到增益。这里只有五条短文档，不证明实际知识库召回质量。对话模型未在此批调用。

运行 `node web/e2e/teacher-panel.mjs` 验证原图显示、过长文本阻止追加、确认前不改写、确认后原文和空栏保留。此处浏览器使用模拟反馈与 OCR 响应，未覆盖真实 OCR 保存后回读。
