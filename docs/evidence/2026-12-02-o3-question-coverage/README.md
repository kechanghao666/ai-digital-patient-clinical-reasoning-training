# O3 question-coverage expansion (2026-12-02)

This engineering regression expands beyond the 2026-12-01 simulator review set, in which 15 of 20 questions focused on surgery or allergy. The new frozen set has 20 rounds across five synthetic draft cases: five open-ended chief-complaint questions, symptom/detail and multi-intent questions, and five unsupported-result, diagnosis, or unrecorded-time controls.

## Baseline

The pre-fix run used the exact case-file hashes in `evaluation/o3_question_coverage_20261202.json` and code at `7070a2a52bdbc003280fd644f4b1d4423b6a5058`. It produced **14/20 correct** in the local FastAPI API with the deterministic simulator. Preserve the raw baseline in `baseline.json`; it is not an expert review, blind test, real Nexent run, student result, or official O3 acceptance result.

The first attempt stopped during fixture-hash preflight because four historical case hashes were stale. No API round ran; the corrected current-HEAD hashes and the preflight note are recorded in the frozen dataset.

## Follow-up

The first post-code-fix run on the original oracle remained 14/20, with no unauthorized disclosure. Review found both remaining product defects and mismatches between several expected answers and the scope/completeness of their questions. The question set's expected facts and answer strings were therefore revised and the same simulator was rerun. This is an engineering regression, not an independent or blind assessment; the revised oracle and perfect result must not be presented as independent validation.

The original Windows revised-oracle run is in `after-oracle-revision.json`: 20/20 exact answers; omission, over-answer, unauthorized disclosure, inappropriate refusal, and interface failure all 0. API answers, persisted answers/events, and replayed answers/events matched for all rounds; temporary test data was removed. Its raw CRLF dataset SHA-256 is `d393db39f4b8dc560689ac47ae4e26048bfa515f0df13c1125590a954b5878ad`; report SHA-256: `2c4822a78449bb36e6a1f932b8dcb0effce84b77b23f58f773eb7aac97e898a4`.

The cross-platform rerun is in `after-oracle-revision-canonical.json`. The runner normalizes CRLF to LF before hashing the dataset, so its canonical SHA-256 is `3b265c62b07c5d3fb93c52c9bab2bd9995702dbfb00ecd43e6b09fedfa01b111` on Windows and Linux. The report's canonical LF SHA-256 is `f8206de09eedf4d0f6039b11de79b3fd3485b8b7450bd9e39025d63513c5b290`; its raw Windows CRLF SHA-256 is `4f3b1c31c5631cc323d873f4c4240b97a35aa7b564a7452f1855a82a31dc7a06`. Results are still a same-developer simulator regression, not independent review or acceptance.

The regression also asserts five open-ended chief-complaint questions, at least five compound questions, five unsupported-result/diagnosis/unrecorded-time controls, and four questions per synthetic case. `tests/test_natural_dialogue.py::test_o3_question_coverage_expansion_regression` runs the frozen set and checks the end-to-end response/persistence/replay invariants.

Validation: the focused O3 regression set (`test_natural_dialogue.py`, `test_conversational_questions.py`, `test_continuity.py`, `test_ask_event_atoms.py`, and `test_dka_gi_boundary.py`) passed **192/192**.

This remains a same-developer, same-rule-simulator result on synthetic draft cases. It is not a blind test, clinical review, real Nexent run, student result, or official O3 ≥95% acceptance. Independent review of the oracle and clinical appropriateness remain open.
