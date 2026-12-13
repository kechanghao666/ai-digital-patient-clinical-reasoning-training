# 2026-12-13 五例复测与指定型号比较

正式角色 clinical_patient_17b_lowlatency / clinical_reasoning_release_feedback，single / compact，合成账号，全新目录。两次启动器失败未进入训练，修正生成路径后 O9 完整 15/15，五例方向一致 5/5，零重试。见 [逐例摘要](o9-summary.json)。本地原报告 local-only/o9-real-1797168064134238600/o9-report.json SHA256 5064FF74C5FDE9D60D12E04358AC2AC2FBA8D6C5443653AA7BA22C8ED7D10E1D。上批 13/15 保留，未证明偶发 502/504 根因消除。该次运行在增加档位前启动，使用业务请求号；随后代码以唯一 turn_id 作为平台 X-Request-Id，按训练及业务请求号查 turns 表可定位。O10 本轮未重测。

## 直连筛选

在已安装 Pillow、httpx 的项目环境中，从受保护终端注入 PHASE2_API_KEY，运行 python scripts/phase2_compare.py local-only/新目录 --font C:/Windows/Fonts/msyh.ttc。仅合成数据，180 次无重试。[逐次](rows.jsonl)和[汇总](summary.json)按角色、型号、请求档、留出标记分列；毫秒为直连完整响应，含失败。索引 4 预先留出，非外部盲评。反馈题只核单项失分定位，问诊题只核二选一，不能证明真实五环节评语质量。不同任务不合并为质量指标。

- Spark-X2.6-4B 关闭推理时问诊、反馈各 8/8，留出各 2/2；低高档同样全对，关闭最快。X2.5-4B 反馈一次超时，两个小模型关闭推理在反馈题有误。优先验证 X2.6-4B 关闭档。
- Qwen3-Embedding-8B / Qwen3-Reranker-8B 各 4/4 首位正确，两文档单相关项 nDCG@2 均 1。合成 STEMI 教师接口实调检索与重排均 HTTP 200，kb_ecg_first 居首。
- OCR 同图各四次：DeepSeek-OCR、PaddleOCR-VL-1.6 各 4/4，HunyuanOCR 2/4。按非留出题中位耗时 DeepSeek 517ms、Paddle 628.5ms，留出反向，样本太小。暂保留教师端已实测 Paddle，HTTP 200 返回心率75次/分、10:30、血钾留空。需补复杂表格、缺损和单位对照。

## 接入限制

北向只接受 model_id。先在 Nexent 将同一型号的不同档分别登记并验证实际出站参数，再由服务端设置 NEXENT_SPARK_NONE_ID、NEXENT_SPARK_LOW_ID、NEXENT_SPARK_HIGH_ID 为不同正整数，重启服务。仅已配置档显示；默认仍走原角色。练习问诊及教师首次生成可指定档，已有草稿不覆盖。请求记录 requested_model_id 与 requested_effort 不是供应商确认。未取得该租户三档有效绑定，尚未切换线上默认。两会话并发使用模拟北向验证，仍须两用户浏览器并发、实际参数核验、双角色五例与默认档 O9/O10 联测。
