# 2026-12-15 复合问诊复验

c8cdaca 修复了每日吸烟量误答为烟龄、问呕吐出汗额外披露恶心、问说话和房颤误答肢体症状的问题。对有明确分隔符且每段只有一个独立主题的问句分别选取片段，保留候选范围和模型选择。覆盖吸烟、饮酒、恶心呕吐、出汗、神经症状及具体疾病史。共享主语和修饰语的问句继续走原有路径。

新增 5 个回归用例在修复前均失败，修复后问诊和原子评分专项共 142 项通过。原 100 题和 40 题本地模拟各三次，严格整事实命中 49 和 21，越界 0，保存一致。合成多轮与复合问题为开发回归集，未由专家独立标注。

[真实 Nexent 逐轮数据](results.json)使用合成账号。combo 为 6 轮，multi 为 20 轮，首次 HTTP 200、答案与模拟参考相同、保存回读和相同请求重放均通过。首条 combo 完整接口耗时 5884.3 ms，未记录首屏时间。edge 为单独 Edge 浏览器重跑，点击发送至定位到当轮可见患者正文并读取耗时 1905–4254 ms，六轮均与参考相同。该时间包含浏览器自动化读取开销，不能代替首次接口批次，也不代表冷启动达标。

在仓库根目录用新输出路径复验。第二步要求 8000 运行本机 Nexent 演示实例，会创建合成训练并实际调用平台。

~~~powershell
.venv/Scripts/python.exe scripts/run_dialogue_session_eval.py local-only/new-combo --set evaluation/dialogue_compound_20261215.json
.venv/Scripts/python.exe scripts/recheck_live_dialogue.py local-only/new-combo/results.json local-only/new-live.jsonl --set evaluation/dialogue_compound_20261215.json
~~~
