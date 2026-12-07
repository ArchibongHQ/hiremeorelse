# Submission SAFE defaults — decisions (7 Dec 2026)

> Decisions from the live-submission proof round (branch
> `feat/live-submit`, base `feat/phase-5-polish @41c6281`). These are
> the SAFE defaults: where the evidence left a judgement call, the
> gate stays CLOSED and nothing was loosened to make automation work.
> Changing any of these needs a human decision — never a silent
> code change.

## 1. Ashby gate stays CLOSED

**Evidence** — `live_proof/results/ashby_matrix_2026-12-07.md`:
20 real Ashby forms inspected (2 per company, 10 companies), read-only,
nothing filled or clicked. **0/20 automatable.** Every form failed ONLY
on the CAPTCHA rule; the form shape is otherwise fine on 20/20 (resume
file input, 12–61 fillable controls, a `type="submit"`
"Submit Application" button).

The challenge on every form is a **dormant invisible reCAPTCHA badge**,
not a visible challenge on load:

- reCAPTCHA Enterprise anchor iframe (`recaptcha.net`) in the DOM on
  20/20 forms after the mount wait;
- visibility probe (forms #2, #3, #17): iframe 256×60,
  `visibility:hidden`, inside `div.grecaptcha-logo`; a
  `.grecaptcha-badge` is in the DOM; no "I'm not a robot" text anywhere;
- site key shared across all probed forms:
  `6LezdY0tAAAAAEnollNLCAI0z1VDGwM7AzGrU4XZ` (Ashby's key);
- timing-dependent: form #2 showed the iframe in the matrix run but
  NOT in a repeat load minutes later — the badge mounts late and its
  presence at inspection time varies by load;
- submit-time challenge untested — testing it would need filling and
  submitting a real application, which is forbidden.

**Decision:** a dormant invisible reCAPTCHA badge counts as CAPTCHA
present. The detector (`CAPTCHA_SELECTORS` in
`approval/live_driver.py`, `detect_captcha_detail`) was NOT weakened
to ignore it, and `open_ashby_gate()` must NOT be called on the
strength of "20 forms tested" alone — the gate opens only after a
matrix that actually passes (forms automatable, no challenge in the
DOM) and a human decision. The decision is recorded in code in the
`open_ashby_gate()` docstring (`approval/submission.py`). Until then
Ashby submissions hand off to a human.

**Open question for a human decision:** whether a dormant invisible badge should
ever be distinguished from an active visible challenge. Answering it
needs evidence about what the badge does at submit time, which cannot
be gathered without a real submission — so the safe answer stays
"no" until a different, safe source of evidence appears.

## 2. Lever hCaptcha gate stays CLOSED — submit selector fixed

**Evidence** — `live_proof/results/lever_hcaptcha_2026-12-07.md`:
hCaptcha present on load on 4/4 Lever forms (Spotify, Palantir). A
`.h-captcha` container div is in the DOM on initial load, the
`hcaptcha.com` script is loaded, and a spot-check (Spotify) found a
real rendered widget iframe (`newassets.hcaptcha.com/captcha/...`,
title "Widget containing checkbox for hCaptcha security challenge").
The container is `visibility:visible` but height 0; whether the
checkbox is visibly presented could not be determined from outside
the cross-origin iframe. Site key `e33f87f8-88ec-4e1a-9a13-df9bbb1d8120`
(Lever's key, shared across Lever boards). The PRD's stated trigger
(checkbox/radio clicks — 105 on Spotify, 43/40 on Palantir per form)
was NOT exercised: no control was clicked, by design.

**Decision:** Lever stays gate-closed. The engine hands off whenever
hCaptcha is in the DOM (`CaptchaDetected` on navigate), exactly as
before. No challenge is ever retried, solved, or bypassed.

**What changed:** the submit-button selector. Lever's real submit
button is `type="button"` with the text "SUBMIT APPLICATION" — the
engine's hardcoded `button[type=submit]` matched only Lever's empty
hidden submit button, so the engine could never click submit on
Lever even on a challenge-free form. The engine now resolves the
selector per source (`submit_selector_for_source()` in
`approval/submission.py`; Lever →
`button[type=button]:has-text("SUBMIT APPLICATION")`, everything else
keeps `button[type=submit]`), reads the label and clicks through the
same selector, and the dangerous-click guard still runs on the label
first. Regression tests in `tests/test_submission.py`
(`TestSubmitSelector`). This fix only matters when no challenge is
present; it does not open the hCaptcha gate.

## 3. Greenhouse embedded-board guard stays — allowlist proposal

**Evidence** — `live_proof/results/apply_urls_2026-12-07.md` (52 URLs):
Greenhouse has two board shapes.

- **Hosted boards stay on-allowlist.** Figma, Airtable, GitLab,
  Twilio, Reddit redirect `boards.greenhouse.io` →
  `job-boards.greenhouse.io`, which IS allowlisted — the engine's
  post-navigation guard passes and Tier A automation can proceed.
- **Embedded boards redirect off-allowlist.** The guard refuses them
  after navigation (the post-redirect re-check), so the engine will
  not fill or submit there:

  | Company | Requested host | Final host |
  |---|---|---|
  | Stripe | boards.greenhouse.io | stripe.com |
  | Datadog | boards.greenhouse.io | careers.datadoghq.com |
  | Airbnb | boards.greenhouse.io | careers.airbnb.com |
  | Lyft | boards.greenhouse.io | app.careerpuck.com |
  | Okta | boards.greenhouse.io | www.okta.com |
  | Asana | boards.greenhouse.io | asana.com |

  `absolute_url` values for the same roles point straight at the
  company host and fail the guard even before launch. Coinbase could
  not be verified (connection reset / 403 on plain HTTP; a browser
  may behave differently — unverified).

**Decision (updated 7 Dec 2026 ~13:16 WAT): Option A APPROVED by Peter
and implemented** in `approval/submission.py` as `ALLOWED_EMBEDDED_HOSTS`
(branch `feat/greenhouse-allowlist`): the six hosts in the table above
are now allowed as exact hosts only, each with a test asserting it
passes and lookalikes still fail. The guard itself is unchanged —
the same pre-launch check and post-navigation re-check now consult
the per-company list as well as the ATS allowlist. `app.careerpuck.com`
carries the third-party-host comment in code.

### Allowlist design proposal (for a human decision)

**Recommended — Option A: per-company exact-host allowlist.**
Add a new constant (e.g. `ALLOWED_EMBEDDED_HOSTS`) holding exact
hosts only — no suffix wildcards, no subdomains-by-pattern. A host
enters the list only when BOTH hold:

1. it was observed as the redirect target of a Greenhouse
   `boards.greenhouse.io` URL for that company (provenance from the
   ATS, not typed in by hand); and
2. a human verified it is that company's own career domain.

Each addition is a deliberate commit plus a test asserting the host
passes the guard and a lookalike host still fails. Candidate hosts
from the 7 Dec probe — **proposed, NOT added** — are the six in the
table above. One flag: `app.careerpuck.com` (Lyft) is a third-party
host shared by many employers, not Lyft's own domain; if it is ever
listed, the entry should carry a comment saying so, and the engine
still only reaches it via a Greenhouse redirect, never directly.

**Option B: keep handoff for embedded boards (status quo).** Zero
code change, zero new risk. Cost: Stripe, Datadog, Airbnb, Lyft,
Okta, Asana (and any other embedded-board company) can never be
automated — every such role hands off to a human. This is the right
choice if the exact-host list feels like scope creep.

**Option C: suffix wildcards (NOT recommended).** e.g. allowing
`*.datadoghq.com` or `*.airbnb.com`. Too broad: it admits any
subdomain, including ones the company does not use for hiring, and
turns a per-company decision into a per-domain one. Do not do this.

**Option D: redirect-chain provenance (refinement of A, not a
separate design).** Allow the final host only when the chain started
on an allowlisted ATS host AND the final host is on the per-company
list. The engine already enforces this shape in practice — the
pre-launch guard checks the requested ATS URL and the post-navigation
guard re-checks the final URL — so adopting A through the existing
two guard calls already gives D's protection. No extra code needed.

**Companion note for a later slice:** the discovery adapter should
prefer a Greenhouse-hosted apply URL that stays on an allowlisted
host (hosted boards already do). Embedded-board roles route to
handoff until the per-company list is approved by a human decision.

## Never list

These hold regardless of any decision above, and no slice may change
them without explicit human instruction:

- NEVER retry, solve, or bypass a CAPTCHA / bot challenge. The
  driver only reports one; the engine hands off.
- NEVER submit a real application without explicit user approval
  (approved card + "submit now" confirmation, or an L2/L3 opt-in).
- NEVER automate LinkedIn / Indeed apply — those hosts are refused
  by the SSRF guard and stay refused.
