# Space demo — deployment package (7 Dec 2026)

<!-- Owner: Peter Archibong (ArchibongHQ). Licence: AGPL-3.0. -->

## Status: PACKAGE BUILT AND VERIFIED — SPACE NOT CREATED

The mock-data demo package is built and verified. The live Space
was **not** created: the artifact creation tool is not exposed in
this subagent session (only `restore` / `share` / `unshare` were
available to load), so creating the Space needs the parent agent —
either its artifact flow or the live-browser Space flow. The exact
requirement is in "What the parent must do" below. Nothing here
claims a live deployment.

## The package

Location (scratch, outside the repo — the build output is
gitignored and must not be committed):

```text
~/workspace/scratch/hiremeorelse-remaining/comms-deploy-demo/
  app/dist/            built app (index.html + assets/)
  landing/             landing page (index.html + scroll.js + BRIEF.md)
  demo/fixtures/       leads.json, approvals.json, tracker.json, events.json
```

Source: a read-only copy of the Phase 5 checkout
(`~/workspace/hiremeorelse/`, branch `feat/phase-5-polish`).
Nothing was written into that checkout; the build ran in the
scratch copy with its `node_modules` symlinked from the checkout
(no fresh `npm install`).

## Build verification (7 Dec 2026 ~10:08 WAT)

Command (under the shared heavy lock — other slices were running):

```bash
cd comms-deploy-demo/app
flock -w 900 ~/workspace/scratch/hiremeorelse-remaining/heavy.lock \
  -c 'VITE_HME_API=mock npm run build'
```

Result: **exit 0**. `tsc -b && vite build`, 40 modules transformed,
built in 5.75s:

```text
dist/index.html                   0.40 kB
dist/assets/index-C_AmyHMG.css   23.77 kB
dist/assets/index-Djjym1UG.js   310.27 kB
```

The output hashes are byte-identical to the `dist/` already in the
Phase 5 checkout (`index-C_AmyHMG.css`, `index-Djjym1UG.js`) — a
reproducible build, not a new one-off.

Mock-data checks on the built bundle:

- `VITE_HME_API=mock` build: the `import.meta.env.VITE_HME_API ===
  "sidecar"` branch is inlined away — the bundle contains **zero**
  occurrences of `sidecar` / `SidecarApi`. The mock adapter is the
  only adapter in the build.
- Mock data present in the bundle: "Awaiting Approval", "Jake's
  Resume", "Pending approvals", and the `example.invalid` fixture
  URLs (5 occurrences). Every company, role, salary, and score is
  invented sample data.
- No external requests on load: `dist/index.html` references only
  local `/assets/…` files. The only `https://` strings in the JS
  bundle are React error-message links (`react.dev/errors/`, never
  fetched) and the `example.invalid` fixture URLs (data, never
  fetched).
- Total `dist/` size: 332K. Static page weight is within the Design
  Taste gate's ~350 KiB budget for the app shell (see
  `docs/design-gate-2026-12-07.md` for the full gate run).

Mock-data guarantees (from `demo/README.md`, unchanged):

- Submission is disabled — approving a card records the decision
  locally and nothing else. No application is sent anywhere, no
  browser is launched, no email is sent.
- No real jobs. Nothing in the demo is a claim about a real
  employer.
- No keys. The demo never asks for an API key; Settings shows "no
  key saved" and the key field is inert.
- No heartbeat. No digest email is sent from the demo.

## What the parent must do (live Space creation)

1. Create a static Space from the package above (the documented
   Space flow: `artifact.create_web_static`, or the live-browser
   Space flow if that is the route used). Suggested shape, per
   `demo/README.md` "How to run it (Space)": serve `app/dist/` with
   `landing/index.html` as the entry page (or serve the landing
   page with a link to the app build), and optionally serve
   `demo/fixtures/*.json` at `/demo/`.
2. Verify after creation: the landing page loads; the app loads and
   shows the mock dashboard/tracker/approvals; approving a card
   changes local state only; no network request leaves the page
   except the local assets.
3. Do **not** publish a public share link unless Peter asks: the
   demo is a mock-data preview, and sharing is a separate,
   one-tap-approved step.

## Known issue to fix before (or right after) the Space goes live

The Design Taste gate found the landing stats strip invisible
(dark-on-dark text — see `docs/design-gate-2026-12-07.md`). The
Space can be created with the package as built, but the stats strip
will show as a solid dark band until the Phase 5 owner fixes the
`.stat` colours. Flagged here so the live Space is not presented as
visually clean.
