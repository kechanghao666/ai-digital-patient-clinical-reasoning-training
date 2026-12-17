"""Direct Spark adapter. No tenant, tool proxy, or unrestricted patient generation."""
import hashlib
import json
import re
import time

import httpx

from ..adapters import PatientSelection
from ..spark_bridge import verified_completion
from .nexent_client import NexentError
from .selected_models import CHAT, MAAS_HOST


def choose(settings, instruction, choices, *, multiple=False):
    if not settings.spark_key or not choices:
        raise NexentError("unavailable", "缺少星火直连配置或候选项")
    prompt = instruction + "\n" + "\n".join(f"{i}：{s}" for i, s in enumerate(choices, 1))
    started = time.monotonic()
    try:
        response = httpx.post(MAAS_HOST + "/v1/responses", headers={
            "Authorization": "Bearer " + settings.spark_key,
        }, json=dict(model=CHAT, input=prompt, store=False, reasoning={"effort": "none"}),
            timeout=httpx.Timeout(settings.total_timeout_s, connect=settings.connect_timeout_s),
            trust_env=False)
        response.raise_for_status()
        data = response.json()
        text, usage = verified_completion(data, "none")
        text = text.strip()
        if not isinstance(data["id"], str) or not data["id"].strip() or len(data["id"]) > 256:
            raise ValueError()
        receipt = hashlib.sha256(data["id"].encode("utf8")).hexdigest()
        if not re.fullmatch(r"[1-9][0-9]*(?:\s*[,，、]\s*[1-9][0-9]*)*", text):
            raise NexentError("invalid_selection", "星火返回的编号格式不正确")
        ids = [int(n)-1 for n in re.split("[,，、]", text)]
        if max(ids) >= len(choices) or len(set(ids)) != len(ids) or (not multiple and len(ids) != 1):
            raise NexentError("invalid_selection", "星火返回的编号不在选项范围内")
        trace = dict(real_platform=True, provider="spark", model=CHAT, provider_request_id=receipt,
                     elapsed_ms=round((time.monotonic()-started)*1000), effort="none")
        if isinstance(usage, dict) and type(usage.get("total_tokens")) is int:
            trace["total_tokens"] = usage["total_tokens"]
        return ids, trace
    except httpx.TimeoutException:
        raise NexentError("timeout", "星火直连超时") from None
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        kind = "auth" if status in (401, 403) else "conflict" if status == 429 else "unavailable"
        raise NexentError(kind, "星火服务拒绝请求", http_status=status) from None
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
        raise NexentError("unavailable", "未收到有效的星火回执") from None


class SparkPatientAdapter:
    def __init__(self, settings):
        self.settings = settings

    def select_facts(self, turn):
        selected, trace = choose(self.settings,
            "从授权事实中选出回应患者本轮问诊所需的编号。已限定范围，至少选择一个，复合问题选全。"
            "只输出数字编号，多个用英文逗号分隔，不输出解释。问诊：" + json.dumps(turn.question, ensure_ascii=False),
            [fact.content for fact in turn.candidates], multiple=True)
        return PatientSelection([turn.candidates[i].fact_id for i in selected], "spark", trace)
