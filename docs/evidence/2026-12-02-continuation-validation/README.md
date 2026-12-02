# First-phase continuation validation (2026-12-02)

All runs below had `HEAD=7070a2a52bdbc003280fd644f4b1d4423b6a5058`; the working tree was not clean and included the ongoing O3 code/test/documentation edits. The sample runner records SHA-256 fingerprints of the relevant current source files in its `summary.json`; the Git HEAD alone is not the complete source identity for these runs. These are engineering-only checks on synthetic cases and temporary databases; they are not clinical review, official acceptance, a real Nexent import, real student use, or supplier-model latency evidence.

## Five-case and 12-sample runs

- `docs/evidence/2026-12-02-five-case-engineering/`: SIM-01 through SIM-05, five specialty normal-path API closures, 5/5 complete and engineering-pass.
- `docs/evidence/2026-12-02-engineering-samples-12/`: SIM-01 through SIM-12, 12/12 complete and engineering-pass across five normal, five configured delay, and two boundary samples. `summary.json` records `formal_acceptance=false`, `original_database_unchanged=true`, per-case input/output/checks, versions and limitations.
- The scripts force `NEXENT_MODE=simulator`, use isolated temporary databases, label feedback `local_rules`, and remove temporary data. The 12-sample run does not include teacher browser review or clinician sign-off.
- The 12-sample summary SHA-256 is `3a154abdfe2cbab6710b2824189defea1a8b7672eee2a9271e869c8c4509bd9f`.

## Focused pytest runs

| Scope | Command result | Boundary |
| --- | --- | --- |
| O2/O4/O5-O7 cases, specialty flows, scoring and feedback | `tests/test_teacher_cases.py tests/test_five_specialties.py tests/test_cases_config.py tests/test_feedback_validation.py`: **95 passed** | API/engineering behavior only |
| M1-M5, M7, M10-M12 plus O5-O7 | Department catalog, case lifecycle, roster/templates, accounts, sensitive access, backup/restore, knowledge provenance/coverage, teacher export, turn filters/lifecycle, scoring/feedback: **277 passed** | The selected regression modules do not exercise external school policy, production operations, or real model output |
| M4/M8/M10/O14 supporting tools | `tests/test_delivery_and_forms_tools.py tests/test_reviewer_qualifications.py tests/test_data_backup_restore.py`: **39 passed** | Includes backup/restore tests also selected in the 277-test run; do not sum these counts as unique tests |

## Final verification on the updated worktree

- Full suite: **1005 passed** with Python 3.11.18 and the pinned `requirements.lock` dependencies. This includes the O3 20-round simulator regression; its preserved standalone evidence remains in [O3 coverage](../2026-12-02-o3-question-coverage/README.md). Neither result is independent review or official acceptance.
- Frontend: `npm ci --no-audit --no-fund`, `npm run typecheck`, and `npm run build` in `web/` all succeeded with Node 24.18.0. Generated assets matched `HEAD` byte-for-byte; no frontend asset change is part of this delivery.
- Browser: the isolated synthetic Edge probe passed all five checks, with zero browser console errors. It used temporary data, local auth, and the simulator; it did not navigate or alter the user's Edge session. See [browser probe evidence](browser-probe.json).
- Samples: reran SIM-01–SIM-12 against the final source tree in [the final package](../2026-12-02-engineering-samples-12-final/summary.json): **12/12 complete and engineering-pass**, `formal_acceptance=false`, and the original business database unchanged. Summary SHA-256 after LF normalization: `3616e4b4f2ecd40f3c1cc4966adae175718ee8437a3c6274bcb46287019a1d10`. The earlier runs remain preserved separately.

O10a/O10b real latency was not rerun: the formal role exports are absent and no real target-instance run was performed. Protected service configuration was not inspected. See [platform readiness](../2026-12-02-platform-readiness/README.md).
