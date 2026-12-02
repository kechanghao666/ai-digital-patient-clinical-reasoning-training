#!/usr/bin/env python3
"""Prepare public delivery exports from PROTECTED Nexent platform exports.

The official ``agent.json`` / ``feedback/agent.json`` must come from real platform exports — they
are never hand-written. This tool takes the two protected originals (kept outside the repository),
checks the Nexent export structure, applies the redactions IMPORT.md step 4 documents, publishes
the public copies into the delivery directory and produces a sanitisation review artifact listing
every change and every remaining human-review item. It re-uses the package verifier as the last
gate.

Redaction deliberately distinguishes three things:
- credential VALUES (pattern-matched strings) are redacted everywhere, including inside prompts;
- secret-named KEYS (an exact name set: ``api_key``, ``password``, ``mcp_service_token``, ...)
  have their values redacted *outside* tool-parameter definitions;
- parameter NAMES and DEFINITIONS (``parameters``/``properties``/``required`` subtrees, including
  ``turn_token`` and ``max_tokens``) are preserved untouched — redacting them would break the
  importable tool wiring.

Publishing is transactional AND fail-closed on instance-specific values: internal URLs,
tenant/knowledge-base identifiers and secret-named parameter defaults are *not* safe to publish
verbatim — they block the write with their exact field locations until the operator supplies
``--map`` (path → replacement, recorded as human-mapped). A plain business object that merely
happens to have an ``items`` key is NOT treated as a tool schema, so secret-named keys inside it
are still redacted.

Both sources are read, parsed, structured-checked and sanitised in memory BEFORE anything is
written; destinations are exclusively claimed (O_EXCL) and published via temp+rename; any later
failure (package verification, review artifact) rolls the new files back, so a failed run never
leaves a half-generated package that a retry would refuse. Cleanup failures are reported instead
of being swallowed.

This is preparation, not provenance: the platform export itself, role bindings and the target-
instance import still require separate human review.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from verify_delivery_package import CREDENTIAL, DELIVERABLES, verify  # noqa: E402

# Exact key names (case-insensitive) whose scalar values are credentials by name. Deliberately
# exact, not substring: ``max_tokens`` and ``turn_token`` are configuration/parameter names that
# must survive sanitisation.
SECRET_KEY_NAMES = frozenset({
    "api_key", "apikey", "secret", "secret_key", "password", "passwd", "cookie", "cookies",
    "authorization", "credentials", "private_key", "mcp_service_token", "access_token",
    "refresh_token", "session_token", "id_token", "auth_token", "client_secret",
})
# Keys whose string values reference source-instance resources and must be human-mapped before
# publication (IMPORT.md step 4). Values under these keys block the write until mapped.
INSTANCE_KEYS = re.compile(r"tenant[_-]?id|knowledge[_-]?base|base[_-]?url|callback|webhook", re.I)
# Subtrees that describe tool/parameter wiring; their keys and structure are import-critical.
# NOTE: only ``parameters``/``schema`` OPEN a schema context; ``properties``/``required``/``items``
# continue one. A plain business object with an ``items`` key is therefore still sanitised.
SCHEMA_OPEN_KEYS = frozenset({"parameters", "schema"})
# Keys (inside a schema subtree) that carry a literal default/example for a secret-named
# parameter; such literals cannot be published and must be mapped or removed by the operator.
LITERAL_KEYS = re.compile(r"^(default|example|examples)$", re.I)
FLAG_URL = re.compile(r"https?://(?!nexent\.test)[^\s\"<>]+", re.I)


def _walk(value: Any, path: str, in_schema: bool, redactions: list[dict], flags: list[dict],
          blocking: list[dict]) -> Any:
    """Redact/flag in place; record (path, kind) only — never the secret itself."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            child_path = f"{path}.{key}"
            child_schema = in_schema or str(key) in SCHEMA_OPEN_KEYS
            if not child_schema and str(key).lower() in SECRET_KEY_NAMES:
                if item not in (None, "", False, True):
                    redactions.append({"path": child_path, "kind": "secret_key"})
                result[key] = "<redacted>"
                continue
            if child_schema and str(key).lower() in SECRET_KEY_NAMES:
                flags.append({"path": child_path, "kind": "secret_named_parameter_preserved"})
            if INSTANCE_KEYS.search(str(key)):
                if isinstance(item, str) and item.strip():
                    blocking.append({"path": child_path, "kind": "instance_specific_value"})
                elif isinstance(item, list):
                    for li, lv in enumerate(item):
                        if isinstance(lv, str) and lv.strip():
                            blocking.append({"path": f"{child_path}[{li}]",
                                             "kind": "instance_specific_value"})
            result[key] = _walk(item, child_path, child_schema, redactions, flags, blocking)
        return result
    if isinstance(value, list):
        return [_walk(item, f"{path}[{index}]", in_schema, redactions, flags, blocking)
                for index, item in enumerate(value)]
    if isinstance(value, str):
        if CREDENTIAL.search(value):
            redactions.append({"path": path, "kind": "credential_pattern"})
            # Redact only the matched substrings so surrounding content (e.g. a prompt) survives.
            return CREDENTIAL.sub("<redacted>", value)
        if FLAG_URL.search(value):
            blocking.append({"path": path, "kind": "internal_url"})
            return value
        return value
    return value


def _literal_check(value: Any, path: str, in_schema: bool, blocking: list[dict]) -> None:
    """Flag secret-named schema properties (recursively, through lists) with a literal default."""
    if isinstance(value, list):
        for index, item in enumerate(value):
            _literal_check(item, f"{path}[{index}]", in_schema, blocking)
        return
    if not isinstance(value, dict):
        return
    for key, item in value.items():
        child_path = f"{path}.{key}"
        child_schema = in_schema or str(key) in SCHEMA_OPEN_KEYS
        if child_schema and str(key).lower() in SECRET_KEY_NAMES and isinstance(item, dict):
            for literal_key, literal in item.items():
                if not LITERAL_KEYS.match(str(literal_key)):
                    continue
                # One literal (``default``/``example``) or several (``examples``): every non-empty
                # string is a value that cannot be published and must be mapped or removed.
                literals = literal if isinstance(literal, list) else [literal]
                for index, entry in enumerate(literals):
                    if isinstance(entry, str) and entry.strip():
                        suffix = f"[{index}]" if isinstance(literal, list) else ""
                        blocking.append({"path": f"{child_path}.{literal_key}{suffix}",
                                         "kind": "secret_named_parameter_with_literal"})
        _literal_check(item, child_path, child_schema, blocking)


def _structural_summary(data: dict) -> dict | None:
    """Built from the SANITISED structure so credentials in names never enter the review."""
    root_id = data.get("agent_id")
    agent = data.get("agent_info", {}).get(str(root_id)) if isinstance(data, dict) else None
    if not isinstance(agent, dict) or str(agent.get("agent_id")) != str(root_id) \
            or not str(agent.get("prompt") or "").strip():
        return None
    return {"agent_id": root_id, "name": agent.get("name"), "display_name": agent.get("display_name"),
            "max_steps": agent.get("max_steps"), "prompt_sha256": hashlib.sha256(
                str(agent.get("prompt")).encode("utf-8")).hexdigest()}


def _provenance(source: Path, raw: bytes) -> dict:
    return {
        "source_file": source.name,
        "source_sha256_of_original_bytes": hashlib.sha256(raw).hexdigest(),
        "bom_present": raw.startswith(b"\xef\xbb\xbf"),
        "newline_style": "crlf" if b"\r\n" in raw else "lf",
    }


def _apply_path(data: Any, path: str, replacement: Any) -> Any:
    """Set ``replacement`` at a ``$.a.b[0].c`` style path; raises ValueError if it doesn't exist."""
    if not path.startswith("$."):
        raise ValueError(f"映射路径必须以 $. 开头：{path}")
    tokens: list[Any] = []
    for part in path[2:].split("."):
        head = part
        while head:
            open_bracket = head.find("[")
            if open_bracket == -1:
                if head:
                    tokens.append(head)
                break
            if open_bracket:
                tokens.append(head[:open_bracket])
            index = head[open_bracket:head.index("]") + 1]
            tokens.append(int(index[1:-1]))
            head = head[head.index("]") + 1:]
    node = data
    walked = "$"
    for token in tokens[:-1]:
        walked += f".{token}" if isinstance(token, str) else f"[{token}]"
        try:
            node = node[token]
        except (KeyError, IndexError, TypeError) as exc:
            raise ValueError(f"映射路径不存在：{path}（{walked}）") from exc
    last = tokens[-1]
    walked += f".{last}" if isinstance(last, str) else f"[{last}]"
    if isinstance(last, int):
        if not isinstance(node, list) or last >= len(node):
            raise ValueError(f"映射路径不存在：{path}（{walked}）")
    elif not isinstance(node, dict) or last not in node:
        raise ValueError(f"映射路径不存在：{path}（{walked}）")
    node[last] = replacement
    return data


def _claim_and_write(destination: Path, text: str, temp_errors: list[str]) -> None:
    """Exclusively claim the destination, then publish the content atomically.

    The O_CREAT|O_EXCL claim makes concurrent preparation of the same package refuse cleanly.
    Temp-file write or replace failures are recorded and re-raised; the claim is removed by the
    caller's rollback so the retry sees a clean directory.
    """
    destination.parent.mkdir(parents=True, exist_ok=True)
    handle = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(handle)
    descriptor: int | None = None
    temp: str | None = None
    try:
        descriptor, temp = tempfile.mkstemp(dir=destination.parent, prefix=f".{destination.name}.")
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        os.replace(temp, destination)
    except OSError:
        if descriptor is not None:
            try:
                os.close(descriptor)
            except OSError:
                pass
        for leftover in filter(None, (temp, destination)):
            try:
                os.unlink(leftover)
            except OSError:
                temp_errors.append(f"占位/临时文件清理失败：{leftover}")
        raise


def _discard_claim(destination: Path, cleanup_failures: list[str]) -> None:
    try:
        destination.unlink()
    except OSError as exc:
        cleanup_failures.append(f"{destination}: {exc}")


def _parse_source(source: Path, destination: Path, mapping: dict[str, str] | None) -> dict:
    """Read, structure-check, sanitise and map one protected export entirely in memory."""
    raw = source.read_bytes()
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError(f"{source.name}: 不是有效的 JSON 导出") from exc
    summary = _structural_summary(data) if isinstance(data, dict) else None
    if summary is None:
        raise ValueError(f"{source.name}: 缺少 Nexent 导出结构（agent_id/agent_info/prompt）")

    redactions: list[dict] = []
    flags: list[dict] = []
    blocking: list[dict] = []
    cleaned = _walk(data, "$", False, redactions, flags, blocking)
    _literal_check(cleaned, "$", True, blocking)
    mapped: list[dict] = []
    not_present: list[str] = []
    if mapping:
        for map_path, replacement in mapping.items():
            try:
                cleaned = _apply_path(cleaned, map_path, replacement)
            except ValueError:
                # One shared map covers both roles; a path that only exists in the other role's
                # export is "not applicable here" and recorded, not an error.
                not_present.append(map_path)
                continue
            mapped.append({"path": map_path, "replacement_recorded": True})
        blocking = [issue for issue in blocking if issue["path"] not in mapping]
    text = json.dumps(cleaned, ensure_ascii=False, indent=2) + "\n"
    leftover = CREDENTIAL.search(text)
    if leftover:
        raise ValueError(f"{source.name}: 脱敏后仍命中凭据模式，拒绝写出")
    if blocking:
        locations = "; ".join(f"{issue['path']} ({issue['kind']})" for issue in blocking)
        raise ValueError(
            f"{source.name}: 存在无法安全公开的实例专属值，须通过 --map 人工映射后再发布 — {locations}")
    # The review summary describes what is actually PUBLISHED: it is derived from the sanitised and
    # mapped content, never from the original, so a credential inside a name or display name cannot
    # leak into the review report after it was redacted in the public copy.
    return {
        # Written to disk only. main() strips it before building the review, so neither the review
        # JSON nor stdout carries a second copy of the full public text.
        "public_text": text,
        "source_file": source.name,
        **_provenance(source, raw),
        "destination": destination.relative_to(ROOT).as_posix()
        if destination.is_relative_to(ROOT) else str(destination),
        "structure": _structural_summary(cleaned),
        "redactions": redactions,
        "human_mapped": mapped,
        "map_paths_not_present": not_present,
        "human_review_flags": flags,
        "note": "本副本为脱敏生成件；平台导出原件保留在受保护目录，导出真实性、角色绑定与目标实例导入仍须人工审查。",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="从受保护平台导出生成脱敏公开副本（不代写导出）")
    parser.add_argument("--patient", required=True, help="受保护的病人智能体平台导出 JSON 路径")
    parser.add_argument("--feedback", required=True, help="受保护的反馈智能体平台导出 JSON 路径")
    parser.add_argument("--map", default=None, help="实例专属值人工映射 JSON（路径→替换值）")
    parser.add_argument("--review-out", default=None, help="脱敏审查工件输出路径（JSON；不填则仅打印）")
    args = parser.parse_args()

    mapping = None
    if args.map:
        map_path = Path(args.map)
        if not map_path.is_file():
            print(json.dumps({"ok": False, "error": f"映射文件不存在：{map_path}"}, ensure_ascii=False))
            raise SystemExit(2)
        mapping = json.loads(map_path.read_text(encoding="utf-8-sig"))

    targets = [(Path(args.patient), DELIVERABLES / "agent.json"),
               (Path(args.feedback), DELIVERABLES / "feedback" / "agent.json")]
    written: list[Path] = []
    cleanup_failures: list[str] = []
    try:
        # Phase 1: read, parse, structure-check and sanitise BOTH sources entirely in memory.
        # Nothing is written until both sides are ready, so a missing/corrupt second source can
        # never leave the first copy behind and a retry directly succeeds.
        if args.review_out and Path(args.review_out).resolve().is_relative_to(DELIVERABLES.resolve()):
            raise ValueError("审查工件须写到公开交付目录之外")
        records = [_parse_source(source, destination, mapping) for source, destination in targets]
        for _, destination in targets:
            if destination.exists():
                raise ValueError(f"{destination} 已存在；公开副本只生成一次，复查走人工流程")
        if args.review_out and Path(args.review_out).exists():
            raise ValueError(f"{Path(args.review_out)} 已存在；审查工件不覆盖")

        # Phase 2: publish, verify, then the review artifact. Any failure rolls back.
        for record, (_, destination) in zip(records, targets):
            _claim_and_write(destination, record["public_text"], cleanup_failures)
            written.append(destination)
        package = verify(DELIVERABLES)
        if not package.get("offline_verified"):
            raise ValueError("包验证未通过；已回滚本次写入")
        review = {
            "ok": True,
            "exports": [{key: value for key, value in record.items() if key != "public_text"}
                        for record in records],
            "package_verification": package,
            "pending_human_review": [
                "平台导出真实性与版本授权",
                "工具/知识库/allow_chat_metadata 角色绑定逐项核对",
                "human_review_flags 与 human_mapped 中的实例专属资源映射",
                "目标实例导入与五病例闭环",
            ],
        }
        review_text = json.dumps(review, ensure_ascii=False, indent=2) + "\n"
        if args.review_out:
            review_path = Path(args.review_out)
            _claim_and_write(review_path, review_text, cleanup_failures)
            written.append(review_path)
        print(review_text)
        raise SystemExit(0)
    except (ValueError, OSError) as exc:
        for path in written:
            _discard_claim(path, cleanup_failures)
        error_payload = {"ok": False, "error": str(exc),
                         "rolled_back": [str(path) for path in written]}
        if cleanup_failures:
            error_payload["cleanup_failed"] = cleanup_failures
        print(json.dumps(error_payload, ensure_ascii=False, indent=2))
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
