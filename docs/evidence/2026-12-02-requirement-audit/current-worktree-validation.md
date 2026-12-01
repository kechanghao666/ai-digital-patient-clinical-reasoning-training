# Current worktree validation (2026-12-02)

## Engineering checks

- Base `HEAD` during the run: `25877309b977de553d9ff9c97bcf4b0869ab50d2`; the worktree was dirty. The sample runner records source SHA-256 values for its input tree.
- Python 3.11.18, pinned `requirements.lock`: **1004 passed, 1 failed** in the full suite. The sole failure was `tests/test_local_stack.py::test_full_loop_over_real_sockets`, which received a 504 after a 1.593 s local socket run. Re-running that test alone passed (**1/1**, 7.80 s). This is not a full-suite green result; no unrelated timeout/test changes were made.
- A separate exploratory Python 3.14 run is not used as the project result: Altair failed to import because its `TypedDict(closed=True)` declaration is unsupported by that runtime. The dashboard test passed under Python 3.11.18.
- Focused case lifecycle regression: **22 passed**, including M2 diff/rollback, immutable history, draft-only visibility, authorization, idempotent replay, conflict, and redaction of internal request identifiers from audit responses.
- Teacher synthetic browser probe: **49/49**. M9 touch-emulated mobile workflows: **34/34** at 390 × 844 and **34/34** at 320 × 568 CSS px. The mobile evidence and limits are in [the M9 probe](m9-mobile-viewport-probe.md).
- Frontend typecheck and production build passed. Generated `web/dist` assets are included with the source/UI changes.
- `git diff --check` passed.

## Synthetic sample batch

The current dirty source tree ran SIM-01 through SIM-12 using the simulator and temporary databases: **12/12 complete, 12/12 engineering-pass**, `formal_acceptance=false`, and `original_database_unchanged=true`. Full request/response evidence remains local-only at `local-only/engineering-samples-12-m2-m9-verified/`; it was not copied into the public package. `summary.json` SHA-256: `AFD78562CCCE03FD9BB8E0B12C7B00FCCCE0D4C3BE8F2A1964376D9C7F5E24D0`. The summary records the base `HEAD` and source fingerprints; it is not evidence of real Nexent calls or clinical acceptance.

## Nexent readiness and candidate files

- The authorized local endpoint renders the Nexent UI; `/zh/workbench` showed the unauthenticated welcome dialog with **Login** and **Register**. No sign-in, account creation, import, rebind, publish, or model request was made.
- The protected project directory contains a local-only candidate delivery with both role JSON files. The offline checker reports valid structure and no credential-pattern findings, but this is not provenance verification. Role names are explicitly candidate labels, populated model IDs are absent, and the accompanying run record says 0 new external model requests and no target import, knowledge binding, or provider-latency measurement. The sanitization review also leaves one tenant mapping path unresolved per role. The candidates remain outside the repository’s official delivery directory.
- The official delivery directory still fails offline verification because `agent.json` and `feedback/agent.json` are missing. No `KEY.txt`, cookies, protected environment, or request captures were read.
- The GitCode official discussion page again returned HTTP 418 on 2026-12-02. Web search surfaced only an index snapshot crawled 2026-11-01; it does not establish a current deadline, extension, or owner-specific decision.

These are engineering observations only. Real platform export provenance, authenticated target import/rebind/publish, provider latency, clinical review, student/expert evaluation, and organizer acceptance remain unverified.
