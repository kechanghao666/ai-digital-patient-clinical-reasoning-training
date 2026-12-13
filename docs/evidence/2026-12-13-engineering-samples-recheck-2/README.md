# O8 engineering sample rerun (2026-12-13)

This is a fresh execution of the repository's 12 deterministic engineering scenarios at code commit `af3f5504db64a8b4ffa1f8e97327ed15f9f42f47`.

## Result

- 12/12 scenarios completed; engineering assertions passed 12/12.
- Coverage: 5 normal scenarios, 5 configured-delay scenarios, and 2 boundary/idempotency scenarios.
- The run used FastAPI `TestClient`, the local deterministic simulator, and no LLM.
- `summary.json` records `formal_acceptance=false` and confirms the original business database hash did not change.
- Every scenario report records the case/version, source hashes, requests, responses, assertions, and limitations. Failure output must remain in the denominator in future reruns.

## Reproduce

From the repository root, using the pinned project virtual environment:

```powershell
.\.venv\Scripts\python.exe scripts\run_engineering_samples.py local-only/engineering-samples-rerun
```

The output path must not already exist; choose a new path if that example has already been used. This run checks engineering behavior only. Cases, scoring rules, clinical sources, and expected outcomes remain unreviewed by clinicians; the evidence does not satisfy the official clinical or student-evaluation requirement.
