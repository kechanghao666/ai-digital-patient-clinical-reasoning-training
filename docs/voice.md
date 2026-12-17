# O15 中文语音问诊

转写后可点「回听本段录音」，浏览器只在内存保留最近一段待发送语音。回听会停止自动发送；纠错后可「恢复转写原文」，再点「撤销本段转写」返回录音前的草稿。已输入的文字和新增语音之间自动补分隔符。遇到药名、数字、单位、否定词或疑似错词时可能转为人工确认，系统不会自动替换药名或剂量。浏览器发送的是确认后的问句；录音转写在本机服务处理。

[同音频模型对照与逐句转写](evidence/deep-cases/README.md)：同一批 40 条合成问句中，Whisper 整句匹配 18 条，SenseVoice 加首尾静音后匹配 29 条。按简体转换、去空白和常用标点后的文本计，不含前端纠错。用药频次等仍可能听错。

[另 24 条合成追问](evidence/deep-cases/voice-followup.json)覆盖药名、剂量、否定和连续追问，SenseVoice 原始整句匹配 17/24，字符编辑 13/236。药名同音错误仍需校对。新增可撤销的氯吡格雷、头孢过敏、沙丁胺醇建议；模糊剂量、左右侧及语义不明时暂停发送。前端建议不计入原始识别成绩。运行 `python scripts/eval_voice_followup.py local-only/voice-check-new.json` 可重新合成并记录各音频指纹。

[上一批中文合成音频与浏览器复测](evidence/product-maturity/README.md)分别记录原始识别和人工校对功能。

用 `.venv\Scripts\python.exe scripts/compare_voice_padding.py local-only/voice-limit-new.json --token-limit` 对同一批合成音频交替测试默认设置和每秒 10 个 token 的设置。2026 年 12 月 14 日两组均逐句匹配 11/20，字符编辑 21/156。沿用默认设置。[逐条输出与音频指纹](evidence/2026-12-14-review/voice-limit.json)可复核本批输入。不同批次重新合成的音频可能不同。

学生进入「问诊与检查」，选择「语音输入」并允许麦克风访问。停顿约一秒或点击「结束录音」后，文本追加到现有问诊框，校对后按「发送」。单次最长 30 秒。点「取消录音」放弃本轮收音。可以随时改用文字。选择「朗读回答」也能听到文字提问的回复。

「连续对话」按轮次工作。停顿后转写，留 3 秒校对，编辑即取消自动发送。也可点「结束对话」保留已有转写。患者回复播放完毕才开始下一轮收音。可点「语音输入」打断播放，点「重听」重新合成某条患者回答。语音识别可能省略标点或误识别专有名词，对用药名、数字和否定词建议使用手动校对。操作回放仍显示校对后发送的原文和患者回答。

连接失败可点「重新连接语音」。命中已登记的疑似错词时，连续模式暂停，原文留在输入框，点击建议才替换。词表只覆盖部分样本，仍需核对转写。

## 可选安装

在项目根目录使用已安装基础依赖的 Python 3.11 环境。以下命令使用 Windows PowerShell。

```powershell
uv pip install --python .venv/Scripts/python.exe -r requirements-voice.txt
.\.venv\Scripts\python.exe scripts/setup_voice.py
```

脚本从 [sherpa-onnx 发布页](https://github.com/k2-fsa/sherpa-onnx/releases) 获取识别与合成两个压缩包，核验 SHA-256 后提取运行文件。也可提前将两个同名归档放在模型目录。已有解压目录保留。旧版用户请先更新 requirements-voice.txt 中的依赖并重跑安装脚本，脚本最后用合成中文问题做识别回读。模型默认保存在被 Git 忽略的 `local-only/voice`。可用 `VOICE_MODEL_DIR` 指定模型根目录，Windows 建议用纯英文路径。按[部署手册](deployment.md)从项目根目录启动或重启 API 并刷新页面。访问本机地址或 HTTPS。可用 `VOICE_ENABLED=0` 关闭。缺少模型时保留文字问诊。

## 数据和模型

- 录音经同源接口发送给项目后端，用本地 CPU 识别。每次请求只接收 16 kHz 单声道 PCM16，服务不保存音频文件。转写草稿沿用原有会话存储，提交文字沿用原有 Nexent 问诊权限、请求编号、封存及评分。只在学生确认或连续模式倒计时完成后提问。
- 播放端点只接受本人训练的已保存问诊事件编号。按公开年龄、性别选择声音及语速，按该事件记录的病情状态微调语速。重听重新合成，不改变分数或病情。没有克隆真人声音，不模拟特定病理声音。
- [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) 2.0.4 使用 Apache-2.0。对比 Vosk、faster-whisper、CosyVoice 的项目能力后，选用同一推理库分别运行识别与合成，便于复用 Python 服务并独立开关。未进行跨项目中文医学准确率排名。
- 新安装默认使用 [SenseVoice 中文 int8（2024-07-17）](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17.tar.bz2)，识别前首尾各补 100 ms 静音，关闭逆文本规范化，简体转换后返回草稿。安装脚本校验归档，保留模型的 README 和 LICENSE，权重不随仓库分发。使用范围见[上游许可说明](https://github.com/modelscope/FunASR#license)。
- 启动时默认优先加载已安装的 SenseVoice，缺少模型文件时兼容原有 Whisper。显式选择时在安装与启动前设置 `$env:VOICE_ASR="whisper"` 或 `$env:VOICE_ASR="sensevoice"`，不自动换模型。两者都已安装时可执行 `python scripts/compare_voice_models.py local-only/voice-comparison.json`，每条新录音只合成一次供两模型使用；独立重新合成的音频指纹可能变化。
- 兼容 [Whisper Small 多语种](https://github.com/openai/whisper#license) 的 [sherpa-onnx int8 转换包](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-whisper-small.tar.bz2)，指定中文，文本经 OpenCC t2s 转为简体。[原模型 MIT 许可](third-party-notices/whisper-LICENSE)及 [OpenCC Python 版 Apache-2.0 许可](third-party-notices/opencc-python-reimplemented-LICENSE)随附。运行脚本按归档 SHA-256 校验，仓库不分发权重。
- 旧版 [Paraformer](https://www.modelscope.cn/models/crazyant/speech_paraformer_asr_nat-zh-cn-16k-common-vocab8358-onnx/summary) 的权重授权仍未确认。只有自行确认使用授权并已安装本地文件的部署者才可显式设置 `VOICE_ASR=paraformer` 复用旧模型。脚本不再下载该模型。
- 语音合成使用 [Kokoro int8 v1.1 中文](https://github.com/k2-fsa/sherpa-onnx/releases/tag/tts-models)，包内 LICENSE 为 Apache-2.0，音色编号依据[上游说明](https://github.com/k2-fsa/sherpa-onnx/pull/1942)。仓库不包含模型权重或学生音频。

## 2026 年 12 月 14 日验证

用 `scripts/setup_voice.py --sample local-only/voice/new-question.wav` 可生成新的合成问题音频。对独立的开发模式模拟器启用 demo 身份和 CASE-001，设置 `VOICE_TEST_URL` 指向该服务，执行 `node web/e2e/voice.mjs local-only/voice/new-question.wav`。需要 Edge 及 web 开发依赖。

本机 Edge 虚拟麦克风、真实 ASR 和 TTS、模拟器问诊通过。覆盖校对前零事件、编辑取消倒计时、连续发送和重新收音、停止及重听、切页释放麦克风、拒绝权限后文字可用。另在本机 Nexent single/compact 演示实例用合成身份执行一轮，转写后将问题校对为“你哪里不舒服？”，保存一条问诊事件，患者回复“我两个小时前突然开始胸痛。”，响应与回读一致并成功播放。后续合成术语和四线程测试见下。真人麦克风、方言和真实班级负载待验证。

## 语音回归与容量

[语音截图](evidence/2026-12-14-final/voice.png) · [24 秒配音图解](evidence/2026-12-14-final/voice-demo.mp4) · [首批明细](evidence/2026-12-14-final/voice.json) · [复测明细](evidence/2026-12-14-final/voice-fifo.json)

模拟器浏览器加入了转写请求返回 503 的用例。输入框保留原草稿，训练记录仍为空，重新录音校对后可以提交。连续模式保留 3 秒，药物、数字和否定词宜逐字校对后手动发送。

复验使用 `python scripts/eval_voice.py local-only/voice-new.json`。以四种合成声音轮流读 20 句固定问题，识别结果去掉标点和空白后计算编辑距离。单机单进程测试计入模型排队和首次加载，未计网络和播放时间。首次四线程 15 次合成排队超时，5/20 完成。现在单进程合成最多容纳 4 项，识别最多 8 项，均含正在运行的 1 项。按到达顺序执行，合成等待最多 20 秒，识别等待最多 2 秒。超限返回 429，可继续使用文字或稍后重试。

复测串行 20/20 完成，逐句全对 13/20，字错率 9/156。四线程 20/20 完成，逐句全对 12/20，字错率 12/156。四线程合成 P95 10564.34 毫秒，识别 P95 45.85 毫秒。合成音频逐次生成，样本包括“药物”误转“效物”，不能替代现场真人录音或证明两批识别质量有变化。服务须重启才会加载新队列。

## 12 月 14 日交付版语音复测

[Whisper 原始回读](evidence/2026-12-14-acceptance/whisper-raw.json) 串行与四线程分别有 7、5 句逐字相同。[简体转换复测](evidence/2026-12-14-acceptance/whisper-simplified.json) 两批均完成 20/20，逐字相同均为 10/20，编辑距离分别为 20/156、24/156。两次独立合成，未隔离文字转换以外的差异。旧模型相同题集分别为 13/20 和 12/20。当时选用 Whisper 是基于上游明确的权重许可。本批语音准确性仍有下降，尤其注意药名和同音词。建议使用手动校对模式。

[虚拟麦克风与可编辑文本](evidence/2026-12-14-acceptance/transcript.png) 在 Edge 复验通过，覆盖转写失败保留草稿、校对、取消自动发送、连续收音、播放、权限拒绝和退出。音频来自合成问题。真人麦克风和方言需另测。

## 连续转写复核

命中疑似医学词时提供逐个修改选项。命中数字、部分中文数量词、单位（包括只剩 mL 等单位的转写）、否定词或用药提示时暂停连续发送，由学生核对后手动发送。不能保证识别模型从未漏掉否定词。原始转写与校对后发送文本按不同口径评估。合成音频实测：[单线程和四线程结果](evidence/product-followup/checks.json)。

[新增药名与数量题](../evaluation/voice_quantities.json)合成语音 [逐条回读](evidence/product-followup/voice-quantities.json)：单线程及四线程均完成 12 句，各有 2 句逐字匹配；编辑差异分别为 33/115、31/115。汉字数字与阿拉伯数字没有折合。已观察到“青霉素”转成“青梅树”、“十毫克”转成“时好客”，命中这些疑似误识别时停止连续发送，保留原文校对，不替用户决定剂量或停药含义。Edge 验证疑似剂量文本经过倒计时仍未提交。复测命令：

~~~powershell
python scripts/eval_voice.py local-only/voice-quantities-check.json --questions evaluation/voice_quantities.json
~~~
