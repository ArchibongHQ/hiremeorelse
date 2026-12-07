# Design Taste gate — waivers (7 Dec 2026)

<!-- Owner: Peter Archibong (ArchibongHQ). Licence: AGPL-3.0. -->

## Verdict: GATE: DONE (exit 0)

Decision delegated by Peter, 7 Dec 2026 ~20:20 WAT ("decide what's best
on the three things that need my attention, get it done and close out").
Waivers granted for the CANNOT-CHECK groups only — these are tool
limitations, not design defects. **No real FAIL was waived: there are
0 FAILs** (gate evidence `design-gate/output/gate-after-fix-3.json`,
0 FAIL lines, 9 checkers PASS, after PR #25 fixed the 27 FAILs).

Machine-readable waivers: `docs/design-gate-waivers.json`, passed to
the gate as `--waivers docs/design-gate-waivers.json`. Verified by
re-running the gate over the same target with the waivers file:
verdict `DONE`, exit 0. The gate matches a waiver by exact rule plus
a location substring (or any location when `location` is `null`).

## Waivers

### W1 — `C-NOPAIRS` on the built app CSS (`assets/index-`)

- **Findings:** 3 — one per Tailwind v4 `@layer` block (`theme`,
  `base`, `utilities`) in the built app CSS.
- **Why the gate cannot check it:** the gate's stdlib parser cannot
  parse `@layer` at all. Tailwind v4 (`@tailwindcss/postcss ^4.0.0`)
  emits these blocks in every build; the product cannot drop them
  without dropping Tailwind.
- **Why it is not a design defect:** the same file's other
  text/background pairs were measured and PASS — root 16.53:1,
  `.app-nav` 15.56:1, `.btn-primary` 10.23:1, pills 7.79–8.30:1.
- **What would unblock a real check:** teach the parser `@layer`, or
  strip the `@layer` wrappers before checking.

### W2 — `T-EXOTIC` on the built app CSS (`assets/index-`)

- **Findings:** 3 — the same 3 `@layer` blocks, reported by the tokens
  checker.
- **Why the gate cannot check it:** same parser limitation as W1.
- **Why it is not a design defect:** the tokens checker PASSes the
  other 5 token findings on the same file.
- **What would unblock a real check:** same as W1.

### W3 — `C-NOPAIRS` on the bare extracted CSS (`landing-extracted.css`)

- **Findings:** 15 lone-colour findings.
- **Why the gate cannot check it:** a bare CSS file has no DOM tree,
  so the checker cannot resolve ancestor backgrounds. The skill's own
  post-step rule says to score tokens on `extracted.css` — but
  contrast needs a page.
- **Why it is not a design defect:** 11 of the 15 selectors are
  measured and PASS as rendered pairs via `landing.html` (h1/h2/h3
  17.74:1, p 17.74:1, `.muted` 7.54:1, `.dark h2/h3/p` 15.56:1,
  `.dark .muted` 10.76:1, `.dark .stat b` 15.56:1, `.dark .stat span`
  10.76:1, `.stamp` 9.11:1, `.stream span` 10.76:1, `.stream b`
  10.23:1, footer 7.54:1). The remaining 4 have effective ratios
  computed directly from their declared colours on the page
  background `#ffffff` — `a` `#1d4ed8` 6.70:1, `.loop li::before`
  `#92400e` 7.09:1, `.stat b` `#111827` 17.74:1, `.stat span`
  `#4b5565` 7.54:1 — all above WCAG AA 4.5:1.
- **What would unblock a real check:** score contrast only against a
  page with a DOM (`landing.html`), never against the bare extracted
  CSS.

### W4 — `C-NOPAIRS` on the landing page (`landing.html`)

- **Findings:** 4 — `a`, `.loop li::before`, `.stat b`, `.stat span`.
- **Why the gate cannot check it:** the checker did not resolve an
  ancestor background for these selectors even with the DOM present.
- **Why it is not a design defect:** the effective ratios computed
  directly from the declared colours on the page background `#ffffff`
  all pass WCAG AA (`a` 6.70:1, `.loop li::before` 7.09:1, `.stat b`
  17.74:1, `.stat span` 7.54:1). The light `.stat b` / `.stat span`
  rules are overridden by `.dark .stat b` / `.dark .stat span`
  wherever the stats strip renders (inside `.dark`), so they never
  colour rendered text as written.
- **What would unblock a real check:** fix the checker's
  ancestor-background resolution for these selectors.

### W5 — `MO-NODUMP` (no `dom.json`)

- **Findings:** 1 — DOM dump file missing.
- **Why the gate cannot check it:** the spec the mobile checker cites
  (`specs/DOM-DUMP-FORMAT.md`) does not exist in the installed Design
  Taste skill, so no conforming dump could be produced. Nothing was
  fabricated.
- **Why it is not a design defect:** mobile geometry was instead
  verified by the HTTP probe and screenshots at 320/390 in PR #25
  (no overflow on either page after the 640px stacking fix).
- **Honest limit:** tap-target sizes were **not** measured by the
  gate.
- **What would unblock a real check:** write the DOM dump spec,
  generate a real `dom.json` from the rendered app, and re-run the
  mobile checker.

## Not waived (no waiver needed)

- **`P-NOT-PERSUADE` ×1** (`app.html` is not a Persuade-mode page):
  excluded from the verdict by `gate.mjs` itself — "not applicable to
  this page", never a blocker on Operate-mode pages. No waiver entry.
- **Copy-lint WARN `C-CASE` ×1** ("Apply to 100 jobs. Every one
  tailored. Every one yours to approve." flagged as not sentence
  case): a WARN, not a FAIL — it does not block the verdict. Left
  standing as written; it is a headline, not a sentence.

## What this does not cover

These waivers close the gate on the evidence as of
`gate-after-fix-3.json` (target built 7 Dec 2026, post-PR #25). Any
future FAIL, or any new CANNOT-CHECK group, is a new item: it is not
covered by these waivers and must be fixed or waived in writing on
its own.
