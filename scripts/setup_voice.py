"""Install pinned sherpa-onnx model data, or create a synthetic mic test on request."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import tarfile
import tempfile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
MODELS = [
    ("asr", "sherpa-onnx-whisper-small",
     "486a46afbb7ba798507190ffe02fea2dd726049af212e774537efac6afb210a6"),
    ("tts", "kokoro-int8-multi-lang-v1_1",
     "259c9c8bc906d6078e4e0570421885dabb68b539c2f970fcbb890a58eeaf3e9c"),
]


def install(base, kind, name, digest):
    dest = base / name
    if dest.exists():
        print(f"Keeping existing folder {dest}")
        return
    with tempfile.TemporaryDirectory(dir=base) as temporary:
        temp = Path(temporary)
        filename = name + ".tar.bz2"
        archive = base / filename
        if not archive.is_file():
            archive = temp / filename
            url = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/{kind}-models/{filename}"
            with urlopen(url, timeout=180) as source, archive.open("wb") as output:
                shutil.copyfileobj(source, output)
        with archive.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != digest:
                raise ValueError(f"Archive checksum mismatch: {filename}")
        required = ({"small-encoder.int8.onnx", "small-decoder.int8.onnx", "small-tokens.txt"}
                    if kind == "asr" else {"tokens.txt", "model.int8.onnx", "README.md", "voices.bin",
                                           "lexicon-zh.txt", "number-zh.fst", "LICENSE"})
        folder = temp / name
        folder.mkdir()
        with tarfile.open(archive, "r|bz2") as tar:
            for member in tar:
                basename = member.name.rpartition("/")[2]
                if not member.isfile() or basename not in required or member.name != name + "/" + basename:
                    continue
                with tar.extractfile(member) as source, (folder / basename).open("xb") as output:
                    shutil.copyfileobj(source, output)
                required.remove(basename)
        if required:
            raise ValueError(f"Missing files in {filename}: {required}")
        folder.rename(dest)


def smoke_test(out):
    import io
    import sys
    import wave
    import numpy as np

    sys.path.insert(0, str(ROOT / "backend"))
    from app import voice_api as voice

    raw = voice.synthesize("你哪里不舒服？这种情况持续多久了？", {"sex": "男", "age": 28})
    with wave.open(io.BytesIO(raw)) as wav:
        audio = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
        duration = len(audio) / wav.getframerate()

    def convert(rate):
        positions = np.arange(round(duration * rate)) * len(audio) / (duration * rate)
        return np.interp(positions, np.arange(len(audio)), audio).astype("<i2").tobytes()

    text = voice.transcribe(convert(16000))
    print("ASR:", text)
    if not ("不舒服" in text or "持续多久" in text):
        raise RuntimeError("Unexpected transcript for synthetic Mandarin question")
    if out:
        with Path(out).open("xb") as f, wave.open(f, "wb") as wav:
            wav.setparams((1, 2, 48000, 0, "NONE", "NONE"))
            wav.writeframes(convert(48000) + bytes(48000 * 2 * 2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", help="Optional new WAV for web/e2e/voice.mjs")
    args = parser.parse_args()
    base = Path(os.getenv("VOICE_MODEL_DIR") or ROOT / "local-only" / "voice")
    base.mkdir(parents=True, exist_ok=True)
    for model in MODELS:
        if model[0] == "asr" and os.getenv("VOICE_ASR") == "paraformer":
            if not (base / "sherpa-onnx-paraformer-zh-small-2024-03-09").is_dir():
                parser.error("Provide your licensed Paraformer files or unset VOICE_ASR for Whisper")
            continue
        install(base, *model)
    smoke_test(args.sample)
