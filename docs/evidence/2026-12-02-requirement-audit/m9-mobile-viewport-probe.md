# M9 simulated mobile viewport probe (2026-12-02)

## Scope and result

This was a local synthetic-simulator browser run, not a physical phone test. Edge on Windows 11 used Playwright mobile/touch emulation at DPR 2, with no real model calls and isolated temporary application data.

| Simulated viewport | Full keyboard workflow | Layout checkpoints | Page errors | Console errors |
| --- | ---: | --- | ---: | --- |
| 390 × 844 CSS px | 34/34 passed | Login, task list, training, feedback each remained 390 px (`innerWidth` and document width) | 0 | 2 expected negative-path messages |
| 320 × 568 CSS px | 34/34 passed | Login, task list, training, feedback each remained 320 px (`innerWidth` and document width) | 0 | 2 expected negative-path messages |

The two console messages correspond to the deliberately rejected wrong-password attempt (`401`) and the intentionally failed ask request (`net::ERR_FAILED`) used to verify that retry preserves the student's input. They are not reported as a clean-console run. Intrinsically wide task-table and tab content stays in its own horizontal scroll area; it does not widen the page viewport.

The first 320 px run exposed an actual viewport expansion on the training page (320 to 388 CSS px). The mobile header and patient-monitor readouts were adjusted; the verified rerun held the page at 320 px through feedback.

## Reproduction and retained artifacts

From the repository root, build the frontend and run:

```powershell
uv run --with-requirements requirements.lock -- python web\e2e\student_keyboard.py --zoom 100 --viewport mobile390 <new-output-directory>
uv run --with-requirements requirements.lock -- python web\e2e\student_keyboard.py --zoom 100 --viewport mobile320 <new-output-directory>
```

Final local-only run directories: `local-only/m9-mobile390-verified-20261202-042422` and `local-only/m9-mobile320-verified-20261202-042422`. Both isolation records confirm temporary data removal. Source artifacts were SHA-256 pinned in those local-only `isolation.json` files; the browser run used the then-current working tree based on `25877309b977de553d9ff9c97bcf4b0869ab50d2`, marked dirty because the changes were not yet committed.

## Remaining acceptance

The probe demonstrates a responsive browser layout and keyboard workflow under emulation only. It does not validate an iOS/Android handset, a native soft keyboard, screen readers, full WCAG criteria, real students, or classroom usability. Those require physical devices and human reviewers.
