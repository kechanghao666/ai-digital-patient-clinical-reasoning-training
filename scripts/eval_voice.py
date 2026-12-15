"""Offline synthetic Mandarin round trip, no student audio or platform traffic."""
import argparse
import io
import json
import math
import re
import sys
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import voice_api as voice
from fastapi import HTTPException


QUESTIONS = [
    "你哪里不舒服", "这种情况持续多久了", "胸痛的时候出汗吗", "休息后能缓解吗",
    "疼痛会转移到右下腹吗", "有没有恶心呕吐", "昨晚睡得好吗", "以前做过手术吗",
    "今天几点开始说话不清楚", "有没有心房颤动", "吃过抗凝药吗", "有没有服用华法林",
    "最高体温是多少度", "走路的时候会气短吗", "咳嗽有没有痰", "有没有慢性支气管炎",
    "最近是不是喝水特别多", "小便次数增加了吗", "胰岛素停了几天", "有没有药物过敏",
]


def distance(reference, observed):
    row = list(range(len(observed) + 1))
    for i, a in enumerate(reference, 1):
        old, row = row, [i]
        for j, b in enumerate(observed, 1):
            row.append(min(row[-1] + 1, old[j] + 1, old[j-1] + (a != b)))
    return row[-1]


def one(i, text):
    profile = {"sex": ("女", "男")[i % 2], "age": (26, 70)[i // 2 % 2]}
    row = dict(reference=text, profile=profile)
    stage = "tts"
    start = perf_counter()
    try:
        data = voice.infer(stage, voice.synthesize, text, profile)
        row["tts_ms"] = round(1000 * (perf_counter() - start), 2)
        with wave.open(io.BytesIO(data)) as audio:
            samples = np.frombuffer(audio.readframes(audio.getnframes()), dtype="<i2")
            positions = np.arange(0, len(samples), audio.getframerate() / voice.SAMPLE_RATE)
            pcm = np.interp(positions, np.arange(len(samples)), samples).astype("<i2").tobytes()
        stage = "asr"
        start = perf_counter()
        result = voice.infer(stage, voice.transcribe, pcm)
        row["asr_ms"] = round(1000 * (perf_counter() - start), 2)
        row.update(text=result, edits=distance(text, re.sub(r"[\s，。？！,.?!]", "", result)))
    except HTTPException as exc:
        row.update(failure=stage, status=exc.status_code)
    return row


def evaluate(workers, questions=QUESTIONS):
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(one, range(len(questions)), questions))
    done = [r for r in rows if "edits" in r]
    total = sum(len(r["reference"]) for r in done)
    result = dict(workers=workers, completed=len(done), attempted=len(rows),
                  exact=sum(r["edits"] == 0 for r in done), reference_chars=total,
                  edits=sum(r["edits"] for r in done))
    result["cer_completed"] = result["edits"] / total if total else None
    for key in ["tts_ms", "asr_ms"]:
        times = sorted(r[key] for r in done)
        result[key] = {str(p): times[math.ceil(p * len(times) / 100) - 1] for p in (50, 95)} if times else {}
    print(result, flush=True)
    return dict(summary=result, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--questions", type=Path, help="UTF-8 JSON array of synthetic Mandarin prompts")
    args = parser.parse_args()
    questions = json.loads(args.questions.read_text(encoding="utf8")) if args.questions else QUESTIONS
    if (not isinstance(questions, list) or not questions or
            not all(isinstance(q, str) and 0 < len(q.strip()) <= 160 for q in questions)):
        parser.error("Expected a non-empty list of short questions")
    if args.output.exists():
        parser.error("Select a new output file")
    if not all(voice.available(m) for m in (voice.TTS, voice.ASR)):
        parser.error("Install optional models first")
    report = dict(synthetic=True, tts=voice.TTS, asr=voice.ASR, batches=[evaluate(n, questions) for n in [1, 4]])
    with args.output.open("x", encoding="utf8") as file:
        json.dump(report, file, ensure_ascii=False, indent=2)
        file.write("\n")
    if any(r.get("failure") or not r.get("text") for batch in report["batches"] for r in batch["rows"]):
        raise SystemExit(1)
