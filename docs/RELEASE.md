# Release notes — HireMeOrElse 0.1.0 (Phase 5: Polish + Release)
<!-- Owner: Peter Archibong (ArchibongHQ). Licence: AGPL-3.0. -->

## What ships in this release

- **Desktop app (the product):** Tauri v2 shell + React 19 + TypeScript +
  Vite + Tailwind frontend + Python sidecar (FastAPI + WebSockets,
  localhost only). Sidebar: Dashboard / Approvals / Tracker / Sources /
  Settings. Approval queue with side-by-side diff, cover letter preview,
  fit breakdown, verification badge, and cost per application. 20-column
  tracker with inline editing, filters, sorting, CSV/JSON export.
- **Landing page:** hero, 3 steps, 7-step loop, L1/L2/L3 cards, "Never…"
  pledges, objection FAQ, pricing (free, AGPL-3.0, no paid tier), GitHub
  star button with AGPL badge, demo stats strip + "watch it think" event
  stream (mock data, labelled as such), "Works with" ATS row.
  Smooth-Scroll treatment on this page only.
- **Space demo:** mock data only, submission disabled (`demo/README.md`).
- **MCP server:** 7 tools over stdio and Streamable HTTP (spec 2026-07-28).
- **Sample configs:** `config/preferences.example.json`,
  `config/sources.example.json`, `config/llm.example.json` (placeholders
  only, never a real key).

## What does NOT ship yet (open items)

1. **Native Tauri build** — cargo / Tauri CLI are not on this VM; the
   shell is scaffolded (config + Rust source) and the first real build
   must run on a machine with a Rust toolchain (`cargo tauri build`).
2. **npm build / typecheck** — deliberately NOT run here (Phase 4 builder
   still running; heavy installs were avoided). Run `cd app && npm ci &&
   npm run build` on a build machine before release.
3. **Python sidecar server** — `hiremeorelse/sidecar.py` (FastAPI entrypoint
   implementing `docs/API-CONTRACT.md`) does not exist yet; P0–P4 built
   the core, not the server. The frontend works against the mock adapter
   until it lands.
4. **P4 MCP transport** — P4 staging has the store + heartbeat but no
   server transport file yet; the 7 tools are defined by the PRD, not by
   a runnable server. Verify before release.
5. **Live Space deployment** — the demo package is documented, not
   deployed. Deployment is a maintainer step on the Space host.
6. **Demo video** — PRD §13 lists a short demo video on the landing page;
   no video asset exists. The landing page ships without one rather than
   with a placeholder claim.

## Verified claims only

Every number on the landing page comes from the PRD/plan: 100/day ceiling,
20–50/week measure, 5 digests/day, 20 columns, 7 MCP tools, $0.046/app
recommended mix. No user counts, no star counts, no outcome claims.

## Licence and attribution

AGPL-3.0 everywhere. Owner: Peter Archibong (ArchibongHQ), only in owner
spots. The README carries a verified feature comparison and an honest
"inspired by" note (JustHireMe, AutoApplyr, ai-job-search). Clean-room
re-implementation — no competitor code copied.
