"""Delivery export preparation and evaluation-form summarisation tools (engineering checks).

Synthetic protected exports and filled forms only. The preparation tool never invents a platform
export; the summariser never invents a verdict — pass/fail wording only appears with an explicitly
confirmed denominator policy and is always labelled "as recorded".
"""
from __future__ import annotations

import csv
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from verify_delivery_package import DELIVERABLES, verify  # noqa: E402


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prepare_exports = _load("prepare_delivery_exports")
summarize_forms = _load("summarize_evaluation_forms")


def _protected_export(name: str, *, with_secrets: bool = True, role: str = "patient") -> dict:
    # Shape mirrors a real Nexent export closely enough to catch sanitisation that breaks
    # importability: tool parameter definitions (turn_token / max_tokens) must survive, and the
    # tenant id / callback URL are instance-specific values that BLOCK publication until mapped.
    if role == "patient":
        tools = [
            {"name": "get_turn_context", "description": "读取本轮可信上下文",
             "parameters": {"type": "object", "properties": {"turn_token": {"type": "string"}},
                            "required": ["turn_token"]}},
            {"name": "submit_fact_selection", "description": "提交事实选择",
             "parameters": {"type": "object", "properties": {
                 "turn_token": {"type": "string"},
                 "fact_ids": {"type": "array", "items": {"type": "string"}}},
                 "required": ["turn_token", "fact_ids"]}},
        ]
    else:
        tools = [
            {"name": "get_sealed_review", "parameters": {"type": "object",
             "properties": {"review_token": {"type": "string"}}, "required": ["review_token"]}},
            {"name": "search_teaching_basis", "parameters": {"type": "object",
             "properties": {"query": {"type": "string"},
                            "stage": {"anyOf": [{"type": "string"}, {"type": "null"}],
                                      "default": None}}, "required": ["query"]}},
            {"name": "submit_feedback", "parameters": {"type": "object",
             "properties": {"review_token": {"type": "string"}, "items": {"type": "array"}},
             "required": ["review_token", "items"]}},
        ]
    for tool in tools:
        tool["source"] = "mcp"
        tool["usage"] = "digital_patient_trusted"
    agent = {
        "agent_id": 7,
        "name": name,
        "display_name": "数字病人（合成导出）",
        "description": "合成导出；病例和依据未经医学审核",
        "prompt": "你是教学模拟患者。只依据工具返回的事实作答，不泄露诊断。",
        "max_steps": 4,
        "max_tokens": 512,
        "tenant_id": "tenant-synthetic-1234",
        "knowledge_bases": ["teaching_basis" if role != "patient" else ""],
        "tools": tools,
        "allow_chat_metadata": True,
    }
    if with_secrets:
        agent["api_key"] = "sk-synthetic-secret-000000000001"
        agent["auth_note"] = "access_token=zyxwv9876543210abcd"
        agent["callback_url"] = "http://callback.example:9000/hook?key=abc123456789"
    return {"agent_id": 7, "agent_info": {"7": agent},
            "mcp_info": [{"mcp_server_name": "digital_patient_trusted"}]}


# --- delivery export preparation ------------------------------------------------

@pytest.fixture()
def delivery_dir(tmp_path, monkeypatch):
    target = tmp_path / "deliverables"
    monkeypatch.setattr(prepare_exports, "DELIVERABLES", target)
    # Minimal package scaffolding so the verifier can run against the folder.
    (target / "feedback").mkdir(parents=True)
    (target / "mcps").mkdir(parents=True)
    (target / "README.md").write_text("# 合成交付包\n", encoding="utf-8")
    (target / "IMPORT.md").write_text("# 合成导入说明\n", encoding="utf-8")
    (target / "CHECKLIST.md").write_text("# 合成清单\n", encoding="utf-8")
    (target / "mcps" / "mcp-config.example.json").write_text(json.dumps({
        "tools": [{"name": name} for name in sorted({"get_turn_context", "submit_fact_selection",
                                                     "get_sealed_review", "search_teaching_basis", "submit_feedback"})],
        "name": "digital_patient_trusted", "transport": "streamable-http", "url": "https://<mcp-host>/mcp",
        "headers": {"Authorization": "Bearer <MCP_SERVICE_TOKEN>"}}), encoding="utf-8")
    return target


def _write_sources(tmp_path: Path, *, patient_secrets=True, feedback_secrets=True, patient=None,
                   feedback=None) -> tuple[Path, Path]:
    patient_path = tmp_path / "protected-patient.json"
    feedback_path = tmp_path / "protected-feedback.json"
    patient_path.write_text(json.dumps(patient or _protected_export(
        "digital_patient_stemi", with_secrets=patient_secrets), ensure_ascii=False), encoding="utf-8")
    feedback_path.write_text(json.dumps(feedback or _protected_export(
        "feedback_reviewer", with_secrets=feedback_secrets, role="feedback"), ensure_ascii=False),
        encoding="utf-8")
    return patient_path, feedback_path


def _run_prepare(tmp_path, capsys, patient, feedback, *extra):
    argv = ["prepare_delivery_exports.py", "--patient", str(patient), "--feedback", str(feedback), *extra]
    prepare_exports.main.__globals__["sys"].argv = argv
    with pytest.raises(SystemExit) as exit_info:
        prepare_exports.main()
    return exit_info.value.code, json.loads(capsys.readouterr().out)


def _write_map(tmp_path: Path, extra: dict | None = None) -> str:
    mapping = {"$.agent_info.7.tenant_id": "目标实例租户（人工映射）",
               "$.agent_info.7.knowledge_bases[0]": "目标知识库（人工映射）",
               "$.agent_info.7.callback_url": "https://目标实例（人工映射）/hook"}
    mapping.update(extra or {})
    map_path = tmp_path / "map.json"
    map_path.write_text(json.dumps(mapping, ensure_ascii=False), encoding="utf-8")
    return str(map_path)


def test_prepare_publishes_both_copies_and_review_artifact(delivery_dir, tmp_path, capsys):
    patient, feedback = _write_sources(tmp_path)
    map_file = _write_map(tmp_path)
    code, review = _run_prepare(tmp_path, capsys, patient, feedback, "--map", map_file,
                                "--review-out", str(tmp_path / "review.json"))
    assert code == 0, review.get("error", review)
    assert review["ok"] is True

    public_patient = json.loads((delivery_dir / "agent.json").read_text(encoding="utf-8"))
    agent = public_patient["agent_info"]["7"]
    assert agent["prompt"].startswith("你是教学模拟患者")
    assert agent["api_key"] == "<redacted>"
    assert agent["tenant_id"] == "目标实例租户（人工映射）"  # human-mapped, not the source value
    kinds = {item["kind"] for item in review["exports"][0]["redactions"]}
    assert "secret_key" in kinds and "credential_pattern" in kinds
    mapped_paths = {item["path"] for item in review["exports"][0]["human_mapped"]}
    assert mapped_paths == {"$.agent_info.7.tenant_id", "$.agent_info.7.knowledge_bases[0]",
                            "$.agent_info.7.callback_url"}

    package = review["package_verification"]
    assert package["exports"] == {"agent.json": "structure_checked",
                                  "feedback/agent.json": "structure_checked"}
    assert package["problems"] == []
    # Review artifact carries the original identification needed for mapping, no secret values.
    assert review["exports"][0]["structure"]["name"] == "digital_patient_stemi"
    assert "sk-synthetic" not in (tmp_path / "review.json").read_text(encoding="utf-8")


def test_review_artifact_cannot_be_published_inside_delivery(delivery_dir, tmp_path, capsys):
    patient, feedback = _write_sources(tmp_path)
    code, review = _run_prepare(tmp_path, capsys, patient, feedback, "--map", _write_map(tmp_path),
                                "--review-out", str(delivery_dir / "review.json"))
    assert code == 2 and "公开交付目录之外" in review["error"]
    assert not any((delivery_dir / f).exists() for f in ("agent.json", "feedback/agent.json", "review.json"))


def test_tool_definitions_survive_sanitisation(delivery_dir, tmp_path, capsys):
    """``max_tokens`` and the ``turn_token`` parameter are configuration, not credentials: the
    exported tool wiring must remain importable after sanitisation."""
    patient, feedback = _write_sources(tmp_path)
    map_file = _write_map(tmp_path)
    code, payload = _run_prepare(tmp_path, capsys, patient, feedback, "--map", map_file)
    assert code == 0, payload.get("error", payload)
    public = json.loads((delivery_dir / "agent.json").read_text(encoding="utf-8"))
    agent = public["agent_info"]["7"]

    assert agent["max_tokens"] == 512
    get_context = next(tool for tool in agent["tools"] if tool["name"] == "get_turn_context")
    assert get_context["parameters"]["properties"]["turn_token"] == {"type": "string"}
    assert get_context["parameters"]["required"] == ["turn_token"]
    submit = next(tool for tool in agent["tools"] if tool["name"] == "submit_fact_selection")
    assert submit["parameters"]["required"] == ["turn_token", "fact_ids"]
    assert submit["parameters"]["properties"]["fact_ids"]["items"] == {"type": "string"}


def test_plain_items_object_is_not_treated_as_schema(delivery_dir, tmp_path, capsys):
    """A business object that merely has an ``items`` key is still sanitised: secret-named keys
    inside it are redacted (this is the "普通业务对象恰好含 items" case)."""
    export = _protected_export("digital_patient_stemi", with_secrets=False)
    export["agent_info"]["7"].pop("tenant_id")
    export["agent_info"]["7"]["attachments"] = {"items": [{"password": "plain-secret-value"}]}
    source = tmp_path / "protected.json"
    source.write_text(json.dumps(export, ensure_ascii=False), encoding="utf-8")
    record = prepare_exports._parse_source(source, delivery_dir / "agent.json", None)
    assert any(r["kind"] == "secret_key" and r["path"].endswith("attachments.items[0].password")
               for r in record["redactions"])


def test_instance_specific_values_block_publication_until_mapped(delivery_dir, tmp_path, capsys):
    patient, feedback = _write_sources(tmp_path)
    # No map: both copies must be refused, with exact field locations.
    code, payload = _run_prepare(tmp_path, capsys, patient, feedback)
    assert code == 2
    locations = payload["error"]
    assert "$.agent_info.7.tenant_id (instance_specific_value)" in locations
    assert "$.agent_info.7.callback_url (instance_specific_value)" in locations
    assert not (delivery_dir / "agent.json").exists()

    # An internal URL on a non-instance key is blocked as internal_url.
    url_export = _protected_export("digital_patient_stemi", with_secrets=False)
    url_export["agent_info"]["7"]["health_check_url"] = "http://127.0.0.1:9000/health"
    url_patient = tmp_path / "patient-url.json"
    url_patient.write_text(json.dumps(url_export, ensure_ascii=False), encoding="utf-8")
    code, payload = _run_prepare(tmp_path, capsys, url_patient, feedback)
    assert code == 2
    assert "$.agent_info.7.health_check_url (internal_url)" in payload["error"]

    # A secret-named parameter with a literal default inside the schema is also blocking.
    export = _protected_export("digital_patient_stemi", with_secrets=False)
    export["agent_info"]["7"]["tools"][1]["parameters"]["properties"]["password"] = {
        "type": "string", "default": "SYNTH-SECRET-MARKER-42"}
    patient2 = tmp_path / "patient-literal.json"
    patient2.write_text(json.dumps(export, ensure_ascii=False), encoding="utf-8")
    code, payload = _run_prepare(tmp_path, capsys, patient2, feedback)
    assert code == 2
    assert "password.default (secret_named_parameter_with_literal)" in payload["error"]

    # Mapping everything lets the same inputs publish on retry, preserving the tool wiring.
    # patient2/feedback are secret-free variants: only the structural values need mapping.
    feedback = tmp_path / "feedback-no-secrets.json"
    feedback.write_text(json.dumps(_protected_export("feedback_reviewer", with_secrets=False,
                                                     role="feedback"), ensure_ascii=False), encoding="utf-8")
    full_map = _write_map(tmp_path, {
        "$.agent_info.7.tools[1].parameters.properties.password.default": "由运维在目标实例设置",
        "$.agent_info.7.health_check_url": "https://目标实例（人工映射）/health",
    })
    import json as _json
    full_mapping = _json.loads(Path(full_map).read_text(encoding="utf-8-sig"))
    full_mapping.pop("$.agent_info.7.callback_url")  # patient2 has no callback_url
    full_mapping.pop("$.agent_info.7.health_check_url")  # nor a health_check_url
    full_map = str(tmp_path / "full-map.json")
    Path(full_map).write_text(_json.dumps(full_mapping, ensure_ascii=False), encoding="utf-8")
    code, payload = _run_prepare(tmp_path, capsys, patient2, feedback, "--map", full_map)
    assert code == 0, payload.get("error", payload)
    public = json.loads((delivery_dir / "agent.json").read_text(encoding="utf-8"))
    submit = next(t for t in public["agent_info"]["7"]["tools"] if t["name"] == "submit_fact_selection")
    # The parameter definition survives; only the literal was mapped.
    assert submit["parameters"]["properties"]["password"]["type"] == "string"
    assert submit["parameters"]["properties"]["turn_token"] == {"type": "string"}
    assert "SYNTH-SECRET-MARKER-42" not in json.dumps(public)


def test_secret_named_tool_parameter_without_literal_is_flagged(delivery_dir, tmp_path, capsys):
    export = _protected_export("digital_patient_stemi", with_secrets=False)
    export["agent_info"]["7"].pop("tenant_id")
    export["agent_info"]["7"]["tools"][1]["parameters"]["properties"]["password"] = {
        "type": "string", "description": "合成参数定义；实际导出中如出现须人工确认"}
    source = tmp_path / "protected.json"
    source.write_text(json.dumps(export, ensure_ascii=False), encoding="utf-8")
    record = prepare_exports._parse_source(source, delivery_dir / "agent.json", None)
    submit_schema = next(item for item in record["human_review_flags"]
                         if item["kind"] == "secret_named_parameter_preserved")
    assert submit_schema["path"].endswith("parameters.properties.password")
    assert not (delivery_dir / "agent.json").exists()  # _parse_source never writes


def test_provenance_hashes_original_bytes_and_records_bom_and_newlines(delivery_dir, tmp_path):
    source = tmp_path / "protected-bom.json"
    export = _protected_export("digital_patient_stemi", with_secrets=False)
    export["agent_info"]["7"].pop("tenant_id")
    export = json.dumps(export, ensure_ascii=False, indent=2)
    source.write_bytes(b"\xef\xbb\xbf" + export.replace("\n", "\r\n").encode("utf-8"))
    import hashlib
    raw_sha = hashlib.sha256(source.read_bytes()).hexdigest()
    record = prepare_exports._parse_source(source, delivery_dir / "agent.json", None)
    assert record["source_sha256_of_original_bytes"] == raw_sha
    assert record["bom_present"] is True and record["newline_style"] == "crlf"
    assert not (delivery_dir / "agent.json").exists()  # _parse_source never writes


def test_refuses_bad_structure_bad_json_and_existing_targets(delivery_dir, tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"note": "not an export"}), encoding="utf-8")
    with pytest.raises(ValueError, match="Nexent 导出结构"):
        prepare_exports._parse_source(bad, delivery_dir / "agent.json", None)
    assert not (delivery_dir / "agent.json").exists()

    invalid = tmp_path / "invalid.json"
    invalid.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="不是有效的 JSON"):
        prepare_exports._parse_source(invalid, delivery_dir / "feedback" / "agent.json", None)


def test_second_source_failure_rolls_back_and_retry_succeeds(delivery_dir, tmp_path, monkeypatch, capsys):
    """The standing repro: first source valid, second source path does not exist. The CLI must
    publish NOTHING, clean up, and a corrected input must succeed on the direct retry."""
    patient = tmp_path / "protected-patient.json"
    patient.write_text(json.dumps(_protected_export("digital_patient_stemi"), ensure_ascii=False), encoding="utf-8")
    missing = tmp_path / "missing-feedback.json"
    map_file = _write_map(tmp_path)
    monkeypatch.setattr(sys, "argv", ["prepare_delivery_exports.py", "--patient", str(patient),
                                      "--feedback", str(missing), "--map", map_file])
    with pytest.raises(SystemExit) as exit_info:
        prepare_exports.main()
    assert exit_info.value.code == 2
    payload = json.loads(capsys.readouterr().out)
    assert "missing-feedback.json" in payload["error"]
    assert payload["rolled_back"] == []
    assert not (delivery_dir / "agent.json").exists()

    # Corrected input: same command with an existing feedback export now succeeds directly.
    feedback = tmp_path / "protected-feedback.json"
    feedback.write_text(json.dumps(_protected_export("feedback_reviewer", role="feedback"), ensure_ascii=False),
                        encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["prepare_delivery_exports.py", "--patient", str(patient),
                                      "--feedback", str(feedback), "--map", map_file,
                                      "--review-out", str(tmp_path / "review.json")])
    with pytest.raises(SystemExit) as exit_info:
        prepare_exports.main()
    assert exit_info.value.code == 0
    assert (delivery_dir / "agent.json").exists()
    assert (delivery_dir / "feedback" / "agent.json").exists()
    assert (tmp_path / "review.json").exists()


def test_review_artifact_failure_rolls_back_written_copies(delivery_dir, tmp_path, monkeypatch, capsys):
    patient, feedback = _write_sources(tmp_path)
    map_file = _write_map(tmp_path)
    review_out = tmp_path / "review.json"
    review_out.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["prepare_delivery_exports.py", "--patient", str(patient),
                                      "--feedback", str(feedback), "--map", map_file,
                                      "--review-out", str(review_out)])
    with pytest.raises(SystemExit) as exit_info:
        prepare_exports.main()
    assert exit_info.value.code == 2
    payload = json.loads(capsys.readouterr().out)
    assert "已存在" in payload["error"]
    assert not (delivery_dir / "agent.json").exists()
    assert not (delivery_dir / "feedback" / "agent.json").exists()
    assert review_out.read_text(encoding="utf-8") == "{}"  # existing file untouched


def test_package_verification_failure_rolls_back_written_copies(delivery_dir, tmp_path, monkeypatch, capsys):
    patient, feedback = _write_sources(tmp_path)
    map_file = _write_map(tmp_path)
    monkeypatch.setattr(prepare_exports, "verify",
                        lambda directory: {"offline_verified": False, "problems": ["simulated"],
                                           "exports": {}, "scope": "x"})
    monkeypatch.setattr(sys, "argv", ["prepare_delivery_exports.py", "--patient", str(patient),
                                      "--feedback", str(feedback), "--map", map_file])
    with pytest.raises(SystemExit) as exit_info:
        prepare_exports.main()
    assert exit_info.value.code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["rolled_back"] == [str(delivery_dir / "agent.json"), str(delivery_dir / "feedback" / "agent.json")]
    assert not (delivery_dir / "agent.json").exists()
    assert not (delivery_dir / "feedback" / "agent.json").exists()


def test_temp_write_failure_rolls_back_and_reports(delivery_dir, tmp_path, monkeypatch, capsys):
    """A failing temp write/replace is recorded, the claim rolled back, and a retry succeeds."""
    patient, feedback = _write_sources(tmp_path)
    map_file = _write_map(tmp_path)
    original_replace = prepare_exports.os.replace
    calls = {"n": 0}

    def flaky_replace(src, dst):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError(28, "simulated disk full")
        return original_replace(src, dst)

    monkeypatch.setattr(prepare_exports.os, "replace", flaky_replace)
    monkeypatch.setattr(sys, "argv", ["prepare_delivery_exports.py", "--patient", str(patient),
                                      "--feedback", str(feedback), "--map", map_file])
    with pytest.raises(SystemExit) as exit_info:
        prepare_exports.main()
    assert exit_info.value.code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["rolled_back"] == []  # the claim failed before entering written
    assert not (delivery_dir / "agent.json").exists()  # the empty claim was cleaned up
    leftovers = [p.name for p in delivery_dir.rglob(".*agent.json.*")]
    assert leftovers == []  # the temp file was cleaned up

    calls["n"] = 99  # stop the failure injection; the direct retry must now succeed
    with pytest.raises(SystemExit) as exit_info:
        prepare_exports.main()
    assert exit_info.value.code == 0
    assert (delivery_dir / "agent.json").exists()


def test_concurrent_preparation_refuses_the_second_runner(delivery_dir, tmp_path, monkeypatch):
    """Two processes preparing the same directory: the first claims the destination, the second
    must refuse without touching the first one's files."""
    patient, feedback = _write_sources(tmp_path)
    map_file = _write_map(tmp_path)

    # Simulate the first runner having claimed both destinations (empty files).
    (delivery_dir / "agent.json").write_bytes(b"")
    (delivery_dir / "feedback" / "agent.json").write_bytes(b"")

    monkeypatch.setattr(sys, "argv", ["prepare_delivery_exports.py", "--patient", str(patient),
                                      "--feedback", str(feedback), "--map", map_file])
    with pytest.raises(SystemExit) as exit_info:
        prepare_exports.main()
    assert exit_info.value.code == 2
    # The first runner's claims are untouched (byte-for-byte empty as it wrote them).
    assert (delivery_dir / "agent.json").read_bytes() == b""
    assert (delivery_dir / "feedback" / "agent.json").read_bytes() == b""


def test_cleanup_failure_is_reported(delivery_dir, tmp_path, monkeypatch, capsys):
    """A rollback whose unlink fails reports the cleanup failure instead of swallowing it."""
    patient, feedback = _write_sources(tmp_path)
    map_file = _write_map(tmp_path)
    monkeypatch.setattr(prepare_exports, "verify",
                        lambda directory: {"offline_verified": False, "problems": ["simulated"],
                                           "exports": {}, "scope": "x"})
    monkeypatch.setattr(prepare_exports, "_discard_claim",
                        lambda path, failures: failures.append(f"{path}: simulated unlink failure"))
    monkeypatch.setattr(sys, "argv", ["prepare_delivery_exports.py", "--patient", str(patient),
                                      "--feedback", str(feedback), "--map", map_file])
    with pytest.raises(SystemExit) as exit_info:
        prepare_exports.main()
    assert exit_info.value.code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["rolled_back"] == [str(delivery_dir / "agent.json"),
                                      str(delivery_dir / "feedback" / "agent.json")]
    assert payload["cleanup_failed"] == [f"{delivery_dir / 'agent.json'}: simulated unlink failure",
                                         f"{delivery_dir / 'feedback' / 'agent.json'}: simulated unlink failure"]


def test_prepare_survives_credentials_inside_prompt_text(delivery_dir, tmp_path):
    export = _protected_export("digital_patient_stemi", with_secrets=False)
    export["agent_info"]["7"].pop("tenant_id")
    export["agent_info"]["7"]["prompt"] += "\n备用接入：http://user:secret-pw@example.internal/hook"
    source = tmp_path / "protected.json"
    source.write_text(json.dumps(export, ensure_ascii=False), encoding="utf-8")
    record = prepare_exports._parse_source(source, delivery_dir / "agent.json", None)
    assert record["public_text"]
    public = json.loads(record["public_text"])
    assert "secret-pw" not in public["agent_info"]["7"]["prompt"]
    assert public["agent_info"]["7"]["prompt"].startswith("你是教学模拟患者")
    kinds = {item["kind"] for item in record["redactions"]}
    assert "credential_pattern" in kinds

def _write_forms(directory: Path, qa_rows, student_rows, error_rows):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "manifest.json").write_text(json.dumps({"cases": [
        {"case_id": "APPY-001", "version": 2}, {"case_id": "STEMI-001", "version": 3},
        {"case_id": "CAP-001", "version": 2}, {"case_id": "DKA-001", "version": 2},
        {"case_id": "STROKE-001", "version": 2}]}, ensure_ascii=False), encoding="utf-8")
    qa_header = ["计划行号", "病例ID", "版本", "会话匿名ID", "请求ID", "提问", "完整回答", "允许事实", "禁止事实",
                 "是否一致", "失败或超时", "评审人", "理由", "日期"]
    student_header = ["计划学生槽位", "实际匿名编号", "病例ID及版本", "轨迹位置", "评分环节", "专家独立原分",
                      "系统原分", "事先确认容差", "是否一致", "差异说明", "评审人", "日期"]
    error_header = ["计划场景ID", "病例ID", "版本", "路径类型", "当时可见证据", "决策输入", "时间锚点",
                    "预期后果", "例外", "是否纳入错误触发分母", "实际演进", "是否触发", "反馈是否准确",
                    "审核人", "结论"]
    for name, header, rows in (("问答抽检_20轮_待填写.csv", qa_header, qa_rows),
                               ("学生专家评分_至少3人_待填写.csv", student_header, student_rows),
                               ("错误决策演进_待临床定义.csv", error_header, error_rows)):
        with (directory / name).open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(header)
            writer.writerows(rows)


def _run_summarizer(tmp_path, capsys, *extra):
    summarize_forms.main.__globals__["sys"].argv = [
        "summarize_evaluation_forms.py", "--forms-dir", str(tmp_path), *extra]
    with pytest.raises(SystemExit) as exit_info:
        summarize_forms.main()
    assert exit_info.value.code == 0
    return json.loads(capsys.readouterr().out)


def test_summarizer_computes_rates_without_fabricating_verdicts(tmp_path, capsys):
    qa_rows = [
        ["QA-01", "APPY-001", "2", "s1", "r1", "有高血压吗", "有10年", "", "", "是", "否", "评审甲", "", "2026-12-01"],
        ["QA-02", "APPY-001", "2", "s1", "r2", "有糖尿病吗", "没有", "", "", "否", "否", "评审甲", "", "2026-12-01"],
        ["QA-03", "APPY-001", "2", "s1", "r3", "有外伤吗", "", "", "", "", "是", "评审甲", "超时", "2026-12-01"],
        ["QA-04", "APPY-001", "2", "s1", "r4", "以前疼过吗", "没有", "", "", "是", "是", "评审甲", "", "2026-12-01"],
        ["QA-05", "APPY-001", "2", "s1", "r5", "有呕吐吗", "有", "", "", "可能", "否", "评审甲", "", ""],
        ["QA-06", "APPY-999", "9", "s1", "r6", "有腹泻吗", "没有", "", "", "是", "否", "评审甲", "", ""],
    ]
    student_rows = [
        ["待招募-1", "S-A", "APPY-001@2", "第3轮", "病史采集", "4", "4", "±0.5", "是", "", "评审乙", ""],
        ["待招募-1", "S-A", "APPY-001@2", "第3轮", "病史采集", "4", "4", "±0.5", "是", "", "评审乙", ""],
        ["待招募-1", "S-A", "APPY-001@2", "", "检查选择", "4", "4", "±0.5", "", "", "评审乙", ""],
        ["待招募-1", "S-A", "APPY-001@2", "", "鉴别诊断", "4", "", "±0.5", "是", "", "评审乙", ""],
        ["待招募-1", "S-A", "APPY-001@2", "", "诊断", "4", "4", "", "是", "", "评审乙", ""],
        ["待招募-1", "S-A", "APPY-001@9", "", "治疗", "4", "4", "±0.5", "是", "", "评审乙", ""],
        ["待招募-1", "S-A", "APPY-001", "", "治疗", "4", "4", "±0.5", "是", "", "评审乙", ""],
    ]
    error_rows = [
        ["APPY-001-1", "APPY-001", "2", "正常对照", "", "", "", "", "", "否", "", "", "", "", ""],
        ["APPY-001-2", "APPY-001", "2", "漏检查", "", "", "", "", "", "是", "恶化", "是", "是", "审核人", ""],
        ["APPY-001-3", "APPY-001", "2", "检查后延误", "", "", "", "", "", "是", "恶化", "是", "否", "审核人", ""],
        ["APPY-001-4", "APPY-001", "2", "不当检查", "", "", "", "", "", "是", "恶化", "", "", "审核人", ""],
        ["APPY-001-5", "APPY-999", "9", "其他", "", "", "", "", "", "", "", "", "", "审核人", ""],
    ]
    _write_forms(tmp_path, qa_rows, student_rows, error_rows)

    report = _run_summarizer(tmp_path, capsys)
    qa = report["summaries"]["qa_20rounds"]
    assert qa["filled_rows"] == 6 and qa["valid_rows"] == 3
    assert qa["consistent"] == 1 and qa["inconsistent"] == 1 and qa["failed_or_timeout"] == 1
    excluding = qa["agreement_rate_excluding_failures"]
    assert (excluding["numerator"], excluding["denominator"]) == (1, 2)
    assert excluding["value"] == 0.5 and excluding["display"] == "1/2"
    as_miss = qa["agreement_rate_failures_as_miss"]
    assert (as_miss["numerator"], as_miss["denominator"]) == (1, 3)
    assert round(as_miss["value"], 4) == 0.3333
    assert "评审确认前不作为正式一致率" in excluding["policy"]
    reasons = {row["row"]: row["reason"] for row in qa["invalid_rows"]}
    assert reasons[5] == "矛盾标记（失败或超时却判一致）"
    assert reasons[6] == "是否一致为非法标记：可能"
    assert reasons[7] == "非冻结版本:APPY-999@9"

    student = report["summaries"]["student_expert"]
    assert student["students_recorded"] == 1 and student["complete_students"] == 0
    assert student["overall_complete_students_rate_as_recorded"]["display"] == "未知（分母为 0）"
    reasons = {row["reason"] for row in student["invalid_rows"]}
    assert "重复行（同一学生/病例/轨迹/环节）" in reasons
    assert any(r.startswith("一致性判断为空或非法") for r in reasons)
    assert "缺少专家或系统原分" in reasons and "缺少事先确认容差" in reasons
    assert "非冻结版本:APPY-001@9" in reasons and "缺少病例版本:APPY-001@" in reasons

    error = report["summaries"]["error_evolution"]
    assert error["in_denominator"] == 3 and error["triggered"] == 2 and error["not_triggered"] == 0
    assert error["trigger_undecided"] == 1
    assert error["trigger_rate_as_recorded"]["display"] == "2/3"
    assert error["feedback_accuracy_detail"] == {"accurate": 1, "inaccurate": 1, "undecided": 0}
    assert {"scenario_id": "APPY-001-2", "case_reference": "APPY-001@2", "feedback_accuracy": "是"} \
        in error["triggered_scenarios"]
    assert {"scenario_id": "APPY-001-3", "case_reference": "APPY-001@2", "feedback_accuracy": "否"} \
        in error["triggered_scenarios"]
    assert {"row": 6, "scenario": "APPY-001-5", "reason": "非冻结版本:APPY-999@9"} in error["invalid_rows"]
    assert report["verdicts_as_recorded"] is None  # no policy confirmation -> no pass/fail wording
    assert qa["valid_row_numbers"] == [2, 3, 4]
    assert qa["consistent_rows"] == [2] and qa["inconsistent_rows"] == [3]
    assert qa["failed_or_timeout_rows"] == [4]
    assert qa["invalid_row_numbers"] == [5, 6, 7]
    assert excluding["row_numbers"] == [2, 3]
    assert as_miss["row_numbers"] == [2, 3, 4]
    assert student["invalid_row_numbers"] == [3, 4, 5, 6, 7, 8]
    assert error["in_denominator_row_numbers"] == [3, 4, 5]
    assert error["triggered_rows"] == [3, 4]
    assert error["trigger_rate_as_recorded"]["row_numbers"] == [3, 4, 5]
    assert error["feedback_accuracy_among_triggered"]["row_numbers"] == [3, 4]
    assert error["feedback_accuracy_accurate_rows"] == [3]
    assert error["feedback_accuracy_inaccurate_rows"] == [4]
    assert error["invalid_row_numbers"] == [6]


def test_student_agreement_exactly_at_eighty_five_percent(tmp_path, capsys):
    qa_rows = [[f"QA-{i:02d}", "APPY-001", "2", "s1", f"r{i}", "问", "答", "", "", "是", "否", "评审甲", "", ""]
               for i in range(1, 21)]
    student_rows = []
    for number in (1, 2, 3, 4):
        for position, stage in enumerate(("病史采集", "检查选择", "鉴别诊断", "诊断", "治疗")):
            agreed = "否" if (number, position) in {(1, 0), (2, 1), (3, 2)} else "是"
            student_rows.append([f"待招募-{number}", f"S-{number}", "APPY-001@2", "", stage, "4", "4",
                                 "±0.5", agreed, "", "评审乙", ""])
    error_rows = [[f"APPY-001-{i}", "APPY-001", "2", "漏检查", "", "", "", "", "", "是", "恶化", "是", "是",
                   "审核人", ""] for i in range(1, 11)]
    _write_forms(tmp_path, qa_rows, student_rows, error_rows)
    report = _run_summarizer(tmp_path, capsys, "--policy-confirmed-by", "评审组长",
                             "--failure-policy", "as_miss")
    student = report["summaries"]["student_expert"]
    rate = student["overall_complete_students_rate_as_recorded"]
    assert (rate["numerator"], rate["denominator"], rate["value"]) == (17, 20, 0.85)
    assert len(rate["row_numbers"]) == 20 and rate["row_numbers"] == list(range(2, 22))
    verdict = report["verdicts_as_recorded"]
    assert verdict["verdict"] == "meets_target_as_recorded"
    assert verdict["applied_rates"]["student_overall"]["value"] == 0.85


def test_qa_repro_nineteen_consistent_one_failed_is_19_over_19_and_19_over_20(tmp_path, capsys):
    """The standing repro: 19 consistent, 1 failed/timeout with judgment left blank.

    Excluding failures must read 19/19; counting the failure as a miss must read 19/20. Neither
    rate may be presented without its numerator, denominator and policy.
    """
    qa_rows = [[f"QA-{i:02d}", "APPY-001", "2", "s1", f"r{i}", "问", "答", "", "", "是", "否", "评审甲", "", ""]
               for i in range(1, 20)]
    qa_rows.append(["QA-20", "APPY-001", "2", "s1", "r20", "问", "", "", "", "", "是", "评审甲", "超时", ""])
    _write_forms(tmp_path, qa_rows, [], [])

    report = _run_summarizer(tmp_path, capsys)
    qa = report["summaries"]["qa_20rounds"]
    assert qa["valid_rows"] == 20 and qa["consistent"] == 19 and qa["failed_or_timeout"] == 1
    excluding = qa["agreement_rate_excluding_failures"]
    assert (excluding["numerator"], excluding["denominator"], excluding["value"]) == (19, 19, 1.0)
    as_miss = qa["agreement_rate_failures_as_miss"]
    assert (as_miss["numerator"], as_miss["denominator"], as_miss["value"]) == (19, 20, 0.95)


def test_duplicate_request_rows_and_missing_versions_cannot_fill_the_rounds(tmp_path, capsys):
    """Ten unique rounds plus ten re-submissions of the same request must not read as 20 rounds;
    attempted rows without a frozen case version never enter the denominators."""
    unique = [[f"QA-{i:02d}", "APPY-001", "2", "s1", f"r{i}", "问", "答", "", "", "是", "否", "评审甲", "", ""]
              for i in range(1, 11)]
    duplicated = [["QA-%02d" % (i + 10), "APPY-001", "2", "s1", "r5", "问", "答", "", "", "是", "否",
                   "评审甲", "", ""] for i in range(1, 11)]
    no_version = [["QA-21", "APPY-001", "", "s2", "r99", "问", "答", "", "", "是", "否", "评审甲", "", ""]]
    _write_forms(tmp_path, unique + duplicated + no_version, [], [])

    report = _run_summarizer(tmp_path, capsys, "--policy-confirmed-by", "评审组长",
                             "--failure-policy", "as_miss")
    qa = report["summaries"]["qa_20rounds"]
    assert qa["filled_rows"] == 21 and qa["valid_rows"] == 10
    duplicates = [row["reason"] for row in qa["invalid_rows"] if "重复请求填报" in row["reason"]]
    assert len(duplicates) == 10 and qa["invalid_rows"][-1]["reason"] == "缺少病例版本:APPY-001@"
    verdict = report["verdicts_as_recorded"]
    assert verdict["verdict"] == "verdict_withheld"
    assert any("问答有效轮次 10 < 20" in reason for reason in verdict["reasons"])
    assert any("行被排除" in reason for reason in verdict["reasons"])


def test_feedback_accuracy_gates_the_verdict(tmp_path, capsys):
    """Official course-1 metric: triggered error scenarios must be explained accurately — an
    explicit 否 fails, an undecided accuracy withholds, and a met verdict must trace back to the
    triggered scenarios and the applied numerators/denominators."""
    qa_rows = [[f"QA-{i:02d}", "APPY-001", "2", "s1", f"r{i}", "问", "答", "", "", "是", "否", "评审甲", "", ""]
               for i in range(1, 21)]
    student_rows = [[f"待招募-{n}", f"S-{n}", "APPY-001@2", "", stage, "4", "4", "±0.5", "是", "", "评审乙", ""]
                    for n in (1, 2, 3) for stage in ("病史采集", "检查选择", "鉴别诊断", "诊断", "治疗")]
    error_row = ["APPY-001-2", "APPY-001", "2", "漏检查", "", "", "", "", "", "是", "恶化", "是", "是",
                 "审核人", ""]

    def run():
        return _run_summarizer(tmp_path, capsys, "--policy-confirmed-by", "评审组长",
                               "--failure-policy", "as_miss")

    _write_forms(tmp_path, qa_rows, student_rows, [error_row])
    report = run()
    verdict = report["verdicts_as_recorded"]
    assert verdict["verdict"] == "meets_target_as_recorded"
    assert verdict["error_triggered_scenarios"] == [
        {"scenario_id": "APPY-001-2", "case_reference": "APPY-001@2", "feedback_accuracy": "是"}]
    assert verdict["applied_rates"]["error_feedback_accuracy"]["display"] == "1/1"

    qa_rows[-1][9] = ""
    _write_forms(tmp_path, qa_rows, student_rows, [error_row])
    for policy in ("as_miss", "excluding"):
        unjudged = _run_summarizer(tmp_path, capsys, "--policy-confirmed-by", "评审组长", "--failure-policy", policy)
        assert unjudged["summaries"]["qa_20rounds"]["judgement_missing_rows"] == [21]
        assert unjudged["verdicts_as_recorded"]["verdict"] == "verdict_withheld"
    qa_rows[-1][9] = "是"
    error_row[12] = "否"  # feedback explicitly inaccurate
    _write_forms(tmp_path, qa_rows, student_rows, [error_row])
    report = run()
    verdict = report["verdicts_as_recorded"]
    assert verdict["verdict"] == "below_target_as_recorded"
    assert verdict["error_triggered_scenarios"][0]["feedback_accuracy"] == "否"
    assert verdict["applied_rates"]["error_feedback_accuracy"]["display"] == "0/1"

    error_row[12] = ""  # accuracy left undecided
    _write_forms(tmp_path, qa_rows, student_rows, [error_row])
    report = run()
    verdict = report["verdicts_as_recorded"]
    assert verdict["verdict"] == "verdict_withheld"
    assert any("触发后未判定反馈是否准确" in reason for reason in verdict["reasons"])
    assert verdict["trace"]["error_triggered_scenarios"][0]["feedback_accuracy"] == "未填写"

    # Nothing triggering in the denominator: the error metric cannot be assessed.
    error_row[9] = "否"
    _write_forms(tmp_path, qa_rows, student_rows, [error_row])
    report = run()
    verdict = report["verdicts_as_recorded"]
    assert verdict["verdict"] == "verdict_withheld"
    assert any("错误决策分母为 0" in reason for reason in verdict["reasons"])


def test_policy_with_sufficient_material_and_recorded_failure_policy(tmp_path, capsys):
    qa_rows = [[f"QA-{i:02d}", "APPY-001", "2", "s1", f"r{i}", "问", "答", "", "", "是", "否", "评审甲", "", ""]
               for i in range(1, 21)]
    student_rows = [[f"待招募-{n}", f"S-{n}", "APPY-001@2", "", stage, "4", "4", "±0.5", "是", "", "评审乙", ""]
                    for n in (1, 2, 3) for stage in ("病史采集", "检查选择", "鉴别诊断", "诊断", "治疗")]
    error_rows = [[f"APPY-001-{i}", "APPY-001", "2", "漏检查", "", "", "", "", "", "是", "恶化", "是", "是",
                   "审核人", ""] for i in range(1, 11)]
    _write_forms(tmp_path, qa_rows, student_rows, error_rows)

    report = _run_summarizer(tmp_path, capsys, "--policy-confirmed-by", "评审组长",
                             "--failure-policy", "as_miss")
    verdict = report["verdicts_as_recorded"]
    assert verdict["verdict"] == "meets_target_as_recorded"
    assert verdict["failure_policy"] == "as_miss" and verdict["confirmed_by"] == "评审组长"
    assert verdict["applied_rates"]["qa"]["policy"].startswith("失败或超时的轮次按未命中计入分母")

    # The same 20 rounds with one failure read 19/20 under as_miss and 19/19 under excluding:
    # the recorded policy decides which rate applies, never the tool. Threshold comparisons use
    # the raw fractions (19/20 = 0.95 exactly); rounding is display-only.
    qa_rows[-1][10] = "是"
    qa_rows[-1][9] = ""
    _write_forms(tmp_path, qa_rows, student_rows, error_rows)
    report = _run_summarizer(tmp_path, capsys, "--policy-confirmed-by", "评审组长",
                             "--failure-policy", "as_miss")
    applied = report["verdicts_as_recorded"]["applied_rates"]["qa"]
    assert (applied["numerator"], applied["denominator"]) == (19, 20)
    assert applied["value"] == 0.95
    report = _run_summarizer(tmp_path, capsys, "--policy-confirmed-by", "评审组长",
                             "--failure-policy", "excluding")
    applied = report["verdicts_as_recorded"]["applied_rates"]["qa"]
    assert (applied["numerator"], applied["denominator"]) == (19, 19)


def test_below_threshold_fails_on_the_raw_fraction_not_the_display_rounding(tmp_path, capsys):
    """22 attempted rounds with 2 inconsistent ones leave 20 valid rows and a raw 18/20 = 0.9
    fraction, which must read below_target regardless of display rounding."""
    qa_rows = [[f"QA-{i:02d}", "APPY-001", "2", "s1", f"r{i}", "问", "答", "", "", "是", "否", "评审甲", "", ""]
               for i in range(1, 23)]
    qa_rows[0][9] = "否"
    qa_rows[1][9] = "否"
    student_rows = [[f"待招募-{n}", f"S-{n}", "APPY-001@2", "", stage, "4", "4", "±0.5", "是", "", "评审乙", ""]
                    for n in (1, 2, 3) for stage in ("病史采集", "检查选择", "鉴别诊断", "诊断", "治疗")]
    error_rows = [[f"APPY-001-{i}", "APPY-001", "2", "漏检查", "", "", "", "", "", "是", "恶化", "是", "是",
                   "审核人", ""] for i in range(1, 11)]
    _write_forms(tmp_path, qa_rows, student_rows, error_rows)
    report = _run_summarizer(tmp_path, capsys, "--policy-confirmed-by", "评审组长",
                             "--failure-policy", "excluding")
    verdict = report["verdicts_as_recorded"]
    applied = verdict["applied_rates"]["qa"]
    assert (applied["numerator"], applied["denominator"]) == (20, 22)
    assert applied["value"] == 20 / 22
    assert verdict["verdict"] == "below_target_as_recorded"


def test_all_failed_and_zero_denominator_show_unknown(tmp_path, capsys):
    qa_rows = [[f"QA-{i:02d}", "APPY-001", "2", "s1", f"r{i}", "问", "", "", "", "", "是", "评审甲", "超时", ""]
               for i in range(1, 21)]
    _write_forms(tmp_path, qa_rows, [], [])
    report = _run_summarizer(tmp_path, capsys)
    qa = report["summaries"]["qa_20rounds"]
    assert qa["consistent"] == 0 and qa["failed_or_timeout"] == 20
    excluding = qa["agreement_rate_excluding_failures"]
    assert excluding["denominator"] == 0 and excluding["value"] is None
    assert excluding["display"] == "未知（分母为 0）"
    as_miss = qa["agreement_rate_failures_as_miss"]
    assert (as_miss["numerator"], as_miss["denominator"]) == (0, 20) and as_miss["value"] == 0.0


def test_structural_header_errors_are_actionable(tmp_path, capsys):
    _write_forms(tmp_path, [], [], [])
    path = tmp_path / "问答抽检_20轮_待填写.csv"
    text = path.read_text(encoding="utf-8-sig")
    path.write_text(text.replace("是否一致", "一致与否"), encoding="utf-8-sig")
    summarize_forms.main.__globals__["sys"].argv = ["summarize_evaluation_forms.py", "--forms-dir", str(tmp_path)]
    with pytest.raises(SystemExit) as exit_info:
        summarize_forms.main()
    assert exit_info.value.code == 2
    problems = json.loads(capsys.readouterr().out)["problems"]
    assert any("缺少列 ['是否一致']" in item and "review-forms-20261127" in item for item in problems)


def test_summarizer_reports_missing_forms_and_writes_report_once(tmp_path, capsys):
    _write_forms(tmp_path, [], [], [])
    (tmp_path / "学生专家评分_至少3人_待填写.csv").unlink()
    summarize_forms.main.__globals__["sys"].argv = ["summarize_evaluation_forms.py", "--forms-dir", str(tmp_path)]
    with pytest.raises(SystemExit) as excinfo:
        summarize_forms.main()
    assert excinfo.value.code == 2
    assert "缺少 学生专家评分_至少3人_待填写.csv" in capsys.readouterr().out

    _write_forms(tmp_path, [], [], [])
    (tmp_path / "report.json").write_text("{}", encoding="utf-8")
    summarize_forms.main.__globals__["sys"].argv = [
        "summarize_evaluation_forms.py", "--forms-dir", str(tmp_path), "--report", str(tmp_path / "report.json")]
    with pytest.raises(SystemExit) as excinfo:
        summarize_forms.main()
    assert excinfo.value.code == 2
    assert "不覆盖" in capsys.readouterr().out


def test_blank_planned_rows_are_not_reported_as_invalid(tmp_path, capsys):
    qa_rows = [[f"QA-{number:02d}", "APPY-001", "2", "", "", "", "", "", "", "", "", "", "", ""]
               for number in range(1, 21)]
    student_rows = [[f"待招募-{number}", "", "", "", stage, "", "", "", "", "", "", ""]
                    for number in range(1, 4)
                    for stage in ("病史采集", "检查选择", "鉴别诊断", "诊断", "治疗")]
    error_rows = [["APPY-001-1", "APPY-001", "2", "正常对照", "", "", "", "", "", "", "", "", "", "", ""],
                  ["APPY-001-2", "APPY-001", "2", "漏检查", "", "", "", "", "", "", "", "", "", "", ""],
                  ["APPY-001-3", "APPY-001", "2", "检查后延误", "", "", "", "", "", "", "", "", "", "", ""]]
    _write_forms(tmp_path, qa_rows, student_rows, error_rows)

    report = _run_summarizer(tmp_path, capsys)
    qa = report["summaries"]["qa_20rounds"]
    student = report["summaries"]["student_expert"]
    error = report["summaries"]["error_evolution"]
    assert qa["filled_rows"] == 0 and qa["valid_rows"] == 0 and qa["invalid_rows"] == []
    assert student["planned_rows"] == 15 and student["filled_rows"] == 0
    assert student["valid_rows"] == 0 and student["invalid_rows"] == []
    assert error["planned_rows"] == 3 and error["filled_rows"] == 0
    assert error["valid_rows"] == 0 and error["invalid_rows"] == []


def test_compare_sealed_exam_full_credit_and_reject_overflow(tmp_path, monkeypatch):
    from decimal import Decimal
    from test_cases_config import Api

    compare = _load("compare_stage_scores")
    api = Api(tmp_path, monkeypatch)
    sid = api.start("CASE-002")
    for exam in ("ex_us", "ex_cbc", "ex_urine"):
        api.act(sid, "order_exam", {"exam_id": exam})
    score = api.seal_and_score(sid)
    teacher, system = tmp_path / "teacher.csv", tmp_path / "system.csv"
    with teacher.open("w", encoding="utf8", newline="") as a, system.open("w", encoding="utf8", newline="") as b:
        ta, sb = csv.writer(a), csv.writer(b)
        ta.writerow(compare.KEY + ["专家独立原分", "评审人", "日期"])
        sb.writerow(compare.KEY + ["系统原分"])
        for stage in compare.STAGES:
            key = ["sample01", "APPY-001@2", sid, stage]
            value = sum(i["score"] for i in score["items"] if i["stage"] == stage)
            ta.writerow(key + [5 if stage == "检查选择" else 0, "fixture", "2026-12-16"])
            sb.writerow(key + [value])
    rows, _ = compare.compare(teacher, system, Decimal("0"))
    exam = next(row for row in rows if row["评分环节"] == "检查选择")
    assert exam["是否一致"] == "是"
    teacher.write_text(teacher.read_text(encoding="utf8").replace("检查选择,5,", "检查选择,5.25,"), encoding="utf8")
    with pytest.raises(ValueError, match="分数范围"):
        compare.compare(teacher, system, Decimal("0"))
