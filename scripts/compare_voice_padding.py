"""Paired synthetic audio comparison. No student recordings or network access."""
import argparse
import hashlib
import io
import json
import re
import wave
from pathlib import Path

import numpy as np
import sherpa_onnx

if __package__:
    from .eval_voice import QUESTIONS, distance, voice
else:
    from eval_voice import QUESTIONS, distance, voice


def sample(i, text=None):
    text = text or QUESTIONS[i]
    profile = {"sex": ("女", "男")[i % 2], "age": (26, 70)[i // 2 % 2]}
    data = voice.infer("tts", voice.synthesize, text, profile)
    with wave.open(io.BytesIO(data)) as audio:
        samples = np.frombuffer(audio.readframes(audio.getnframes()), dtype="<i2")
        positions = np.arange(0, len(samples), audio.getframerate() / voice.SAMPLE_RATE)
        pcm = np.interp(positions, np.arange(len(samples)), samples).astype("<i2").tobytes()
    return pcm


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--token-limit", action="store_true",
                        help="Compare default vs 10 tokens/s at default padding")
    args = parser.parse_args()
    if args.output.exists() or not voice.available(voice.WHISPER):
        parser.error("Need new output path and Whisper models")
    folder = voice.model_root() / voice.WHISPER
    encoder, decoder, tokens = [str(folder / f) for f in voice.ASR_FILES]
    models = {n: sherpa_onnx.OfflineRecognizer.from_whisper(
        encoder=encoder, decoder=decoder, tokens=tokens, language="zh", num_threads=3, tail_paddings=n)
        for n in ((-1,) if args.token_limit else (-1, 100))}
    if args.token_limit:
        models["10tps"] = models[-1]
    rows = []
    for i, reference in enumerate(QUESTIONS):
        pcm = sample(i)
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        row = dict(reference=reference, sha256=hashlib.sha256(pcm).hexdigest())
        for n in (list(models) if i % 2 else reversed(models)):
            model = models[n]
            stream = model.create_stream()
            if n == "10tps":
                stream.set_option("max_tokens_per_second", "10")
                if stream.get_option("max_tokens_per_second") != "10":
                    raise ValueError("Whisper stream did not retain the requested limit")
            stream.accept_waveform(voice.SAMPLE_RATE, samples)
            model.decode_stream(stream)
            text = voice.simplified_chinese().convert(stream.result.text.strip())
            row[str(n)] = dict(text=text, edits=distance(reference, re.sub(r"[\s，。？！,.?!]", "", text)))
        rows.append(row)
        print(i + 1, flush=True)
    summary = {str(n): dict(exact=sum(r[str(n)]["edits"] == 0 for r in rows),
                            edits=sum(r[str(n)]["edits"] for r in rows)) for n in models}
    with args.output.open("x", encoding="utf8") as out:
        json.dump(dict(synthetic=True, comparison="token_limit" if args.token_limit else "padding",
                       chars=sum(map(len, QUESTIONS)), summary=summary, rows=rows),
                  out, ensure_ascii=False, indent=2)
    print(summary)


if __name__ == "__main__":
    main()
