from __future__ import annotations

import base64
import binascii
import io
import re

import httpx
from PIL import Image, UnidentifiedImageError

from .config import IntegrationSettings
from .selected_models import TEACHER_MODELS


class OcrError(Exception):
    """Raised when the OCR service is not configured or the call fails.

    Carries a short machine-readable reason; never the credential itself.
    """

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


# A teacher may only hand the service a small synthetic teaching checklist; anything larger is
# rejected before the call so the endpoint cannot be abused as a general-purpose file proxy.
# The limit applies to the DECODED bytes, not the base64 text.
_MAX_IMAGE_BYTES = 2 * 1024 * 1024
# The declared type (data URL prefix) must match what the bytes actually decode to.
_DECLARED_FORMATS = {
    "data:image/png;base64,": "PNG",
    "data:image/jpeg;base64,": "JPEG",
    "data:image/webp;base64,": "WEBP",
}


def validate_image_data_url(image_data_url: str) -> str:
    """Return the data URL only if it survives strict checking; raise OcrError otherwise.

    Strict checks, in order: declared type is one we accept; the base64 payload decodes
    (validate=True rejects stray characters); the decoded image is at most 2 MiB; the bytes
    really parse as an image; and the parsed format matches the declared one. Nothing here
    touches the network, so a rejected image costs zero upstream calls.
    """
    if not isinstance(image_data_url, str):
        raise OcrError("ocr_invalid_image")
    declared = next((f for prefix, f in _DECLARED_FORMATS.items() if image_data_url.startswith(prefix)), None)
    if declared is None:
        raise OcrError("ocr_invalid_image")
    payload = image_data_url.split(",", 1)[1]
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise OcrError("ocr_invalid_image") from exc
    if len(raw) > _MAX_IMAGE_BYTES:
        raise OcrError("ocr_image_too_large")
    try:
        with Image.open(io.BytesIO(raw)) as image:
            image.verify()
            actual_format = image.format
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise OcrError("ocr_invalid_image") from exc
    if actual_format != declared:
        raise OcrError("ocr_image_format_mismatch")
    return image_data_url


CHECKLIST_PROMPT = "请识别图片中的全部文字。表格按行输出，每行各列用制表符分隔，空白或遮挡处保留空列。保持原始数字、单位和顺序，不添加解释。"


TABLE_PROMPT = "Table Recognition:"


def _is_grid(image_data_url: str) -> bool:
    """Only switch modes for a full-frame ruled table, not a page with a table on it."""
    try:
        with Image.open(io.BytesIO(base64.b64decode(image_data_url.split(",", 1)[1]))) as image:
            if image.width * image.height > 12_000_000 or min(image.size) < 64:
                return False
            gray = image.convert("L")
    except (OSError, ValueError) as exc:
        raise OcrError("ocr_invalid_image") from exc
    for size, length in [((1, gray.height), gray.height), ((gray.width, 1), gray.width)]:
        levels = gray.resize(size, Image.Resampling.BOX).tobytes()
        lines = [i for i, level in enumerate(levels) if level < 100 and (not i or levels[i-1] >= 100)]
        if len(lines) < 3 or lines[0] > length * 0.05 or lines[-1] < length * 0.95:
            return False
    return True


def table_text(content: str) -> str:
    """Render Paddle's simple OTSL rows; never guess the layout of merged cells."""
    content = content.strip()
    if not content.endswith("<nl>"):
        raise OcrError("ocr_bad_response")
    rows = []
    for line in content[:-4].split("<nl>"):
        cells = re.split(r"<([fe]cel)>", line.strip())
        if cells[0] or len(cells) < 5:
            raise OcrError("ocr_bad_response")
        row = []
        for kind, value in zip(cells[1::2], cells[2::2], strict=True):
            value = " ".join(value.split())
            if (kind == "ecel") != (not value) or re.search(r"<[^>]+>|\|", value):
                raise OcrError("ocr_bad_response")
            row.append(value)
        if rows and len(row) != len(rows[0]):
            raise OcrError("ocr_bad_response")
        rows.append(row)
    if len(rows) < 2 or not any(any(row) for row in rows):
        raise OcrError("ocr_bad_response")
    return "\n".join(" | ".join(row) for row in rows)


def checklist_payload(model: str, image_data_url: str, prompt: str = CHECKLIST_PROMPT) -> dict:
    if model == TEACHER_MODELS["OCR_MODEL"] and prompt == CHECKLIST_PROMPT and _is_grid(image_data_url):
        prompt = TABLE_PROMPT
    body = {"model": model, "messages": [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": image_data_url}},
        {"type": "text", "text": prompt},
    ]}]}
    if model == TEACHER_MODELS["OCR_MODEL"]:
        body["temperature"] = 0
    return body


class OcrClient:
    """Read-only OCR client used only for the teacher-side checklist text draft.

    Sends the image to the OpenAI-compatible chat endpoint and returns the transcription as a
    plain string. It never writes anything: the draft is returned to the teacher for manual
    checking and never becomes a case fact or a scoring input.
    """

    def __init__(self, settings: IntegrationSettings):
        self.settings = settings

    @property
    def enabled(self) -> bool:
        return self.settings.ocr_enabled

    def extract_draft(self, image_data_url: str) -> str:
        """Return the transcription of the image; never an empty or fabricated completion."""
        if not self.enabled:
            raise OcrError("ocr_unconfigured")
        validate_image_data_url(image_data_url)
        payload = checklist_payload(self.settings.ocr_model, image_data_url)
        try:
            resp = httpx.post(
                self.settings.ocr_base_url,
                json=payload,
                headers={"Authorization": f"Bearer {self.settings.ocr_api_key}"},
                timeout=30.0,
            )
        except httpx.HTTPError as exc:
            raise OcrError("ocr_network_error") from exc
        if resp.status_code != 200:
            raise OcrError("ocr_http_error")
        try:
            body = resp.json()
            if not isinstance(body, dict) or body.get("model") != self.settings.ocr_model:
                raise ValueError("unexpected OCR response or model")
            if not isinstance(body.get("choices"), list) or len(body["choices"]) != 1:
                raise ValueError("expected one OCR draft")
            choice = body["choices"][0]
            if not isinstance(choice, dict) or choice.get("finish_reason") != "stop":
                raise ValueError("incomplete OCR response")
            content = choice["message"]["content"]
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            raise OcrError("ocr_bad_response") from exc
        if not isinstance(content, str) or not content.strip():
            raise OcrError("ocr_bad_response")
        return table_text(content) if payload["messages"][0]["content"][1]["text"] == TABLE_PROMPT else content
