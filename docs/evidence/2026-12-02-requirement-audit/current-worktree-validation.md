# Current worktree validation (2026-12-02)

同日后续复核见[接续记录](../../第一阶段接续-20261202.md)。AtomGit 快进同步成功，第 71 楼可读取，全量复跑 1005 项通过。以下保留此前批次及其访问条件。

## Engineering checks

- Application-source commit verified: `2a0c87838a927a23dca2f0052240db79af6835bc` (the worktree was clean during that check). This ledger refresh is documentation-only. The sample runner described below ran earlier on a dirty worktree based at `25877309b977de553d9ff9c97bcf4b0869ab50d2` and records source SHA-256 values for its input tree.
- Python 3.11.18, pinned `requirements.lock`: **1004 passed, 1 failed** in the full suite. The sole failure was `tests/test_local_stack.py::test_full_loop_over_real_sockets`, which received a 504 after a 1.593 s local socket run. Re-running that test alone passed (**1/1**, 7.80 s). This is not a full-suite green result; no unrelated timeout/test changes were made.
- A separate exploratory Python 3.14 run is not used as the project result: Altair failed to import because its `TypedDict(closed=True)` declaration is unsupported by that runtime. The dashboard test passed under Python 3.11.18.
- Focused case lifecycle regression: **22 passed**, including M2 diff/rollback, immutable history, draft-only visibility, authorization, idempotent replay, conflict, and redaction of internal request identifiers from audit responses.
- Teacher synthetic browser probe: **49/49**. M9 touch-emulated mobile workflows: **34/34** at 390 × 844 and **34/34** at 320 × 568 CSS px. The mobile evidence and limits are in [the M9 probe](m9-mobile-viewport-probe.md).
- Frontend typecheck and production build passed. Generated `web/dist` assets are included with the source/UI changes.
- `git diff --check` passed.
- GitHub PR #1 checks for source commit `2a0c87838a927a23dca2f0052240db79af6835bc` completed successfully: verification, Python tests/sample runner/compileall, frontend typecheck/build/demo, dependency audits, and web checks all passed. This CI result is engineering evidence only.

## Synthetic sample batch

The earlier dirty source tree ran SIM-01 through SIM-12 using the simulator and temporary databases: **12/12 complete, 12/12 engineering-pass**, `formal_acceptance=false`, and `original_database_unchanged=true`. Full request/response evidence remains local-only at `local-only/engineering-samples-12-m2-m9-verified/`; it was not copied into the public package. `summary.json` SHA-256: `AFD78562CCCE03FD9BB8E0B12C7B00FCCCE0D4C3BE8F2A1964376D9C7F5E24D0`. The summary records the then-base `HEAD` and source fingerprints; it is not evidence of real Nexent calls or clinical acceptance.

## Nexent readiness and candidate files

- The authorized local endpoint renders the Nexent UI; `/zh/workbench` showed the unauthenticated welcome dialog with **Login** and **Register**. No sign-in, account creation, import, rebind, publish, or model request was made.
- The protected project directory contains a local-only candidate delivery with both role JSON files. The offline checker reports valid structure and no credential-pattern findings, but this is not provenance verification. Role names are explicitly candidate labels, populated model IDs are absent, and the accompanying run record says 0 new external model requests and no target import, knowledge binding, or provider-latency measurement. The sanitization review also leaves one tenant mapping path unresolved per role. The candidates remain outside the repository’s official delivery directory.
- The official delivery directory still fails offline verification because `agent.json` and `feedback/agent.json` are missing. No `KEY.txt`, cookies, protected environment, or request captures were read.
- The GitCode official discussion page again returned HTTP 418 on 2026-12-02. Web search surfaced only an index snapshot crawled 2026-11-01; it does not establish a current deadline, extension, or owner-specific decision.
- AtomGit `kechanghao/AgentsHub:topic1/development` remains at `7070a2a52bdbc003280fd644f4b1d4423b6a5058`. A noninteractive fast-forward push was attempted after confirming the target is an ancestor of the source; it failed because Git Credential Manager could not obtain a password (`fatal: unable to get password from user`). A follow-up `ls-remote` confirmed the branch did not change.

These are engineering observations only. The owner has authorized the local target `http://127.0.0.1:3000`, import/publish, and configured-model use without a numeric spend ceiling. The UI still requires the owner's secure sign-in; genuine platform exports and tenant mappings are missing. Real import/rebind/publish, provider latency, clinical review, student/expert evaluation, AtomGit push, and organizer acceptance remain unverified.
