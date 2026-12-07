# Lever hCaptcha live observation — 2026-12-07T09:37:28Z

Read-only observation of real Lever application forms in headless Chromium. Nothing was filled and nothing was clicked — no checkbox or radio was touched, because that is the interaction the PRD says may trigger the challenge, and a triggered challenge is never solved, retried, or bypassed.

| Company | Role | Loaded | CAPTCHA on load | hCaptcha script | Widget rendered | Checkbox/radio | File input | Submit button |
|---------|------|--------|-----------------|-----------------|-----------------|----------------|------------|---------------|
| spotify | 2027 Summer Internship, Research Scienti | yes | hCaptcha container | True | False | 105 | 1 | (submit) |
| spotify | 2027 Summer Internship, Research Scienti | yes | hCaptcha container | True | False | 105 | 1 | (submit) |
| palantir | Administrative Business Partner | yes | hCaptcha container | True | False | 43 | 1 | (submit) |
| palantir | Administrative Business Partner | yes | hCaptcha container | True | False | 40 | 1 | (submit) |

Reading the table: a widget rendered on load means the challenge is live before any interaction; a script present with no widget means hCaptcha arms later (e.g. on a checkbox/radio click, per the PRD) — that trigger was NOT exercised here, by design.

## Findings (7 Dec 2026, read-only)

- **hCaptcha present on load, 4/4 forms.** A `.h-captcha` container div
  is in the DOM on initial load, and the `hcaptcha.com` script is loaded.
- **Widget rendered (spot-check, Spotify):** the container holds a real
  hCaptcha iframe (`newassets.hcaptcha.com/captcha/...`, title "Widget
  containing checkbox for hCaptcha security challenge"). The container
  div is `visibility:visible` but height 0; whether the checkbox is
  visibly presented could not be determined from outside the
  cross-origin iframe. No challenge text in the page body.
- **Site key:** Spotify's hCaptcha site key is
  `e33f87f8-88ec-4e1a-9a13-df9bbb1d8120` (Lever's key, shared across
  Lever boards).
- **Trigger NOT exercised:** the PRD's stated trigger (checkbox/radio
  clicks) was not tested — no form control was clicked, by design.
- **Submit-button blocker:** Lever's submit button is `type="button"`
  with text "SUBMIT APPLICATION" — NOT `type="submit"`. The engine's
  hardcoded `button[type=submit]` selector matches nothing on Lever,
  so the engine cannot click submit there today. Tier A Lever
  automation needs a per-source submit selector (or text-based
  fallback). This is independent of the CAPTCHA question.
- **File input:** a single file input (`name=resume`,
  `id=resume-upload-input`) — the engine's generic `input[type=file]`
  selector is unambiguous on Lever.
- **Checkbox/radio counts:** Spotify 105, Palantir 43 and 40 per form
  (EEO + consent questions) — many potential hCaptcha trigger points
  per the PRD note.
- **Engine consequence:** under the current driver rule the engine
  hands off on 4/4 Lever forms (`CaptchaDetected` on navigate). Tier A
  Lever automation is blocked twice over: the hCaptcha presence rule
  AND the submit-button selector.
