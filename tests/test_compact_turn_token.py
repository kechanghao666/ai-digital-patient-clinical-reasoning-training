"""Compact turn credential and single-protocol query (O10 latency).

O10 release-24 on 5511eac: 21/24 single-attempt turns spent 3.7-7.3 s streaming 71-89 chunks
between model_attempt_control begin and commit, and 3/24 rolled back and regenerated (~168
chunks). The model copies the turn token verbatim, so the former 65-character mixed-case token
was a large share of the generated action. These tests pin the shorter token, its entropy and
legacy compatibility, and the single query's one-action boundary.
"""
from __future__ import annotations

import hashlib
import json
import re
import time

import pytest

from app.integration import turns as turn_states
from app.integration.patient_adapter import _build_single_query
from app.integration.turns import TOKEN_ID_BYTES, TOKEN_SECRET_BYTES, TurnError, TurnStore
from app.models import Fact


def _issue(store: TurnStore, session: str = "s1"):
    return store.issue(
        kind=turn_states.PATIENT, owner_id="o", session_id=session, case_id="C", case_version=1,
        request_id="r", state_version=0, question="q", candidate_fact_ids=["f1"],
    )


def test_token_is_compact_lowercase_hex_with_128_bit_secret(tmp_path):
    store = TurnStore(tmp_path / "t.db")
    turn, token = _issue(store)
    assert re.fullmatch(r"[0-9a-f]{16}\.[0-9a-f]{32}", token)
    assert TOKEN_ID_BYTES * 8 == 64 and TOKEN_SECRET_BYTES * 8 == 128
    assert len(token) == 49 < 65
    assert token.split(".")[0] == turn.turn_id
    assert store.resolve(token, kind=turn_states.PATIENT).turn_id == turn.turn_id


def test_token_secret_is_verified_and_wrong_secret_rejected(tmp_path):
    store = TurnStore(tmp_path / "t.db")
    _, token = _issue(store)
    turn_id, _, secret = token.partition(".")
    forged = f"{turn_id}.{'0' * len(secret)}" if secret != "0" * len(secret) else f"{turn_id}.{'1' * len(secret)}"
    with pytest.raises(TurnError) as exc:
        store.resolve(forged, kind=turn_states.PATIENT)
    assert exc.value.code == "invalid_token" and exc.value.turn_id is None


def test_ids_unique_and_supersede_still_applies(tmp_path):
    store = TurnStore(tmp_path / "t.db")
    tokens = [_issue(store, session=f"s{i}")[1] for i in range(200)]
    assert len({t.split(".")[0] for t in tokens}) == 200
    first, second = _issue(store, "same")[1], _issue(store, "same")[1]
    with pytest.raises(TurnError) as exc:
        store.resolve(first, kind=turn_states.PATIENT)
    assert exc.value.code == "turn_cancelled"
    assert store.resolve(second, kind=turn_states.PATIENT).status == turn_states.OPEN


def test_legacy_long_token_rows_still_resolve(tmp_path):
    store = TurnStore(tmp_path / "t.db")
    legacy_id, legacy_secret = "a" * 32, "Legacy_Secret-Token-urlsafe-24bytesXYZ"
    now = time.time()
    with store._connect() as connection:
        connection.execute(
            "INSERT INTO turns(turn_id, secret_hash, kind, owner_id, session_id, case_id, case_version, "
            "request_id, state_version, question, candidates_json, status, expires_at, created_at, mode) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (legacy_id, hashlib.sha256(legacy_secret.encode()).hexdigest(), turn_states.PATIENT, "o", "s9",
             "C", 1, "r", 0, "q", "[]", turn_states.OPEN, now + 60, now, "nexent"),
        )
    assert store.resolve(f"{legacy_id}.{legacy_secret}", kind=turn_states.PATIENT).turn_id == legacy_id


def _fact(fact_id: str, field: str, content: str) -> Fact:
    return Fact(fact_id=fact_id, field=field, content=content, disclosure_triggers=["x"])


def test_single_query_has_one_action_boundary_and_compact_payload():
    token = "0123456789ab.0123456789abcdef0123"
    query = _build_single_query(
        "以前做过手术吗？", token, (_fact("f_allergy", "过敏史", "没有药物过敏，也没做过手术。"),)
    )
    assert query.startswith("【系统回合】")
    assert '{"question":"以前做过手术吗？","candidates":[{"id":"f_allergy"' in query
    assert ", " not in query.split("\n")[1]  # compact separators in the data line
    assert query.count(token) == 1
    assert "<code>print(submit_fact_selection(" in query
    assert 'fact_ids=["候选ID"]' in query
    assert "到闭合代码标签立即结束本条回复" in query
    assert "严禁同轮拼接完成标签" in query


@pytest.mark.parametrize(("question", "expected"), [
    ("咳嗽有痰吗？", {"f_cough": "咳黄绿色的痰。"}),
    ("有没有胸痛？", {"f_cough": "咳得厉害时右侧胸口痛。"}),
    ("咳嗽、头痛吗？", {"f_cough": "咳黄绿色的痰。", "f_ros": "没有头痛。"}),
    ("咳嗽咳痰吗？有没有胸痛？", {"f_cough": "咳黄绿色的痰，咳得厉害时右侧胸口痛。"}),
])
def test_single_query_limits_compound_facts_to_asked_symptoms(question, expected):
    facts = (
        _fact("f_cough", "咳嗽咳痰", "咳黄绿色的痰，咳得厉害时右侧胸口痛。"),
        _fact("f_ros", "系统回顾", "没有心慌、头痛头晕，也没有恶心呕吐、拉肚子，小便正常。"),
    )
    payload = json.loads(_build_single_query(question, "test", facts).splitlines()[1])
    assert {item["id"]: item["text"] for item in payload["candidates"]} == expected
