"""Independent Mandarin follow-up prompts, before any manual transcript edits."""
import argparse
import hashlib
import json
from pathlib import Path
import re

if __package__:
    from .compare_voice_padding import sample
    from .eval_voice import distance, voice
else:
    from compare_voice_padding import sample
    from eval_voice import distance, voice


PROMPTS = {
    "medication": [
        "之前有没有吃过氯吡格雷", "阿莫西林是从哪天开始吃的", "您对头孢过敏吗", "沙丁胺醇还在用吗",
        "您说的是硝酸甘油吗", "布洛芬吃完胃会不舒服吗",
    ],
    "quantity": [
        "以前是早晚各一次吗", "每片是五毫克还是十毫克", "这瓶药喝了几毫升", "每天打几个单位",
        "最高烧到三十八度五吗", "上周漏服了几次",
    ],
    "negative": [
        "这两天没有再吐吧", "以前从来没晕倒过吗", "现在胸口还疼不疼", "你不是每天都吃对吧",
        "疼的时候并没有出汗吗", "最近一次有没有咳血",
    ],
    "followup": [
        "刚才说的疼是一直疼还是一阵一阵的", "那后来有没有好一点", "您说的那次是在饭前还是饭后",
        "是左边先麻还是右边先麻", "除了头晕还有什么别的不舒服", "走几步就喘还是上楼才喘",
    ],
}


def evaluate():
    rows = []
    for group, prompts in PROMPTS.items():
        for question in prompts:
            pcm = sample(len(rows), question)
            text = voice.transcribe(pcm, model_name=voice.SENSE)
            plain = re.sub(r"[\s，。？！,.?!]", "", text)
            rows.append(dict(group=group, reference=question, text=text, edits=distance(question, plain),
                             sha256=hashlib.sha256(pcm).hexdigest()))
    return dict(model=voice.SENSE, synthetic=True, manual_edits=False, rows=rows,
                exact=sum(not row["edits"] for row in rows), count=len(rows),
                edits=sum(row["edits"] for row in rows), characters=sum(len(row["reference"]) for row in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or not all(voice.available(m) for m in (voice.SENSE, voice.TTS)):
        parser.error("Use a new output path and install SenseVoice and Kokoro")
    report = evaluate()
    with args.output.open("x", encoding="utf8") as out:
        json.dump(report, out, ensure_ascii=False, indent=2)
        out.write("\n")
    print({k: v for k, v in report.items() if k != "rows"})
