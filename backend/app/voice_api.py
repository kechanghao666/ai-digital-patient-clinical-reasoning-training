"""Optional local Mandarin speech. Only /ask may commit the edited transcript."""
from __future__ import annotations

import io
import os
import threading
import wave
from collections import deque
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from .models import ActionKind

LEGACY_ASR = "sherpa-onnx-paraformer-zh-small-2024-03-09"
SENSE = "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17"
WHISPER = "sherpa-onnx-whisper-small"
ASR_FILES = ("small-encoder.int8.onnx", "small-decoder.int8.onnx", "small-tokens.txt")
TTS = "kokoro-int8-multi-lang-v1_1"
SAMPLE_RATE = 16000
MAX_BYTES = 30 * SAMPLE_RATE * 2


class InferenceQueue:
    """One model call at a time. Count the active call towards the queue limit."""

    def __init__(self, limit, wait_seconds):
        self.limit = limit
        self.wait_seconds = wait_seconds
        self.condition = threading.Condition()
        self.tickets = deque()

    def run(self, fn, *args):
        ticket = object()
        with self.condition:
            if len(self.tickets) >= self.limit:
                raise HTTPException(429, "语音服务忙，请稍后重试")
            self.tickets.append(ticket)
            if not self.condition.wait_for(lambda: self.tickets[0] is ticket, timeout=self.wait_seconds):
                self.tickets.remove(ticket)
                raise HTTPException(429, "语音服务忙，请稍后重试")
        try:
            return fn(*args)
        except Exception as exc:
            raise HTTPException(503, "语音处理失败，可继续文字问诊") from exc
        finally:
            with self.condition:
                self.tickets.popleft()
                self.condition.notify_all()


_queues = {"asr": InferenceQueue(8, 2), "tts": InferenceQueue(4, 20)}


def model_root():
    folder = Path(os.getenv("VOICE_MODEL_DIR") or Path(__file__).resolve().parents[2] / "local-only" / "voice")
    # Kaldi's Windows FST reader cannot open the non-ASCII absolute project path.
    if os.name == "nt" and folder.is_relative_to(Path.cwd()):
        return folder.relative_to(Path.cwd())
    return folder


def select_asr():
    choice = os.getenv("VOICE_ASR", "auto").strip().lower()
    if choice in ("", "auto"):
        # Existing offline installs can keep using Whisper without a download.
        if all((model_root() / SENSE / f).is_file() for f in ("tokens.txt", "model.int8.onnx")):
            return SENSE
        return WHISPER
    if choice not in {"paraformer", "sensevoice", "whisper"}:
        raise ValueError("VOICE_ASR must be auto, sensevoice, whisper or paraformer")
    return {"paraformer": LEGACY_ASR, "sensevoice": SENSE, "whisper": WHISPER}[choice]


ASR = select_asr()


def available(name):
    folder = model_root() / name
    files = list(ASR_FILES) if name == WHISPER else ["tokens.txt", "model.int8.onnx"]
    if name == TTS:
        files.extend(["voices.bin", "lexicon-zh.txt", "number-zh.fst"])
    return (os.getenv("VOICE_ENABLED", "1") != "0" and find_spec("sherpa_onnx") is not None
            and (name not in (WHISPER, SENSE) or find_spec("opencc") is not None)
            and all((folder / f).is_file() for f in files))


@lru_cache(maxsize=1)
def recognizer(folder):
    import sherpa_onnx as sherpa

    if folder.name == SENSE:
        return sherpa.OfflineRecognizer.from_sense_voice(
            model=str(folder / "model.int8.onnx"), tokens=str(folder / "tokens.txt"),
            language="zh", use_itn=False, num_threads=3)
    if folder.name == LEGACY_ASR:
        return sherpa.OfflineRecognizer.from_paraformer(
            paraformer=str(folder / "model.int8.onnx"), tokens=str(folder / "tokens.txt"), num_threads=2)
    encoder, decoder, tokens = (str(folder / file) for file in ASR_FILES)
    return sherpa.OfflineRecognizer.from_whisper(
        encoder=encoder, decoder=decoder, tokens=tokens, language="zh", num_threads=3)


@lru_cache(maxsize=1)
def synthesizer(folder):
    import sherpa_onnx as sherpa

    kokoro = sherpa.OfflineTtsKokoroModelConfig(
        model=str(folder / "model.int8.onnx"), voices=str(folder / "voices.bin"),
        tokens=str(folder / "tokens.txt"), lexicon=str(folder / "lexicon-zh.txt"), lang="zh")
    config = sherpa.OfflineTtsConfig(
        model=sherpa.OfflineTtsModelConfig(kokoro=kokoro, num_threads=3),
        rule_fsts=str(folder / "number-zh.fst"), max_num_sentences=1)
    return sherpa.OfflineTts(config)


@lru_cache(maxsize=1)
def simplified_chinese():
    from opencc import OpenCC

    return OpenCC("t2s")


def transcribe(pcm, *, model_name=None):
    import numpy as np

    audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
    if np.max(np.abs(audio)) < 0.005:
        return ""
    name = model_name or ASR
    if name == SENSE:
        # 100 ms of silence on each side protects utterance boundaries.
        audio = np.pad(audio, SAMPLE_RATE // 10)
    model = recognizer(model_root() / name)
    stream = model.create_stream()
    stream.accept_waveform(SAMPLE_RATE, audio)
    model.decode_stream(stream)
    text = stream.result.text.strip()
    return text if name == LEGACY_ASR else simplified_chinese().convert(text)


def synthesize(answer, profile, clinical_state=None):
    import numpy as np

    # Kokoro 1.1 zh. Only public characteristics can affect delivery.
    age = profile.get("age") or 40
    speaker = (47 if age < 40 else 44) if profile.get("sex") == "女" else (65 if age < 40 else 84)
    speed = 0.92 if age >= 65 else 1.0
    if clinical_state in {"deteriorating", "deteriorated"}:
        speed *= 0.93
    audio = synthesizer(model_root() / TTS).generate(answer, sid=speaker, speed=speed)
    if not len(audio.samples):
        raise ValueError("empty audio")
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, audio.sample_rate, 0, "NONE", "NONE"))
        wav.writeframes((np.clip(audio.samples, -1, 1) * 32767).astype("<i2").tobytes())
    return out.getvalue()


def infer(kind, fn, *args):
    return _queues[kind].run(fn, *args)


def build_router(get_state, current_owner, get_profile):
    router = APIRouter(prefix="/api/sessions/{session_id}/voice")

    @router.get("")
    def capabilities(session_id: str, owner: str = Depends(current_owner)):
        state = get_state(session_id, owner)
        return {"asr": not state.sealed and available(ASR), "tts": available(TTS)}

    @router.post("/transcribe")
    async def draft(session_id: str, request: Request, response: Response, owner: str = Depends(current_owner)):
        state = await run_in_threadpool(get_state, session_id, owner)
        if state.sealed:
            raise HTTPException(409, "本次训练已提交")
        if not available(ASR):
            raise HTTPException(503, "尚未启用语音识别")
        if request.headers.get("content-type") != "audio/pcm":
            raise HTTPException(415, "需要 16 kHz 单声道 PCM16LE")
        pcm = bytearray()
        async for part in request.stream():
            if len(pcm) + len(part) > MAX_BYTES:
                raise HTTPException(413, "每次最多录制 30 秒")
            pcm.extend(part)
        if len(pcm) < 6400 or len(pcm) % 2:
            raise HTTPException(422, "录音过短或格式有误，请重新录制")
        text = await run_in_threadpool(infer, "asr", transcribe, pcm)
        if not text:
            raise HTTPException(422, "没听清，请重说或输入文字")
        response.headers["Cache-Control"] = "no-store"
        return {"text": text}

    @router.get("/answers/{event_id}")
    def speak(session_id: str, event_id: str, owner: str = Depends(current_owner)):
        state = get_state(session_id, owner)
        event = next((e for e in state.events if e.event_id == event_id and e.action == ActionKind.ASK), None)
        answer = event.result.get("answer") if event else None
        if not isinstance(answer, str) or not answer.strip():
            raise HTTPException(404, "未找到患者回答")
        if not available(TTS):
            raise HTTPException(503, "尚未启用患者语音")
        audio = infer("tts", synthesize, answer, get_profile(state), event.state_after.get("clinical_state"))
        return Response(audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})

    return router
