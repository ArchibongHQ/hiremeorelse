# HireMeOrElse — Phase 3: Approval Interface + Submission Engine

Copyright (c) 2026 Peter Archibong (ArchibongHQ). AGPL-3.0.

Phase 3 of the HireMeOrElse build (PRD §8, §9, §10; Plan §8, §9).
Stdlib Python only — no pip installs, no new dependencies. No live
browser and no live network anywhere in this phase: the submission
engine is built against a driver **protocol**, with a fake driver for
tests. A real Playwright/Patchright driver is supplied by the desktop
shell (or a later phase) and is recorded as open work below.

## What is here

```
approval/
  approval.py        Approval cards, fit breakdown, verification badge, queue
  submission.py      Autonomy ladder, tiers, safeguards, driver protocol,
                     fake driver, rate limiter, submit-once lock, log,
                     SMTP email submission
  handoff.py         Graceful handoff (manual submission required)
  tracker_updates.py Tracker status wiring (PRD §10, 19 columns)
tests/
  helpers.py         Fake clock, card/request factories, fake SMTP/browser
  test_approval.py   Cards, batch approval, P1/P2 interface checks
  test_submission.py Ladder, tiers, all safeguards
  test_email_handoff.py  Email MIME + handoff
  test_tracker.py    Vocabulary, transitions, auto dates, P0 agreement
```

Run the suite (from this directory):

```
python3 -m unittest discover -s tests -v
```

## Approval flow

1. Phase 2 hands over a `TailoringPackage` (verified PDF + diff) and a
   P1 `FitScore`. `ApprovalCard` is built from them:
   `fit_breakdown_from_p1()`, `diff_from_p2()`,
   `verification_badge_from_p2()`, `cost_for_application()` (P0
   `CostLedger` records; CLI-backend records contribute $0.00).
2. The card shows: job summary (company, title, location, source URL,
   posting age), side-by-side diff, cover-letter preview, per-dimension
   fit breakdown, verification badge, cost per application.
3. Actions: **Approve → Submit**, **Edit** (returns the LaTeX sources;
   after editing, re-run Phase 2 and call `update_materials()`),
   **Reject** with optional reason.
4. **Batch approval** is allowed only after diffs have been reviewed:
   every card must have `diff_viewed=True` (set by
   `mark_diff_viewed()`). One unviewed card refuses the **whole**
   batch — no partial approvals. A card whose materials were updated
   after review has its flag reset and must be reviewed again.
5. The queue is independent: `pending` is a first-class state, not an
   error. Approving one card never touches the others.

**Verification rule (spec ambiguity resolved):** PRD §4 says a draft
that fails verification never reaches the approval queue, while §8
says the card shows the badge *or the specific failure reason* — so a
failed card can exist (the badge names the failing assertion). The
resolution: such a card can be built and shown, but `approve()`
refuses it. The user must Edit, fix the LaTeX, and re-verify; a failed
PDF is never submittable.

## Autonomy ladder (L1 / L2 / L3)

| Level | Meaning | Gate |
|---|---|---|
| L1 | Approve-each (default) | Approved card + explicit user confirmation (double opt-in) |
| L2 | Auto-apply above a score on Tier A | Tier A proven **and** explicit opt-in |
| L3 | Full autopilot up to the daily cap (100) | Same as L2, plus the daily cap |

`ReliabilityFlags` defaults to **everything off**. The gates are
opened only by named functions, never by a config flip:

- `enable_tier_a_after_proof(flags)` — call only after Phase 3 proves
  Tier A (Greenhouse/Lever) reliability on real forms.
- `enable_autonomy(flags, "L2"|"L3", opt_in=True)` — refuses unless
  Tier A is proven **and** `opt_in=True` is passed explicitly.
- `authorize_auto_submit(flags, level, lead_id, fit_total)` — mints
  the auto token; refuses below the score bar (default 76, the tailor
  bar) or when the level is not enabled.
- `decide_auto_submit(...)` returns `"auto"` or a refusal reason.

## Reliability tiers

| Tier | Sources | Behaviour |
|---|---|---|
| A | Greenhouse, Lever | Clean automated submit via `BrowserDriver` |
| B | Ashby | **Handoff first.** Automation only when the test-matrix gate is open: `open_ashby_gate(flags, forms_tested)` requires ≥ 20 real forms (R9); fewer raises and the gate stays closed |
| C | Workable | **Handoff only, always.** Automation is never attempted (Cloudflare Turnstile) |
| Email | SMTP | Supported from day one, PDF attached |
| Unknown | anything else | Handoff — automation is never attempted on an unclassified source |

## Safeguards (all enforced in code, all tested)

- **Rate limit:** 5 submissions/hour per source domain; the 6th is
  refused and logged as `rate_limited`. The window rolls off after an
  hour; the limit is per-domain, not global.
- **Submit-once lock:** never apply twice to the same lead ID.
  In-memory, optionally backed by a JSON file so it survives a
  restart. The lock is released when an attempt fails before any
  submission happened, so a later retry is still possible.
- **Submission log:** every attempt is recorded with timestamp,
  status, tier, domain, attempt count, error, and screenshot path on
  failure.
- **Retries:** at most **one** retry (two attempts total). A CAPTCHA
  failure is **never** retried and never bypassed — it becomes a
  handoff. Rate-limit, SSRF, authorisation, DOM-not-ready, deadline,
  and dangerous-click refusals are also never retried.
- **Double opt-in:** L1 needs an approved card **and** an explicit
  user confirmation. L2/L3 need the reliability flag **and** the
  explicit opt-in.
- **DOM-verified ready only:** the driver must report resume uploaded
  **and** ≥ 1 field filled (`DriverReadiness`); submit refuses
  otherwise, before any field is filled or any click happens.
- **Vision/LLM can never authorise a submit:** `submit()` accepts
  only a `SubmitAuthorization` token, minted solely by
  `authorize_submit()` (approved card + confirmation) or
  `authorize_auto_submit()` (L2/L3 path). A screenshot analysis
  result — a string, a dict, anything that is not a token — is
  refused, and a token minted for one lead cannot authorise another.
- **SSRF guard before browser launch:** the apply URL must be `https`,
  with no credentials, no non-standard port, no IP literal / localhost,
  and a host on the ATS allowlist (`greenhouse.io`, `lever.co`,
  `ashbyhq.com`, `workable.com`). Anything else is refused before the
  browser is launched (verified in tests: the fake driver records zero
  calls).
- **45s deadline** per submission attempt, checked before/after every
  driver step (injectable monotonic clock).
- **Dangerous-click guard:** clicks on pay / purchase / checkout /
  authorise-payment controls are refused.
- **Daily cap:** 100 submissions/day (D3 ceiling, never a quota),
  counted from the submission log.

## Browser driver protocol

```python
class BrowserDriver(Protocol):
    def navigate(self, url: str) -> None: ...
    def fill_field(self, selector: str, value: str) -> None: ...
    def click(self, selector: str, label: str = "") -> None: ...
    def upload_file(self, selector: str, path: str) -> None: ...
    def screenshot(self, path: str) -> str: ...
    def detect_captcha(self) -> bool: ...
    def check_readiness(self) -> DriverReadiness: ...
    def close(self) -> None: ...
```

A real driver must raise `CaptchaDetected` the moment a challenge
appears and must report readiness honestly. `FakeDriver` (in
`submission.py`) implements the protocol for tests, recording every
call, with knobs for readiness, CAPTCHA, failure injection, and clock
advance. **No Playwright/Patchright is installed or driven here.**

## Email submission

`smtp.gmail.com:587` (STARTTLS) by default, overridable.
`send_email_application()` builds a MIME message with the compiled
tailored PDF attached and sends it via an injectable transport
(`smtp_sender`) — tests pass a fake, production passes the real
`_real_smtp_send()` (stdlib `smtplib`). Credentials come from the
environment only (`HIREMEORELSE_SMTP_USER`,
`HIREMEORELSE_SMTP_PASSWORD`) — never from code or files. A missing
PDF or recipient refuses the send; email submissions are rate-limited
like browser ones.

## Handoff

`perform_handoff()` marks the tracker row "Manual Submission
Required", pre-downloads the tailored PDF (`pre_download_pdf()`),
opens the apply URL in the user's default browser (stdlib
`webbrowser`; injectable opener for tests), and returns a
`HandoffRecord` with the recorded PDF path. If the browser call
itself fails, the handoff is still recorded with the URL on it.

## Tracker updates

`tracker_updates.py` works on plain dict rows keyed by the 19 tracker
column names (SQLite rows, CSV rows, or a P0 `TrackerRow` via
`dataclasses.asdict()`):

- Status moves only through the PRD §10 controlled vocabulary and the
  allowed-transition map (terminal states — Rejected, Offer,
  Withdrawn — have no outgoing edges). Any other value or jump raises
  `TrackerError`. The vocabulary is asserted equal to P0
  `models.STATUSES`, and the column set equal to P0 `db.TRACKER_COLUMNS`.
- `Date Applied` is auto-set on submit; `Follow-up date` is auto +7
  days (asserted equal to P0 `tracker.follow_up_date`, including
  leap-year dates); `Last update` is auto-set on every change.
- Gate/rejection reason and ghost-job risk (Low/Suspect) live in
  `assessment_json`; materials links in `materials_json`; `Next
  action` is auto-suggested (P0), never stored.

## Interfaces used (read-only, from sibling phases)

- P0 `hiremeorelse/models.py` — `STATUSES`, `CostLedger`/`LLMResponse`,
  `TrackerRow` column mapping; `hiremeorelse/tracker.py` —
  `follow_up_date`, `suggest_next_action`; `hiremeorelse/db.py` —
  tracker schema. This package does **not** import P0 (it is
  self-contained); the tests assert agreement with P0 instead.
- P1 `discovery/ranking.py` — `FitScore` (total, band, six dimensions,
  caps, matched/missing skills, semantic backend).
- P2 `tailoring/diff.py` — `ResumeDiff.to_dict()`; `tailoring/pipeline.py`
  — `TailoringPackage` (`verification_passed`, `verification_detail`,
  `compiled`, `reasons`). P2 was final when this phase was built, so
  no interface had to be assumed; the duck-typed adapters
  (`fit_breakdown_from_p1`, `diff_from_p2`,
  `verification_badge_from_p2`) accept the real objects or plain dicts
  in the same shape.

## Live proof (7 Dec 2026) — what the live checks showed

The real Playwright driver now exists (`approval/live_driver.py`, tested
in `tests/test_live_driver.py`) and was verified live against real forms.
Full evidence: `live_proof/` (fixtures, scripts, dated JSON + Markdown
results). Read-only throughout: pages loaded and inspected, nothing
filled, clicked, or submitted; no CAPTCHA solved, retried, or bypassed.

- **Live driver — PROVEN.** Playwright 1.65.3 + headless Chromium loads
  real ATS pages via the VM egress relay. The driver implements the
  `BrowserDriver` protocol, raises `CaptchaDetected` the moment a
  challenge widget is in the DOM, and reports DOM-verified readiness.
  Fixture tests 15/15 + live smoke tests 2/2.
- **Apply URLs — CHECKED (52 URLs).** Ashby 20/20 and Lever 4/4 resolve
  HTTP 200 and pass the SSRF guard before AND after redirects. All 8
  negative controls (LinkedIn, Indeed, http, localhost, IP literal,
  non-standard port, userinfo, unknown host) are refused. Greenhouse is
  split: hosted-board companies (Figma, Airtable, GitLab, Twilio,
  Reddit) redirect `boards.` → `job-boards.greenhouse.io` (allowlisted,
  guard passes); embedded-board companies (Stripe, Datadog, Airbnb,
  Lyft, Okta, Asana) redirect to their own career site (NOT allowlisted
  — the post-navigation guard refuses, so the engine will not submit
  there). The discovery adapter must hand the engine a URL that stays
  on an allowlisted host; `absolute_url` never qualifies.
- **Ashby matrix — RUN, 0/20 automatable, gate STAYS CLOSED.** All 20
  forms have the automatable shape otherwise (resume file input,
  12–61 fillable controls, `type="submit"` "Submit Application"
  button; no literal `<form>` element — React inputs in divs). But a
  reCAPTCHA Enterprise anchor iframe is in the DOM on 20/20 forms after
  mount. Visibility probe: the iframe is 256×60, `visibility:hidden`,
  inside `div.grecaptcha-logo` — the dormant invisible badge, no
  visible challenge on load. Its presence is timing-dependent (form #2
  showed it in the matrix run, not in a repeat load). Under the current
  driver rule (any CAPTCHA selector ⇒ handoff) Ashby automation hands
  off 20/20, so the gate cannot open without a design decision
  distinguishing dormant invisible reCAPTCHA from an active visible
  challenge. That decision is Peter's; the detector was NOT weakened.
- **Lever hCaptcha — OBSERVED, 4/4 forms.** An hCaptcha container with
  a rendered widget iframe is in the DOM on load (Spotify, Palantir).
  No challenge text in the page body; the checkbox lives inside the
  cross-origin iframe. The PRD's trigger (checkbox/radio clicks) was
  NOT exercised — no control was clicked, by design. Separately, a
  Tier A blocker: Lever's submit button is `type="button"`, not
  `type="submit"`, so the engine's hardcoded `button[type=submit]`
  selector matches nothing on Lever. Tier A Lever automation needs a
  per-source submit selector as well as the CAPTCHA decision.
- **SAFE defaults — DECIDED (7 Dec 2026).** See
  `docs/submission-safe-defaults.md`: Ashby gate stays CLOSED
  (dormant invisible reCAPTCHA badge counts as CAPTCHA present;
  0/20 matrix), Lever hCaptcha gate stays CLOSED with the
  submit-selector fix landed (`submit_selector_for_source()`), and
  the Greenhouse embedded-board guard stays, with a per-company
  exact-host allowlist proposed for a human decision.

## Still open

1. **Live Playwright/Patchright driver** — the `BrowserDriver`
   protocol is defined and the fake driver is tested, but no real
   browser driver exists yet. A real driver must be supplied by the
   desktop shell (or a later phase) and verified live against real
   Greenhouse/Lever forms; until then automated submission cannot run
   outside tests.
2. **Tier A reliability proof** — the flag is off by default and
   nothing in this phase turns it on. L2/L3 cannot run until Phase 3
   demonstrates clean Tier A submits on real forms and someone calls
   `enable_tier_a_after_proof()`.
3. **Ashby 20-form test matrix** — the gate is closed by default.
   Ashby automation needs 20+ real Ashby forms tested and
   `open_ashby_gate(flags, forms_tested)` called with the count.
4. **Lever hCaptcha behaviour** — the engine detects CAPTCHA via the
   driver and hands off, but the exact Lever trigger (checkbox/radio
   clicks) has not been exercised against a live form.
5. **UI wiring** — this phase is the engine + models. The Tauri/React
   approval queue UI (cards, diff rendering, badge, batch approve)
   consumes these classes; it is not built here.
6. **SMTP defaults** — Gmail is the default host; other providers need
   their host/port passed in, and the Gmail API send path (vs SMTP)
   is a Phase 4 heartbeat concern, not this phase.
