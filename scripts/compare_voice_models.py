"""Paired Mandarin ASR measurement; no frontend suggestions or manual edits."""
import argparse
import hashlib
import json
from pathlib import Path
import re

if __package__:
    from .compare_voice_padding import sample
    from .eval_voice import QUESTIONS, distance, voice
else:
    from compare_voice_padding import sample
    from eval_voice import QUESTIONS, distance, voice

EXTRA = [
    "平时有没有吃降压药",
    "喘不上气是从什么时候开始的",
    "这两天量过血压吗",
    "咳出来的是黄痰还是白痰",
    "服药以后有没有头晕",
    "以前打过青霉素吗",
    "最近脚踝肿不肿",
    "吃东西以后肚子还疼吗",
    "您说的是左边还是右边",
    "平时每天用几次胰岛素",
    "今天早上有没有发烧",
    "最近小便的颜色有变化吗",
    "走几步就得停下来吗",
    "之前有没有出现过心悸",
    "是不是从昨天晚上开始疼的",
    "有没有吃过二甲双胍",
    "能说说你最担心什么吗",
    "您平时对什么东西过敏",
    "这次出血比平时多吗",
    "最近胃口好不好",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--samples", type=Path, help="Reuse a synthetic 0.pcm to 39.pcm batch (16 kHz mono s16le)")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new output file")
    models = (voice.WHISPER, voice.SENSE)
    if not all(voice.available(name) for name in models) or (not args.samples and not voice.available(voice.TTS)):
        parser.error("Install Whisper and SenseVoice; synthesis also requires Kokoro")
    questions = QUESTIONS + EXTRA
    audio = [(args.samples / f"{i}.pcm").read_bytes() if args.samples else sample(i, q)
             for i, q in enumerate(questions)]
    rows = [dict(reference=q, sha256=hashlib.sha256(pcm).hexdigest()) for q, pcm in zip(questions, audio)]
    results = {}
    for model in models:
        for row, pcm in zip(rows, audio):
            transcript = voice.transcribe(pcm, model_name=model)
            plain = re.sub(r"[\s，。？！,.?!]", "", transcript)
            row[model] = dict(text=transcript, edits=distance(row["reference"], plain))
        results[model] = [
            dict(count=len(group), exact=sum(r[model]["edits"] == 0 for r in group),
                 edits=sum(r[model]["edits"] for r in group), characters=sum(len(r["reference"]) for r in group))
            for group in (rows[:len(QUESTIONS)], rows[len(QUESTIONS):], rows)]
    with args.output.open("x", encoding="utf8") as out:
        json.dump(dict(synthetic=True, results=results, rows=rows), out, ensure_ascii=False, indent=2)
        out.write("\n")
    print(json.dumps(results, ensure_ascii=False))


if __name__ == "__main__":
    main()
