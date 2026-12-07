# Live submission proof — HireMeOrElse Phase 3

Evidence that the submission engine's browser path works against REAL
Greenhouse / Lever / Ashby forms, collected 7 Dec 2026. Everything here
is **read-only**: pages are loaded and inspected, never filled, never
clicked, never submitted. No real application is ever created, and no
CAPTCHA is ever solved, retried, or bypassed.

## What lives here

| Path | What it is |
|---|---|
| `approval/live_driver.py` | The real Playwright driver implementing the engine's `BrowserDriver` protocol (CAPTCHA detection only — it reports, never solves). |
| `tests/test_live_driver.py` | Fixture tests (offline, always run) + live smoke tests (only with `HIREMEORELSE_LIVE=1`). |
| `live_proof/check_apply_urls.py` | Resolves every real apply URL and classifies it with the engine's SSRF guard + tier/router. |
| `live_proof/run_ashby_matrix.py` | The 20-form Ashby test matrix (R9 gate evidence). |
| `live_proof/observe_lever.py` | Lever hCaptcha observation on real Lever forms. |
| `live_proof/fixtures/` | The URL pools, fetched 7 Dec 2026 from the public ATS posting APIs (no scraping, no auth). |
| `live_proof/results/` | Dated JSON + Markdown results of each run. |

## How to run

```bash
# one-time setup (needs the egress proxy on this VM)
python -m venv .venv && .venv/bin/pip install pytest playwright
# no `playwright install` needed here: the driver reuses the Chromium
# already in ~/.cache/ms-playwright; otherwise run `playwright install chromium`

# fixture tests (offline) + existing engine regression
.venv/bin/python -m pytest tests/test_live_driver.py tests/test_submission.py -q

# live checks (read-only; needs network via the 127.0.0.1:18080 relay)
python live_proof/check_apply_urls.py
python live_proof/run_ashby_matrix.py
python live_proof/observe_lever.py

# live smoke tests inside the test file
HIREMEORELSE_LIVE=1 .venv/bin/python -m pytest tests/test_live_driver.py -v
```

Environment knobs: `HIREMEORELSE_PROXY` (default none — the driver
passes `--proxy-server` only when set; on this VM set it to
`http://127.0.0.1:18080`), `PLAYWRIGHT_CHROMIUM_PATH` (override the
browser binary).

## Hard rules (PRD §9)

- **Never solve, retry, or bypass a CAPTCHA.** The driver raises
  `CaptchaDetected` the moment a challenge appears; the engine hands
  the application off to a human.
- **Never submit a real application.** The matrix and observation
  scripts do not fill or click anything. The only code path that can
  click submit is `SubmissionEngine.submit`, which needs an explicit
  `SubmitAuthorization` token minted from an approved card + user
  confirmation.
- **Never automate LinkedIn or Indeed.** Their URLs fail the SSRF
  guard (see `check_apply_urls.py` negative controls) and are refused
  before any browser launches.
- **The Ashby gate stays closed** until a human reviews the matrix and
  calls `open_ashby_gate(flags, forms_tested)` — the matrix reports
  the count, it does not open the gate.
