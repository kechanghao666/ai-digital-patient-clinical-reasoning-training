"""Local Nexent adapter for the two text-only clinical code agents."""
import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.integration.selected_models import CHAT, MAAS_HOST

LEVELS = ("none", "low", "high")


def translate(body):
    level = body.get("reasoning_effort")
    messages = body.get("messages")
    # Nexent 2.8.4's connectivity probe omits role-specific overrides.
    if level is None and messages == [{"role": "user", "content": "Hello"}]:
        level = "none"
    if body.get("model") != CHAT or level not in LEVELS or body.get("tools"):
        raise ValueError("expected a text agent, selected model and explicit effort")
    if not isinstance(messages, list) or not messages:
        raise ValueError("empty input")
    inputs = []
    for message in messages:
        role = message.get("role")
        content = message.get("content")
        if isinstance(content, list):
            if not all(isinstance(p, dict) and p.get("type") == "text" and
                       isinstance(p.get("text"), str) for p in content):
                raise ValueError("only text is supported")
            content = "\n".join(p["text"] for p in content)
        if role not in ("system", "assistant", "user") or not isinstance(content, str):
            raise ValueError("invalid text message")
        inputs.append(dict(role=role, content=content))
    payload = dict(model=CHAT, input=inputs, store=False, reasoning={"effort": level})
    for field in ("temperature", "top_p", "max_tokens"):
        if field in body and body[field] is not None:
            payload["max_output_tokens" if field == "max_tokens" else field] = body[field]
    if messages == [{"role": "user", "content": "Hello"}] and body.get("max_tokens") == 5:
        payload["max_output_tokens"] = 128
    return payload


def compact_feedback(payload):
    """For the first compact feedback call, let Spark write text, not Python."""
    messages = payload["input"]
    if (len(messages) != 2 or messages[0]["role"] != "system" or messages[1]["role"] != "user"
            or "submit_feedback" not in messages[0]["content"]):
        return None
    user = messages[1]["content"]
    if "【系统回合】训练已封存。" not in user or "use_stage_basis=True" not in user:
        return None
    start = user.find('{"环节":')
    match = re.search(r"turn_token 为 ([0-9a-f]{16}\.[0-9a-f]{32})。", user)
    if start < 0 or not match:
        return None
    snapshot, _ = json.JSONDecoder().raw_decode(user[start:])
    if list(snapshot["环节"]) != list(STAGES):
        raise ValueError("unexpected rubric")
    return match[1], snapshot


STAGES = ("病史采集", "检查选择", "鉴别诊断", "诊断", "治疗")


def feedback_prompt(snapshot):
    # Only ask for the teaching decision. Evidence and scores stay local.
    gaps = {stage: [item.get("已取得与待追问") or item["缺口"]
                    for item in snapshot["环节"][stage] if item.get("缺口")]
            for stage in STAGES}
    focus = {stage: values for stage, values in gaps.items() if values}
    return [{"role": "user", "content": (
        "给临床模拟训练挑一个最优先复练的教学环节，只返回环节名称，不要解释。"
        "如果没有缺口，选一个适合巩固的环节。仅依据以下数据："
        + json.dumps(focus or list(STAGES), ensure_ascii=False))}]


def feedback_action(text, snapshot, token):
    selected = text.strip().strip("。").strip()
    stages = snapshot["环节"]
    missing = {stage for stage in STAGES if any(item.get("缺口") for item in stages[stage])}
    if selected not in (missing or STAGES):
        raise ValueError("invalid focus")
    items = []
    for stage in STAGES:
        entries = stages[stage]
        got = sum(e["得分"] for e in entries)
        total = sum(e["满分"] for e in entries)
        gaps = [e.get("已取得与待追问") or e["缺口"] for e in entries if e.get("缺口")]
        comment = f"本环节得分 {got:g}/{total:g}。"
        if gaps:
            comment += "；".join(gaps) + "。"
        if stage == "治疗":
            for action in snapshot["封存记录"]["治疗依据"]:
                exams = "、".join(e["检查"] for e in action["相关已回报检查"])
                if exams:
                    comment += exams + "已回报→"
                comment += action["处置"] + "：" + action["执行状态"] + "。"
        suggestion = "对照回放补齐上述记录。" if gaps else "回放本环节，复核证据和操作顺序。"
        if stage == selected:
            suggestion = "优先复练本环节。" + suggestion
        if len(comment) > 600 or "<" in comment or ">" in comment:
            raise ValueError("invalid feedback text")
        items.append(dict(stage=stage, comment=comment, improvement=suggestion))
    return (f"<code>print(submit_feedback(turn_token={token!r}, "
            f"items={items!r}, use_stage_basis=True))</code>")


def verified_completion(result, level):
    if (result.get("status") != "completed" or result.get("model") != CHAT
            or (result.get("reasoning") or {}).get("effort") != level):
        raise ValueError("unverified model, status or effort")
    text = "".join(part["text"] for item in result["output"] if item["type"] == "message"
                   for part in item["content"] if part["type"] == "output_text")
    if not text.strip():
        raise ValueError("empty output")
    usage = result["usage"]
    return text, dict(prompt_tokens=usage["input_tokens"], completion_tokens=usage["output_tokens"],
                      total_tokens=usage["total_tokens"])


def completion(text, usage, stream):
    common = dict(id="chatcmpl-" + secrets.token_hex(12), created=int(time.time()), model=CHAT)
    message = dict(role="assistant", content=text)
    if not stream:
        return dict(**common, object="chat.completion", usage=usage,
                    choices=[dict(index=0, message=message, finish_reason="stop")])

    def chunks():
        for delta, reason in ((message, None), ({}, "stop")):
            event = dict(**common, object="chat.completion.chunk",
                         choices=[dict(index=0, delta=delta, finish_reason=reason)])
            if reason:
                event["usage"] = usage
            yield "data: " + json.dumps(event) + "\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(chunks(), media_type="text/event-stream")


def create_app():
    provider = os.environ["PHASE2_API_KEY"]
    local = os.environ["SPARK_BRIDGE_KEY"]
    receipts = Path(os.environ["SPARK_BRIDGE_RECEIPTS"])
    if not provider.strip() or len(local) < 32 or local == provider:
        raise ValueError("use a separate local bridge credential")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.post("/v1/chat/completions")
    async def chat(request: Request):
        if not secrets.compare_digest(request.headers.get("authorization", "").encode(),
                                      ("Bearer " + local).encode()):
            raise HTTPException(401)
        body = await request.json()
        try:
            payload = translate(body)
        except (AttributeError, TypeError, ValueError):
            raise HTTPException(422, "unsupported model, prompt or effort") from None
        level = payload["reasoning"]["effort"]
        # Log only the hash of the non-secret turn identifier, never message contents.
        markers = set(re.findall(r"\b([0-9a-f]{16})\.", "\n".join(
            m["content"] for m in payload["input"] if m["role"] == "user")))
        row = dict(requested=level, verified=False, start_ms=time.time_ns() // 1_000_000)
        if len(markers) == 1:
            row["turn"] = hashlib.sha256(markers.pop().encode()).hexdigest()[:16]
        async def invoke(client, data, rec):
            try:
                response = await client.post(MAAS_HOST + "/v1/responses", json=data,
                                             headers={"Authorization": "Bearer " + provider})
                rec["http"] = response.status_code
                response.raise_for_status()
                result = response.json()
                detail = result.get("usage") or {}
                rec.update(output_tokens=detail.get("output_tokens"),
                           reasoning_tokens=(detail.get("output_tokens_details") or {}).get("reasoning_tokens"))
                text, usage = verified_completion(result, level)
                rec.update(verified=True, returned=result["reasoning"]["effort"], model=result["model"],
                           tokens=usage["total_tokens"])
                return text, usage
            finally:
                rec["end_ms"] = time.time_ns() // 1_000_000
                with receipts.open("a", encoding="utf8") as log:
                    print(json.dumps(rec), file=log)

        try:
            compact = compact_feedback(payload) if level != "none" else None
            async with httpx.AsyncClient(trust_env=False, timeout=43) as client:
                if compact:
                    ticket, snapshot = compact
                    payload["input"] = feedback_prompt(snapshot)
                    row["task"] = "practice_focus"
                text, usage = await invoke(client, payload, row)
                if compact:
                    text = feedback_action(text, snapshot, ticket)
            return completion(text, usage, body.get("stream"))
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
            raise HTTPException(502, "unverified Responses completion") from None

    return app
