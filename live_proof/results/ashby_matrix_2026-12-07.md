# Ashby 20-form test matrix — 2026-12-07T09:32:14Z

Read-only inspection of 20 real Ashby application forms (2 per company, 10 companies) in headless Chromium. Nothing was filled, clicked, or submitted.

**Automatable shape: 0/20 forms.** The gate stays CLOSED — opening it needs a human review and `open_ashby_gate(flags, forms_tested)`.

| # | Company | Role | Loaded | CAPTCHA | File input | Fields | Submit button | Automatable |
|---|---------|------|--------|---------|------------|--------|---------------|-------------|
| 1 | openai | Technical Program Manager, Compute Infra | yes | reCAPTCHA iframe | 2 | 17 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 2 | openai | Research Engineer | yes | reCAPTCHA iframe | 3 | 53 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 3 | notion | Head of Global Security Assurance | yes | reCAPTCHA iframe | 2 | 36 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 4 | notion | Software Engineer, AI Connections (Devel | yes | reCAPTCHA iframe | 2 | 36 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 5 | linear | Senior / Staff Fullstack Engineer | yes | reCAPTCHA iframe | 2 | 16 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 6 | linear | Product Support Specialist, Pacific/Moun | yes | reCAPTCHA iframe | 2 | 13 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 7 | ramp |  Software Engineer, Security, Cloud | yes | reCAPTCHA iframe | 3 | 19 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 8 | ramp | Account Executive | Strategic  | yes | reCAPTCHA iframe | 3 | 20 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 9 | plaid | Strategic Initiatives | yes | reCAPTCHA iframe | 2 | 44 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 10 | deliveroo | Warehouse Supervisor | yes | reCAPTCHA iframe | 2 | 49 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 11 | zapier | Sales Assist Representative | yes | reCAPTCHA iframe | 2 | 61 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 12 | zapier | Sr. Technical Account Manager | yes | reCAPTCHA iframe | 2 | 60 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 13 | webflow | Senior Software Engineer, Fullstack [Fut | yes | reCAPTCHA iframe | 3 | 20 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 14 | webflow | Account Executive, EMEA (Germany) | yes | reCAPTCHA iframe | 3 | 16 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 15 | clickup | Strategic Solutions Engineer | yes | reCAPTCHA iframe | 2 | 12 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 16 | clickup | Staff Backend Engineer, Hierarchy | yes | reCAPTCHA iframe | 2 | 26 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 17 | cohere | Member of Technical Staff, Modeling | yes | reCAPTCHA iframe | 2 | 17 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 18 | cohere | Data Annotation Specialist - German Writ | yes | reCAPTCHA iframe | 2 | 35 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 19 | plaid | Senior Product Recruiter | yes | reCAPTCHA iframe | 2 | 43 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |
| 20 | deliveroo | Site Associate - Battersea York Rd | yes | reCAPTCHA iframe | 3 | 52 | Upload file | no — CAPTCHA present (reCAPTCHA iframe) |

## Findings (7 Dec 2026, read-only)

**Automatable shape: 0/20 — every form failed ONLY on the CAPTCHA rule.**

- **Form shape is otherwise fine (20/20):** a resume file input
  (ids include `_systemfield_resume`), 12–61 fillable controls, and a
  `type="submit"` "Submit Application" button. Ashby forms have no
  literal `<form>` element (React inputs in divs) — the first matrix
  run wrongly scored that as "no form"; corrected in the re-run.
- **CAPTCHA:** a reCAPTCHA Enterprise anchor iframe
  (`recaptcha.net`) is present in the DOM on 20/20 forms after the
  mount wait.
- **Visibility probe (forms #2, #3, #17):** the iframe is 256×60,
  CSS `visibility:hidden`, inside `div.grecaptcha-logo`; a
  `.grecaptcha-badge` is in the DOM; there is no "I'm not a robot"
  text anywhere. This is the **dormant invisible badge, not a visible
  challenge on load**.
- **Timing-dependent:** form #2 showed the iframe in the matrix run
  but NOT in a repeat load minutes later — the badge mounts late and
  its presence at inspection time varies by load.
- **Site key:** all three probed forms share Ashby's reCAPTCHA site
  key `6LezdY0tAAAAAEnollNLCAI0z1VDGwM7AzGrU4XZ`.
- **Submit-time challenge untested:** whether a visible challenge
  appears on SUBMIT was NOT tested — that would require filling and
  submitting a real application, which is forbidden.
- **Gate consequence:** under the current driver rule (any CAPTCHA
  selector in the DOM ⇒ `CaptchaDetected` ⇒ handoff), Ashby automation
  hands off on 20/20 forms and the gate can never open. Opening it
  needs a design decision distinguishing dormant invisible reCAPTCHA
  from an active visible challenge. That decision is Peter's; this
  slice does not make it and does not weaken the detector.
