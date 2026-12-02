"""Public export + review report safety: sanitisation scope, retry after temp failure, real race.

Synthetic exports only; the real delivery directory is never written by these tests. The three
standing repros from the handoff are covered here:
  A. a credential inside the agent name is redacted in the public copy but survived in the review
     report's ``structure`` (the review is now derived from the sanitised content);
  B. knowledge-base names held in a list were published without a mapping (each item now blocks);
  C. a failed temp-file creation left an empty target, so the direct retry was refused.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_delivery_and_forms_tools import (  # noqa: F401  (delivery_dir is a re-exported fixture)
    ROOT,
    _protected_export,
    _run_prepare,
    _write_map,
    _write_sources,
    delivery_dir,
    prepare_exports,
)

PKG_REL = Path("deliverables") / "AgentsHub" / "行业智能体" / "医疗" / "AI数字病人临床思维训练"
CREDENTIAL_MARKER = "sk-synthetic-credential-marker-0001"  # matches the verifier's sk- pattern


def _dir_snapshot(root: Path) -> dict[str, bytes]:
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


def _leftover_temp_files(root: Path) -> list[str]:
    return [path.name for path in root.rglob(".*") if path.is_file() and ".agent.json." in path.name]


# --- A: review summary derived from the sanitised content ------------------------

def test_review_summary_is_derived_from_sanitised_content(delivery_dir, tmp_path, capsys):
    patient = _protected_export("patient-" + CREDENTIAL_MARKER, with_secrets=True)
    patient["agent_info"]["7"]["display_name"] = "显示名 " + CREDENTIAL_MARKER
    source = tmp_path / "patient-with-markers.json"
    source.write_text(json.dumps(patient, ensure_ascii=False), encoding="utf-8")
    _, feedback = _write_sources(tmp_path)

    code, review = _run_prepare(tmp_path, capsys, source, feedback, "--map", _write_map(tmp_path),
                                "--review-out", str(tmp_path / "review.json"))
    assert code == 0, review.get("error", review)

    published = json.loads((delivery_dir / "agent.json").read_text(encoding="utf-8"))["agent_info"]["7"]
    structure = review["exports"][0]["structure"]
    assert CREDENTIAL_MARKER not in published["name"] and CREDENTIAL_MARKER not in published["display_name"]
    # The repro: the public copy was clean while the review still carried the original name.
    assert structure["name"] == published["name"]
    assert structure["display_name"] == published["display_name"]
    assert CREDENTIAL_MARKER not in json.dumps(structure, ensure_ascii=False)
    assert review["exports"][0]["redactions"] == [
        {"path": "$.agent_info.7.name", "kind": "credential_pattern"},
        {"path": "$.agent_info.7.display_name", "kind": "credential_pattern"},
        {"path": "$.agent_info.7.api_key", "kind": "secret_key"},
        {"path": "$.agent_info.7.auth_note", "kind": "credential_pattern"},
    ] or {item["path"] for item in review["exports"][0]["redactions"]} == {
        "$.agent_info.7.name", "$.agent_info.7.display_name", "$.agent_info.7.api_key", "$.agent_info.7.auth_note"}


def test_review_and_stdout_do_not_embed_the_full_public_text(delivery_dir, tmp_path, capsys):
    patient, feedback = _write_sources(tmp_path)
    review_out = tmp_path / "review.json"
    code, review = _run_prepare(tmp_path, capsys, patient, feedback, "--map", _write_map(tmp_path),
                                "--review-out", str(review_out))
    assert code == 0, review.get("error", review)

    for record in review["exports"]:
        assert "public_text" not in record  # the body lives in the published file only
    review_text = review_out.read_text(encoding="utf-8")
    # The published prompt/tools are in the package files, not repeated inside the review.
    assert '"prompt"' not in review_text and '"parameters"' not in review_text
    assert "你是教学模拟患者" not in review_text
    stdout = capsys.readouterr().out
    assert "你是教学模拟患者" not in stdout and '"parameters"' not in stdout
    assert (delivery_dir / "agent.json").read_text(encoding="utf-8").count("你是教学模拟患者") == 1


# --- B: knowledge-base names in a list -------------------------------------------

def test_knowledge_base_list_blocks_until_every_item_is_mapped(delivery_dir, tmp_path, capsys):
    patient = _protected_export("digital_patient_stemi", with_secrets=False)
    patient["agent_info"]["7"]["knowledge_bases"] = ["SYNTH-KB-MARKER-A", "SYNTH-KB-MARKER-B"]
    source = tmp_path / "patient-with-markers.json"
    source.write_text(json.dumps(patient, ensure_ascii=False), encoding="utf-8")
    _, feedback = _write_sources(tmp_path, feedback_secrets=False)

    tenant_only = str(tmp_path / "tenant-only.json")
    Path(tenant_only).write_text(json.dumps({"$.agent_info.7.tenant_id": "目标租户（人工映射）"},
                                            ensure_ascii=False), encoding="utf-8")
    code, payload = _run_prepare(tmp_path, capsys, source, feedback, "--map", tenant_only)
    assert code == 2  # the repro: these used to be published verbatim
    assert "$.agent_info.7.knowledge_bases[0] (instance_specific_value)" in payload["error"]
    assert "$.agent_info.7.knowledge_bases[1] (instance_specific_value)" in payload["error"]
    assert not (delivery_dir / "agent.json").exists()

    partial = str(tmp_path / "partial.json")
    Path(partial).write_text(json.dumps({
        "$.agent_info.7.tenant_id": "目标租户（人工映射）",
        "$.agent_info.7.knowledge_bases[0]": "目标知识库甲（人工映射）"}, ensure_ascii=False), encoding="utf-8")
    code, payload = _run_prepare(tmp_path, capsys, source, feedback, "--map", partial)
    assert code == 2
    assert "$.agent_info.7.knowledge_bases[1] (instance_specific_value)" in payload["error"]
    assert "knowledge_bases[0]" not in payload["error"]

    complete = str(tmp_path / "complete.json")
    Path(complete).write_text(json.dumps({
        "$.agent_info.7.tenant_id": "目标租户（人工映射）",
        "$.agent_info.7.knowledge_bases[0]": "目标知识库甲（人工映射）",
        "$.agent_info.7.knowledge_bases[1]": "目标知识库乙（人工映射）"}, ensure_ascii=False), encoding="utf-8")
    code, review = _run_prepare(tmp_path, capsys, source, feedback, "--map", complete)
    assert code == 0, review.get("error", review)
    published = json.loads((delivery_dir / "agent.json").read_text(encoding="utf-8"))["agent_info"]["7"]
    assert published["knowledge_bases"] == ["目标知识库甲（人工映射）", "目标知识库乙（人工映射）"]


# --- secret parameter default / single example / several examples ---------------

@pytest.mark.parametrize("literal_key, literal, expected_paths", [
    ("default", "SYNTH-LITERAL-A", ["password.default"]),
    ("example", "SYNTH-LITERAL-A", ["password.example"]),
    ("examples", ["SYNTH-LITERAL-A", "SYNTH-LITERAL-B"], ["password.examples[0]", "password.examples[1]"]),
])
def test_secret_parameter_literals_block_publication(delivery_dir, tmp_path, capsys,
                                                      literal_key, literal, expected_paths):
    patient = _protected_export("digital_patient_stemi", with_secrets=False)
    patient["agent_info"]["7"]["tools"][1]["parameters"]["properties"]["password"] = {
        "type": "string", literal_key: literal}
    source = tmp_path / "patient-with-markers.json"
    source.write_text(json.dumps(patient, ensure_ascii=False), encoding="utf-8")
    _, feedback = _write_sources(tmp_path, feedback_secrets=False)

    code, payload = _run_prepare(tmp_path, capsys, source, feedback, "--map", _write_map(tmp_path))
    assert code == 2
    for suffix in expected_paths:
        assert f"tools[1].parameters.properties.{suffix} (secret_named_parameter_with_literal)" in payload["error"]
    for marker in ("SYNTH-LITERAL-A", "SYNTH-LITERAL-B"):
        assert marker not in json.dumps(payload, ensure_ascii=False)  # paths only, never the value

    mapping = {"$.agent_info.7.tools[1].parameters.properties."
               + suffix: "由运维在目标实例设置" for suffix in expected_paths}
    full_map = _write_map(tmp_path, mapping)
    code, payload = _run_prepare(tmp_path, capsys, source, feedback, "--map", full_map)
    assert code == 0, payload.get("error", payload)
    published = json.loads((delivery_dir / "agent.json").read_text(encoding="utf-8"))["agent_info"]["7"]
    definition = published["tools"][1]["parameters"]["properties"]["password"]
    assert definition["type"] == "string"  # the parameter definition itself survives
    assert "SYNTH-LITERAL" not in json.dumps(published, ensure_ascii=False)


# --- C: temp-file creation failure leaves no empty target, direct retry works ----

def test_temp_creation_failure_leaves_no_empty_target_and_direct_retry_succeeds(
        delivery_dir, tmp_path, monkeypatch, capsys):
    patient, feedback = _write_sources(tmp_path)
    map_file = _write_map(tmp_path)
    before = _dir_snapshot(delivery_dir)

    state = {"fail": True}
    real_mkstemp = tempfile.mkstemp

    def flaky_mkstemp(*args, **kwargs):
        if state["fail"]:
            raise OSError(28, "simulated: cannot create temporary file")
        return real_mkstemp(*args, **kwargs)

    # A module-local stub, not a global patch: the fixture's DELIVERABLES override must survive.
    monkeypatch.setattr(prepare_exports, "tempfile", SimpleNamespace(mkstemp=flaky_mkstemp))

    code, payload = _run_prepare(tmp_path, capsys, patient, feedback, "--map", map_file)
    assert code == 2
    assert "simulated: cannot create temporary file" in payload["error"]
    # The repro: an empty agent.json used to remain and the retry was refused as "已存在".
    assert not (delivery_dir / "agent.json").exists()
    assert not (delivery_dir / "feedback" / "agent.json").exists()
    assert _leftover_temp_files(delivery_dir) == []
    assert _dir_snapshot(delivery_dir) == before  # every existing file is byte-identical

    state["fail"] = False  # same directory, same command: the direct retry must succeed
    code, payload = _run_prepare(tmp_path, capsys, patient, feedback, "--map", map_file,
                                 "--review-out", str(tmp_path / "review.json"))
    assert code == 0, payload.get("error", payload)
    assert json.loads((delivery_dir / "agent.json").read_text(encoding="utf-8"))["agent_id"] == 7
    assert (delivery_dir / "feedback" / "agent.json").is_file()
    assert _leftover_temp_files(delivery_dir) == []
    after = _dir_snapshot(delivery_dir)
    assert all(after[name] == content for name, content in before.items())  # untouched originals


# --- one batch of synthetic markers across every output channel ------------------

MARKERS = ("SYNTH-KB-MARKER", "SYNTH-TENANT-MARKER", "SYNTH-URL-HOST", "SYNTH-LITERAL-MARKER")


def _marked_exports():
    patient = _protected_export("patient-" + CREDENTIAL_MARKER, with_secrets=False)
    agent = patient["agent_info"]["7"]
    agent["tenant_id"] = "SYNTH-TENANT-MARKER"
    agent["knowledge_bases"] = ["SYNTH-KB-MARKER"]
    agent["callback_url"] = "http://SYNTH-URL-HOST.internal:9000/hook"
    agent["tools"][1]["parameters"]["properties"]["password"] = {
        "type": "string", "default": "SYNTH-LITERAL-MARKER"}
    feedback = _protected_export("feedback_reviewer", with_secrets=False, role="feedback")
    feedback["agent_info"]["7"]["tenant_id"] = "SYNTH-TENANT-MARKER"
    feedback["agent_info"]["7"]["knowledge_bases"] = ["SYNTH-KB-MARKER"]
    return patient, feedback


MARKER_MAP = {
    "$.agent_info.7.tenant_id": "目标租户（人工映射）",
    "$.agent_info.7.knowledge_bases[0]": "目标知识库（人工映射）",
    "$.agent_info.7.callback_url": "https://目标实例（人工映射）/hook",
    "$.agent_info.7.tools[1].parameters.properties.password.default": "由运维在目标实例设置",
}


def test_markers_are_absent_from_public_review_stdout_and_stderr(delivery_dir, tmp_path, capsys):
    patient, feedback = _marked_exports()
    patient_path = tmp_path / "protected-patient.json"
    feedback_path = tmp_path / "protected-feedback.json"
    patient_path.write_text(json.dumps(patient, ensure_ascii=False), encoding="utf-8")
    feedback_path.write_text(json.dumps(feedback, ensure_ascii=False), encoding="utf-8")
    review_out = tmp_path / "review.json"

    # Refused first: the error output lists field locations, never the values.
    code, payload = _run_prepare(tmp_path, capsys, patient_path, feedback_path)
    assert code == 2
    for marker in (*MARKERS, CREDENTIAL_MARKER):
        assert marker not in json.dumps(payload, ensure_ascii=False)

    map_file = tmp_path / "map.json"
    map_file.write_text(json.dumps(MARKER_MAP, ensure_ascii=False), encoding="utf-8")
    capsys.readouterr()  # drop the refused run's output; the next capture is the published run
    code, payload = _run_prepare(tmp_path, capsys, patient_path, feedback_path, "--map", str(map_file),
                                 "--review-out", str(review_out))
    assert code == 0, payload.get("error", payload)
    captured = capsys.readouterr()

    channels = {
        "public agent.json": (delivery_dir / "agent.json").read_text(encoding="utf-8"),
        "public feedback/agent.json": (delivery_dir / "feedback" / "agent.json").read_text(encoding="utf-8"),
        "review.json": review_out.read_text(encoding="utf-8"),
        "stdout": captured.out,
        "stderr": captured.err,
    }
    leaked = {channel: [marker for marker in (*MARKERS, CREDENTIAL_MARKER) if marker in text]
              for channel, text in channels.items()}
    assert leaked == {channel: [] for channel in channels}

    # The wiring the import needs is still there after all of that.
    published = json.loads(channels["public agent.json"])["agent_info"]["7"]
    assert published["max_tokens"] == 512
    assert published["tools"][0]["parameters"]["required"] == ["turn_token"]
    assert published["tools"][0]["parameters"]["properties"]["turn_token"] == {"type": "string"}
    assert published["tools"][1]["parameters"]["properties"]["fact_ids"]["items"] == {"type": "string"}
    review = json.loads(channels["review.json"])
    assert review["exports"][0]["source_sha256_of_original_bytes"] == \
        __import__("hashlib").sha256(patient_path.read_bytes()).hexdigest()


# --- two real processes racing on the same directory -----------------------------

def _sandbox(tmp_path: Path) -> Path:
    """A throwaway checkout layout so real subprocesses target a temporary package directory."""
    sandbox = tmp_path / "sandbox"
    (sandbox / "scripts").mkdir(parents=True)
    for name in ("prepare_delivery_exports.py", "verify_delivery_package.py"):
        shutil.copy(ROOT / "scripts" / name, sandbox / "scripts" / name)
    package = sandbox / PKG_REL
    (package / "feedback").mkdir(parents=True)
    (package / "mcps").mkdir(parents=True)
    real = ROOT / PKG_REL
    for name in ("README.md", "IMPORT.md", "CHECKLIST.md"):
        shutil.copy(real / name, package / name)
    shutil.copy(real / "mcps" / "mcp-config.example.json", package / "mcps" / "mcp-config.example.json")
    return sandbox


def test_two_real_processes_racing_on_the_same_temporary_directory(tmp_path):
    sandbox = _sandbox(tmp_path)
    package = sandbox / PKG_REL
    patient, feedback = _write_sources(tmp_path)
    map_file = _write_map(tmp_path)
    review_out = tmp_path / "shared-review.json"
    command = [sys.executable, "-X", "utf8", str(sandbox / "scripts" / "prepare_delivery_exports.py"),
               "--patient", str(patient), "--feedback", str(feedback), "--map", map_file,
               "--review-out", str(review_out)]

    processes = [subprocess.Popen(command, cwd=str(sandbox), stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                  encoding="utf-8", errors="replace") for _ in range(2)]
    outputs = [process.communicate(timeout=120) for process in processes]
    exits = sorted(process.returncode for process in processes)
    assert exits == [0, 2], outputs  # exactly one publisher, one clean refusal

    payloads = [json.loads(out) for out, _ in outputs]
    winner = next(payload for payload in payloads if payload.get("ok") is True)
    loser = next(payload for payload in payloads if payload.get("ok") is False)
    assert loser["rolled_back"] == []  # the loser never removes the winner's files
    assert "已存在" in loser["error"] or "File exists" in loser["error"]

    assert sorted(path.relative_to(package).as_posix() for path in package.rglob("*") if path.is_file()) == [
        "CHECKLIST.md", "IMPORT.md", "README.md", "agent.json",
        "feedback/agent.json", "mcps/mcp-config.example.json"]
    assert json.loads((package / "agent.json").read_text(encoding="utf-8"))["agent_id"] == 7
    assert json.loads((package / "feedback" / "agent.json").read_text(encoding="utf-8"))["agent_id"] == 7
    assert _leftover_temp_files(package) == []
    assert json.loads(review_out.read_text(encoding="utf-8"))["ok"] is True
    assert winner["package_verification"]["offline_verified"] is True
