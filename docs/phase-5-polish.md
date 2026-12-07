# Phase 5 — Polish + Release (staging)
<!-- Owner: Peter Archibong (ArchibongHQ). Licence: AGPL-3.0. -->
<!-- Staging dir only. Nothing here was pushed to the repo branch. -->

## What was built

| Area | Files |
|---|---|
| Tauri v2 shell | `src-tauri/tauri.conf.json`, `src-tauri/Cargo.toml`, `src-tauri/src/{main,sidecar,keychain,commands}.rs` |
| React frontend | `app/` — package.json, vite.config.ts, tsconfig.json, index.html, `src/{main,App,index.css}`, `src/lib/{types,api,mockData}.ts`, `src/components/badges.tsx`, `src/pages/{Dashboard,Approvals,Tracker,Sources,Settings}.tsx` |
| Landing page (Persuade) | `landing/index.html`, `landing/scroll.js`, `landing/BRIEF.md` |
| Space demo | `demo/README.md`, `demo/fixtures/{leads,approvals,tracker,events}.json` |
| API contract | `docs/API-CONTRACT.md` |
| Release docs | `docs/RELEASE.md`, `docs/PATCH-LIST.md` |
| Sample configs | `config/{preferences,sources,llm}.example.json` (placeholders only) |
| Skills | `skills/SKILL.md` (release version), `skills/adapters/*.md` (13 per-source stubs) |
| CI | `.github/workflows/build.yml` (build only — no deploy, no Pages) |
| Tests | `tests/test_demo_fixtures.py` (stdlib unittest) |

## Design routing followed

- **App UI — Operate mode.** Design Taste skill loaded and followed:
  direction (calm, exact, a little warm; paper-desk world; amber
  highlighter), one token system (light ink ramp, one accent #FFB800),
  density layers, motion transform/opacity only with full
  prefers-reduced-motion support, no scroll-linked motion in any ops
  screen. Research note: no Dribbble/Behance/Awwwards/Mobbin lookup was
  run for this scaffold — the Operate surfaces are dense tables and
  forms whose layout follows the skill's own component specs; record
  this honestly rather than claiming a lookup happened.
- **Landing page — Persuade mode.** Design Taste skill NOT loaded.
  Minimal brief only: literal hex colours, all text ≥4.5:1, no overflow
  at 320/390 (declared, not browser-verified — see below), no motion
  unless gated by prefers-reduced-motion, no invented facts.
  Smooth-Scroll treatment on this page only (bespoke `scroll.js`:
  parallax hero planes, reveal, approval-stamp signature move; no
  video, no clip claimed). Grammar: chaptered editorial (see
  `landing/BRIEF.md` for why the other seven lost).
- **Design Taste gate scripts were NOT run.** They need a built page +
  DOM dump + screenshots at 4 widths; no browser lane is available to
  this builder. The gate is an open item for the release machine.

## Interfaces used (read-only from earlier phases)

- P0 `config.Preferences`, `models` (statuses, lead/application shapes),
  `db.TRACKER_COLUMNS` (19 columns, copied in order), `llm.CLI_TOS_WARNING`.
- P1 `discovery.registry.Registry.health_report()` for the Sources screen.
- P2 `tailoring.diff` shapes for the approval diff; `compile_verify`
  for the verification badge.
- P3 `approval.ApprovalCard/ApprovalQueue` (incl. `mark_diff_viewed`,
  batch-approve rule) and `submission` tiers/safeguards.
- P4: only `mcp_server/store.py` + `heartbeat/` exist — **no MCP server
  transport file yet**. The frontend and contract build against the PRD
  §11 tool names; the transport is an open item (see docs/RELEASE.md).

## Checks run (exact results)

- `node --version` → v24.22.1; `npm --version` → 10.9.4 (present, but
  `npm ci` / `npm run build` / `tsc` were deliberately NOT run — Phase 4
  builder still running; heavy installs avoided).
- `cargo --version` → not found. Native Tauri build NOT run.
- `python3 -m unittest discover -s tests -v` → see verification output
  in the final report (run at delivery time).
- `node --check landing/scroll.js` → run at delivery time.
- Grep verification (no assistant-name term, no secrets, no MIT badge, no invented
  claims) → run at delivery time; results in the final report.

## What is still open

1. Native Tauri build (`cargo tauri build`) — needs a Rust toolchain.
2. npm build + typecheck (`cd app && npm ci && npm run build`) — needs
   an install run on a quiet machine.
3. Python sidecar server (`hiremeorelse/sidecar.py`) — does not exist yet.
4. P4 MCP transport — no runnable server yet.
5. Live Space deployment — demo package documented, not deployed.
6. Design Taste gate run (needs built pages + screenshots) and a real
   browser overflow check at 320/390 for the landing page.
7. Demo video — DONE 7 Dec 2026: `landing/demo-video.mp4` (32 s, silent,
   1280×720) + `landing/demo-poster.jpg`, embedded on the landing page
   after the hero. Recorded from the mock-data demo; see `demo/README.md`.
8. `.gitignore` gap — repo-root `.gitignore` exists and covers personal
   data/secrets, but lacks `app/node_modules/`, `app/dist/`,
   `src-tauri/target/` (see docs/PATCH-LIST.md item 5).

## Spec ambiguities resolved

- **Pricing:** the PRD says "publish it" but gives no HireMeOrElse
  prices (the only dollar figures in the plan are AutoApplyr's and the
  $0.046/app LLM cost). Resolved: pricing is "Free — AGPL-3.0, no paid
  tier, no subscription; you pay your LLM provider ~$0.046/app, capped
  by your daily budget." No price was invented.
- **7-step loop:** the PRD workflow has 9 steps (Setup…Heartbeat). The
  landing loop uses the 7 core steps (Discover → Track), with Setup and
  Heartbeat covered in the hero copy and the stats strip. Named as the
  core loop, not the whole workflow.
- **Stats strip numbers:** only PRD-verified figures are shown
  (100, 20–50, 5, 19, 7, $0.046). No star/user counts.
- **Landing "Get" action:** the single action links to the GitHub repo
  (releases will hold installers once built); no download URL was
  invented.
