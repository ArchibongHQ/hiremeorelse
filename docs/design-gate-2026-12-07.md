# Design Taste gate — HireMeOrElse landing + app (7 Dec 2026)

<!-- Owner: Peter Archibong (ArchibongHQ). Licence: AGPL-3.0. -->

## Verdict: GATE: OPEN (exit 1)

> **Update — 7 Dec 2026 ~20:30 WAT: GATE: DONE (exit 0).** PR #25 fixed
> the 27 FAILs (0 FAILs remain) and the CANNOT-CHECK groups were closed
> with written waivers, decided by Peter's delegation ("decide what's
> best … get it done and close out"). See
> `docs/design-gate-waivers.md` (rationale per group) and
> `docs/design-gate-waivers.json` (machine-readable, passed to the gate
> as `--waivers`). The gate was re-run over the same target with the
> waivers file: verdict `DONE`, exit 0. The OPEN verdict below is the
> record of the 7 Dec ~10:15 WAT run, kept as history.

Run 7 Dec 2026 ~10:15 WAT by the comms + deployment slice, with the
Design Taste gate scripts as measurement only (checkers report, they
never fix — nothing was edited in place):

```bash
node ~/workspace/custom-skills/design-taste/scripts/check.mjs target/
```

Target (scratch copy, not the repo): `landing.html` + its inline
`<style>` extracted to `landing-extracted.css` (the skill's
post-step rule: score tokens on `extracted.css`, never on
`index.html`), plus the freshly built app `app.html` + `app.css`
from the mock-data demo build. Raw output:
`~/workspace/scratch/hiremeorelse-remaining/comms-deploy-gate/output/gate-2026-12-07.txt`.
Gate output was written outside the target directory, never inside
it. No `--facts` and no `--allowlist` were passed: no
machine-readable brief facts file exists for the landing page, so
the persuade FAQ coverage ran vacuous and copy-lint ran without a
proper-noun exemption.

Per-checker summary (verbatim from the gate):

```text
CHECKER contrast FAIL 45
CHECKER tokens FAIL 15
CHECKER copy-lint FAIL 6
CHECKER slop FAIL 1
CHECKER motion FAIL 2
CHECKER perf CANNOT-CHECK 3
CHECKER mobile CANNOT-CHECK 1
CHECKER visual CANNOT-CHECK 4
CHECKER consistency FAIL 15
CHECKER rows PASS 2
CHECKER inner-overflow PASS 4
CHECKER persuade FAIL 4
```

Note on the counts: the summary numbers are total findings per
checker, including CANNOT-CHECK lines. The gate printed 29 FAIL
lines in total. The slop FAIL 1 is the same "unlock" instance the
copy-lint checker reports (verified by running `slop.mjs` directly)
— one defect, counted twice, not two defects.

## Confirmed real defect — landing stats strip is invisible

The six stats numbers (100, 20–50, 5, 19, 7, $0.046) sit inside
`<div class="dark">` (background `#111827`), but their colours are
the light-theme ink colours:

- `.stat b` `#111827` on `#111827` = **1.00:1** (needs 3.00:1 for
  large text) — the numbers are invisible.
- `.stat span` `#4b5565` on `#111827` = **2.35:1** (needs 4.50:1).

Verified three ways, not just by the checker:

1. Gate contrast FAILs `C-RATIO-LARGE` and `C-RATIO` (above).
2. Computed styles in headless Chromium (CDP probe): `.stat b`
   colour `rgb(17, 24, 39)`, `.dark` background `rgb(17, 24, 39)`.
3. Screenshot clip of the `.stats` element: a solid dark rectangle
   with no visible text
   (`comms-deploy-gate/output/landing-stats-strip.png`).

The `.dark` rules (`.dark h2, .dark h3, .dark p { color: #eef0f5 }`)
do not cover `.stat b` / `.stat span`. Suggested fix (not applied
— the landing page lives on the Phase 5 branch, not this slice's
branch): give `.stat b` / `.stat span` the dark-section palette
already in the file (`#eef0f5` / `#c3cad6`), or move the strip out
of `.dark`.

## Other FAILs (as printed, no fix applied)

- **Copy (landing FAQ):** hype word "unlock" ×2 — "L2 and L3 are
  opt-in only and unlock only after Tier A submission reliability
  is proven." The skill bans hype words; reword (e.g. "become
  available only after…").
- **Motion:** a 400ms unclassified transition in the landing CSS
  (UI stays under 300ms); the app CSS `prefers-reduced-motion`
  block does not remove movement.
- **Tokens:** 8 spacing values off the 4px grid (10px, 2px, 14px,
  22px, 56px across app + landing); the app CSS has 5 distinct
  accent colours (`#ffb800` family, `#14532d`, `#7f1d1d`,
  `#1d4ed8`, `#92400e` — the semantic greens/reds/blues count as
  accents; needs a waiver decision or token consolidation); 4 body
  sizes (12px, 13px, 14px, 15px — max 3).
- **Consistency:** 4 button / 2 card / 2 link variants in the app
  CSS. Caveat: Tailwind `@layer` blocks cannot be parsed by the
  gate's stdlib parser (`T-EXOTIC` ×3), so these variant counts may
  include unparsed-rule noise — treat as "needs a human look", not
  certain.
- **Persuade:** `P-HERO-VISUAL` (hero has no non-text visual — the
  hero is CSS parallax planes by design per `landing/BRIEF.md`,
  "dimensional layering in CSS, not a generated image"; needs a
  waiver decision, not a fix) and `P-NO-CTA` (no offer section
  found — the page's single action is "Get HireMeOrElse" linking to
  GitHub; the checker does not recognise it as an offer section —
  likely a checker/brief mismatch, needs a waiver or a facts file).

## Overflow at 320 / 390 — PASS (headless Chromium)

The inner-overflow checker (document + inner-container overflow at
320px and 390px) passed for both pages:

- Landing: PASS at 320 and 390 (real render — inline CSS and
  `scroll.js` resolve in the target).
- Built app: PASS at 320 and 390 on a copy of the real `dist/`
  with relative asset paths, so the CSS loads and React mounts with
  mock data. (The first app run was vacuous — root-relative
  `/assets/…` paths do not resolve from `file://` — so it was
  re-run on the corrected copy; the PASS above is the corrected
  run, exit 0.)

Direct re-run: `node scripts/inner-overflow.mjs --json
target/app-dist/index.html` → `PASS`, `O-NO-OVERFLOW-320` and
`O-NO-OVERFLOW-390`. No horizontal overflow at 320 or 390 on
either page.

## What could NOT be checked

- **Contrast:** most pairs CANNOT-CHECK — no `dom.json`, so the
  checker cannot resolve effective ancestor backgrounds; the app
  CSS `@layer` blocks are unparsable by the stdlib parser.
- **Perf:** 3 CANNOT-CHECK — root-relative `/assets/…` paths in
  `app.html` cannot be resolved without a web root (a
  scratch-target artefact, not a product verdict; the served `dist/`
  resolves them).
- **Mobile:** 1 CANNOT-CHECK — no `dom.json`. The spec file the
  checker cites (`specs/DOM-DUMP-FORMAT.md`) is missing from the
  skill, so no dump was fabricated.
- **Visual:** 4 CANNOT-CHECK — no screenshots at 1440 / 1024 / 768 /
  390 in the gate's `screenshots/` dir. I did capture 390px and
  1440px landing shots plus the stats-strip clip via CDP and looked
  at them (see below), but they were not placed as the gate's
  screenshots, so the gate still reports `V-MISSING`.
- **Live browser:** the 320/390 overflow numbers above come from
  headless Chromium driven by the gate checker, not from the
  parent's live browser. A live-browser visual pass at 1440 / 1024 /
  768 / 390 is still open.

## Human look (this slice, from the CDP screenshots)

- 390px hero: renders cleanly — no overflow, readable type, amber
  "Get HireMeOrElse" CTA visible, AGPL-3.0 badge legible
  (`output/landing-390.png`).
- Stats strip: solid dark rectangle, no visible text — the contrast
  defect, confirmed by eye (`output/landing-stats-strip.png`).
- 1440px full shot was captured (`output/landing-1440.png`) but not
  reviewed in full; stated plainly, not claimed.

## Waivers

None granted in this slice. The `P-HERO-VISUAL` / `P-NO-CTA`
persuade findings and the 5-accent token finding are waiver
candidates for the Phase 5 owner, not decisions taken here.

## Not done

No fix was applied to any page (landing + app live on the Phase 5
branch, not this slice's branch). No `dom.json` was produced, no
1024/768 screenshots were taken, and no live-browser pass was run.
