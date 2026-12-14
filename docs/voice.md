# O15 中文语音问诊

学生进入「问诊与检查」，选择「语音输入」并允许麦克风访问。停顿约一秒或点击「结束录音」后，文本追加到现有问诊框，校对后按「发送」。单次最长 30 秒。点「取消录音」放弃本轮收音。可以随时改用文字。选择「朗读回答」也能听到文字提问的回复。

「连续对话」按轮次工作。停顿后转写，留 3 秒校对，编辑即取消自动发送。也可点「结束对话」保留已有转写。患者回复播放完毕才开始下一轮收音。可点「语音输入」打断播放，点「重听」重新合成某条患者回答。语音识别可能省略标点或误识别专有名词，对用药名、数字和否定词建议使用手动校对。操作回放仍显示校对后发送的原文和患者回答。

## 可选安装

在项目根目录使用已安装基础依赖的 Python 3.11 环境。以下命令使用 Windows PowerShell。

```powershell
uv pip install --python .venv/Scripts/python.exe -r requirements-voice.txt
.\.venv\Scripts\python.exe scripts/setup_voice.py
```

脚本从 [sherpa-onnx 发布页](https://github.com/k2-fsa/sherpa-onnx/releases) 获取两个压缩包，合计约 225 MB，核验 SHA-256 后提取运行文件。也可提前将两个同名归档放在模型目录。已有解压目录保留，脚本最后用合成中文问题做识别回读。模型默认保存在被 Git 忽略的 `local-only/voice`。可用 `VOICE_MODEL_DIR` 指定模型根目录，Windows 建议用纯英文路径。按[部署手册](deployment.md)从项目根目录启动或重启 API 并刷新页面。访问本机地址或 HTTPS。可用 `VOICE_ENABLED=0` 关闭。缺少模型时保留文字问诊。

## 数据和模型

- 录音经同源接口发送给项目后端，用本地 CPU 识别。每次请求只接收 16 kHz 单声道 PCM16，服务不保存音频文件。转写草稿沿用原有会话存储，提交文字沿用原有 Nexent 问诊权限、请求编号、封存及评分。只在学生确认或连续模式倒计时完成后提问。
- 播放端点只接受本人训练的已保存问诊事件编号。按公开年龄、性别选择声音及语速，按该事件记录的病情状态微调语速。重听重新合成，不改变分数或病情。没有克隆真人声音，不模拟特定病理声音。
- [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) 2.0.4 使用 Apache-2.0。对比 Vosk、faster-whisper、CosyVoice 的项目能力后，选用同一推理库分别运行识别与合成，便于复用 Python 服务并独立开关。未进行跨项目中文医学准确率排名。
- 中文识别使用 [Paraformer small 2024-03-09](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models)，其 README 指向 [上游模型](https://www.modelscope.cn/models/crazyant/speech_paraformer_asr_nat-zh-cn-16k-common-vocab8358-onnx/summary)。归档未附独立权重许可，公开分发前需核实授权。语音合成使用 [Kokoro int8 v1.1 中文](https://github.com/k2-fsa/sherpa-onnx/releases/tag/tts-models)，包内 LICENSE 为 Apache-2.0，音色编号依据[上游说明](https://github.com/k2-fsa/sherpa-onnx/pull/1942)。仓库不包含模型权重或学生音频。

## 2026 年 12 月 14 日验证

用 `scripts/setup_voice.py --sample local-only/voice/new-question.wav` 可生成新的合成问题音频。对独立的开发模式模拟器启用 demo 身份和 CASE-001，设置 `VOICE_TEST_URL` 指向该服务，执行 `node web/e2e/voice.mjs local-only/voice/new-question.wav`。需要 Edge 及 web 开发依赖。

本机 Edge 虚拟麦克风、真实 ASR 和 TTS、模拟器问诊通过。覆盖校对前零事件、编辑取消倒计时、连续发送和重新收音、停止及重听、切页释放麦克风、拒绝权限后文字可用。另在本机 Nexent single/compact 演示实例用合成身份执行一轮，转写后将问题校对为“你哪里不舒服？”，保存一条问诊事件，患者回复“我两个小时前突然开始胸痛。”，响应与回读一致并成功播放。真实麦克风、方言、诊疗术语准确率及多人并发性能尚未评测。
