import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.spark_bridge import CHAT, create_app, translate, verified_completion


@pytest.fixture
def result():
    return dict(status="completed", model=CHAT, reasoning=dict(effort="low"),
                output=[dict(type="reasoning", text="internal"),
                        dict(type="message", content=[dict(type="output_text", text="answer")])],
                usage=dict(input_tokens=5, output_tokens=6, total_tokens=11))


@pytest.mark.parametrize("change", [
    {"model": "another"}, {"reasoning": {"effort": "high"}}, {"status": "incomplete"},
    {"reasoning": None}, {"output": []},
])
def test_requires_complete_matching_receipt(result, change):
    with pytest.raises(ValueError):
        verified_completion({**result, **change}, "low")


def test_health_probe_does_not_set_training_effort():
    request = dict(model=CHAT, messages=[dict(role="user", content="Hello")], max_tokens=5)
    assert translate(request)["max_output_tokens"] > 5
    request["messages"][0]["content"] = "有高血压吗？"
    with pytest.raises(ValueError):
        translate(request)


def test_agent_stream_and_private_receipt(tmp_path, monkeypatch, result):
    log = tmp_path / "receipts.jsonl"
    monkeypatch.setenv("SPARK_BRIDGE_RECEIPTS", str(log))
    monkeypatch.setenv("SPARK_BRIDGE_KEY", "a"*32)
    monkeypatch.setenv("PHASE2_API_KEY", "synthetic")
    called = []

    async def post(self, url, json, headers):
        called.append(json)
        return httpx.Response(200, json=result, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    body = dict(model=CHAT, stream=True, reasoning_effort="low",
                messages=[dict(role="user", content="abcdef1234567890.private")])
    with TestClient(create_app()) as client:
        path = "/v1/chat/completions"
        assert client.post(path, json=body).status_code == 401
        response = client.post(path, json=body, headers={"Authorization": "Bearer " + "a"*32})
    assert len(called) == 1 and called[0]["reasoning"] == {"effort": "low"}
    assert response.status_code == 200 and "answer" in response.text
    assert "internal" not in response.text and response.text.endswith("[DONE]\n\n")
    raw = log.read_text()
    assert "private" not in raw and "abcdef1234567890" not in raw and "answer" not in raw
    assert json.loads(raw)["returned"] == "low"


def test_feedback_preserves_stage_order_without_forwarding_ticket(tmp_path, monkeypatch, result):
    from app.spark_bridge import STAGES
    log = tmp_path / "receipts.jsonl"
    monkeypatch.setenv("SPARK_BRIDGE_RECEIPTS", str(log))
    monkeypatch.setenv("SPARK_BRIDGE_KEY", "a"*32)
    monkeypatch.setenv("PHASE2_API_KEY", "synthetic")
    ticket = "b"*16 + "." + "c"*32
    snapshot = {"环节": {stage: [] for stage in STAGES}, "封存记录": {"治疗依据": []}}
    body = dict(model=CHAT, reasoning_effort="low", messages=[
        dict(role="system", content="submit_feedback"),
        dict(role="user", content="【系统回合】训练已封存。" + json.dumps(snapshot, ensure_ascii=False)
             + " use_stage_basis=True turn_token 为 " + ticket + "。")])
    calls = []

    async def post(self, url, json, headers):
        assert ticket not in str(json)
        calls.append(json)
        result["output"][1]["content"][0]["text"] = "病史采集"
        return httpx.Response(200, json=result, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    with TestClient(create_app()) as client:
        r = client.post("/v1/chat/completions", json=body, headers={"Authorization": "Bearer " + "a"*32})
    assert r.status_code == 200 and len(calls) == 1
    action = r.json()["choices"][0]["message"]["content"]
    assert ticket in action and action.count("submit_feedback(") == 1
    assert all(stage in action for stage in STAGES)
    assert ticket not in log.read_text(encoding="utf8")



def test_focus_must_match_gap_and_keep_treatment_timeline():
    from app.spark_bridge import STAGES, feedback_action
    snapshot = {"环节": {stage: [] for stage in STAGES}, "封存记录": {"治疗依据": [
        {"处置": "动作一", "执行状态": "未见执行记录", "相关已回报检查": [{"检查": "检查一"}]}
    ]}}
    snapshot["环节"]["病史采集"].append({"得分": 0, "满分": 1, "缺口": "部分完成",
                                       "已取得与待追问": "时间已取得，仍需追问诱因"})
    with pytest.raises(ValueError):
        feedback_action("诊断", snapshot, "test")
    action = feedback_action("病史采集", snapshot, "test")
    assert action.count("优先复练") == 1 and "时间已取得，仍需追问诱因" in action
    assert "检查一已回报→动作一：未见执行记录" in action
