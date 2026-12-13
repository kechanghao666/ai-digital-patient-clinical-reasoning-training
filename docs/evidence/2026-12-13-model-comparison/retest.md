# 2026-12-13 正式角色复测

使用现有 Nexent 角色、隔离合成账号。未取得 Spark 三档实际出站证明，以下结果只适用于现有部署。

- [O9](o9-retest.json)：五例各三次，15/15，方向一致 5/5，无重试。原报告 local-only/o9-real-1797169733017546700/o9-report.json 的 SHA256 为 2A53BE83E8FCF0F3ED2DB4D48AC8B43512F5F8F53897AB970507B2B9790CEB74。用 scripts/export_o9_public.py 输入同目录 summary.json 和目标文件名可复核。此前批次的空值也已按原始 status 重建。
- O10：release-24 浏览器检查通过。原记录 local-only/o10-formal-followup-1797170034138525000/o10-rows.json，未记录模型与推理档。
- 全量 pytest 1179 通过，前端类型检查、构建、教师面板浏览器检查、交付包离线结构检查通过。OCR 校对交互尚未单独跑浏览器。
- 真实师生独立评审、医学签审、异机复建、正式验收仍缺。旧失败批次保留。
