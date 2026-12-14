"""Speech drafts are transient. Only confirmed questions affect a training."""
from app import voice_api as voice
from test_cases_config import Api


def test_voice_draft_edit_replay_and_seal(tmp_path, monkeypatch):
    api = Api(tmp_path, monkeypatch)
    sid = api.start("CASE-001")
    url = f"/api/sessions/{sid}/voice"
    monkeypatch.setattr(voice, "available", lambda _: True)
    monkeypatch.setattr(voice, "transcribe", lambda _: "你哪里不舒服")
    calls = []
    monkeypatch.setattr(voice, "synthesize", lambda answer, profile, clinical: calls.append((answer, profile, clinical)) or b"wav")
    headers = {**api.headers, "Content-Type": "audio/pcm"}
    before = api.state(sid)
    response = api.client.post(url + "/transcribe", content=bytes(16000), headers=headers)
    assert response.json() == {"text": "你哪里不舒服"}
    assert api.state(sid) == before
    event = api.ask(sid, "请问您胸痛多久了？")
    recorded = api.state(sid)["events"][-1]
    assert recorded["intent"] == "请问您胸痛多久了？"
    audio = url + "/answers/" + event
    assert api.client.get(audio, headers={"X-Owner-Id": "demo-else"}).status_code == 404
    other = api.start("CASE-002")
    assert api.client.get(audio.replace(sid, other), headers=api.headers).status_code == 404
    waited = api.wait(sid, 5)
    assert api.client.get(url + "/answers/" + waited, headers=api.headers).status_code == 404
    assert not calls
    api.seal_and_score(sid)
    sealed = api.state(sid)
    assert api.client.post(url + "/transcribe", content=bytes(16000), headers=headers).status_code == 409
    response = api.client.get(audio, headers=api.headers)
    assert response.content == b"wav" and response.headers["cache-control"] == "no-store"
    assert calls[0][0] == recorded["result"]["answer"]
    assert set(calls[0][1]) == {"age", "sex"}
    assert calls[0][2] == recorded["state_after"]["clinical_state"]
    assert api.state(sid) == sealed


def test_voice_unavailable_invalid_and_silent_input(tmp_path, monkeypatch):
    api = Api(tmp_path, monkeypatch)
    sid = api.start("CASE-001")
    url = f"/api/sessions/{sid}/voice"
    headers = {**api.headers, "Content-Type": "audio/pcm"}
    monkeypatch.setenv("VOICE_ENABLED", "0")
    assert api.client.get(url, headers=headers).json() == {"asr": False, "tts": False}
    assert api.client.post(url + "/transcribe", headers=headers, content=bytes(8000)).status_code == 503
    monkeypatch.setattr(voice, "available", lambda _: True)
    assert api.client.post(url + "/transcribe", headers=api.headers, content=b"text").status_code == 415
    for size, expected in [(1, 422), (8001, 422), (8000, 422), (960002, 413)]:
        res = api.client.post(url + "/transcribe", headers=headers, content=bytes(size))
        assert res.status_code == expected
    assert not api.state(sid)["events"]


def test_voice_queue_rejects_overload_and_recovers_after_timeout_and_failure():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    import pytest
    from fastapi import HTTPException

    entered, release = Event(), Event()

    def stalled():
        entered.set()
        assert release.wait(5)
        raise ValueError("synthetic model failure")

    queue = voice.InferenceQueue(2, 0.05)
    with ThreadPoolExecutor(1) as pool:
        job = pool.submit(queue.run, stalled)
        try:
            assert entered.wait(2)
            with pytest.raises(HTTPException) as timed_out:
                queue.run(lambda: pytest.fail("timed-out job ran"))
            assert timed_out.value.status_code == 429
            queue.limit = 1
            with pytest.raises(HTTPException) as full:
                queue.run(lambda: pytest.fail("overflow job ran"))
            assert full.value.status_code == 429
        finally:
            release.set()
        with pytest.raises(HTTPException) as failed:
            job.result()
        assert failed.value.status_code == 503
    assert queue.run(lambda: "recovered") == "recovered"
