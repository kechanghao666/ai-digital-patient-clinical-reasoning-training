# Nexent platform readiness check (2026-12-02)

This is a read-only readiness check for the requested O1 import/rebind/publish and real O10 latency work. It does not claim that a real Nexent conversation, import, publish, clinical review, or official acceptance occurred.

## Observed now

- The local Nexent Docker service group was running: web, runtime, config, MCP, northbound, and data-process. The host mappings observed were web `127.0.0.1:3000` and northbound `127.0.0.1:5013`.
- A read-only HTTP `HEAD` to `http://127.0.0.1:3000` returned 200 (`text/html; charset=utf-8`).
- Both required public export destinations are absent: `deliverables/AgentsHub/行业智能体/医疗/AI数字病人临床思维训练/agent.json` and `.../feedback/agent.json`.
- The current PowerShell process did not have the service environment variables `NEXENT_BASE_URL`, `NEXENT_API_KEY`, `MCP_SERVICE_TOKEN`, `NEXENT_PATIENT_AGENT`, or `NEXENT_FEEDBACK_AGENT`. This checks only this process environment; protected service configuration was not inspected.
- Edge was already being used by the user. Two attempts to navigate it to the local UI were interrupted by the Computer Use engine detecting user input. No browser navigation or platform state change completed; no alternate UI-control path was used.

## Existing dated evidence (not a fresh live validation)

The 2026-12-01 package check recorded candidate role schemas accepted by the local Nexent container, but no new target-instance import, knowledge binding, or provider latency remeasurement. The 2026-11-29 release gate records the final public exports as missing and new provider budget as zero. Neither dated record proves today's target-instance authorization or provider quota.

## Exact blockers and resume procedure

1. Provide the two authorized platform exports in a protected location outside the repository. Record source instance, export time, role/version, and source-file hashes; do not commit originals or credentials.
2. Provide an authorized target Nexent instance and an operator with import, MCP-tool scan, model/knowledge binding, and publish permissions. Configure service credentials through the protected service environment; do not put their values in logs or this repository.
3. Confirm an available provider budget before any real model call.
4. Run `scripts/prepare_delivery_exports.py` against the originals, review every resource mapping, and require `scripts/verify_delivery_package.py` to pass.
5. Import both roles to the target, scan/allowlist tools, rebind the role-specific models and feedback knowledge base, verify `allow_chat_metadata`, publish the selected versions, and record non-secret version/resource identifiers.
6. Run CASE-001 through CASE-005 end-to-end on that same target, preserving each training ID, case version, seal point, tool receipts, feedback source, failure/timeout, and real/simulator mode. Measure O10a click-to-first-visible answer and O10b click-to-complete-visible-and-persisted answer with the same request IDs. Count all attempts and do not retry failed paid calls.

No secrets were read. No provider calls, imports, rebindings, publishes, or model-budget changes were made in this check.

## Follow-up read-only check after owner delegation (2026-12-02)

- The owner authorized import/publish and use of the models associated with configured keys. No target instance URL, export directory outside the repository, or numeric spend ceiling was identified; no paid model request was made.
- Both expected export paths still return `False` in the repository, and a filename-only search outside `.git`, dependency folders, and virtual environments returned no `agent.json`. No home-directory or protected-configuration search was performed.
- `docker ps` showed the local Nexent service containers `nexent-web`, `nexent-northbound`, `nexent-runtime`, `nexent-config`, `nexent-mcp`, and `nexent-data-process` as `Up`; only the local web (`127.0.0.1:3000`) and northbound (`127.0.0.1:5013`) ports are published. Container environment and secret values were not inspected.
- The target URL therefore remains unknown. Local service health and user authorization do not identify which instance to modify or establish a spend ceiling. No UI navigation or platform state change was made.
- The reported alternate project path `E:\AI数字病人临床思维训练` is outside this worktree and was not inspected. File presence there is unknown; this session only searched the active repository/worktree.

## Owner authorization and isolated-worktree follow-up (2026-12-02)

- The owner clarified that the target is `http://127.0.0.1:3000`, authorized import/publish, and authorized use of models associated with configured keys without a numeric spend ceiling. This supersedes the earlier uncertainty about the target URL and owner authorization; it does not prove that the local service currently has those model credentials configured.
- A read-only `HEAD` request to the authorized target returned HTTP 200 (`text/html; charset=utf-8`). This proves only that the local web endpoint responds, not that agent imports, model calls, knowledge binding, or publishing work.
- A filename-only search of the explicitly named `E:\AI数字病人临床思维训练` directory found three pairs of `agent.json` filenames under `local-only`: one pair under `eval-forms-repro-20261129\before-sandbox`, one under `after-sandbox`, and one under `20261201-nexent-zero\delivery`. The files' contents, export provenance, and relationship to the live target were not inspected. The first two pairs are labeled as sandbox repro artifacts by their paths; none is treated as an approved Nexent export.
- That E: project directory is outside this active worktree and is the protected main checkout. Its files cannot be opened, hashed, copied, or imported from this session. The active worktree's official delivery directory still lacks the two reviewed export files. No secret values were read, no files copied, and no model call/import/rebind/publish was made.
- To proceed within the isolated worktree, place the two authorized original exports in a protected, untracked staging path accessible to this session (for example `local-only\incoming-nexent-exports` under this worktree), or open a session whose authorized workspace is the source project. Keep the originals out of Git; then run the documented preparation and verification workflow. The owner need not re-authorize the target or model spend.
