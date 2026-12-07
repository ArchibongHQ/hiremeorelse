# Space demo — HireMeOrElse (PRD §14 D2)
<!-- Owner: Peter Archibong (ArchibongHQ). Licence: AGPL-3.0. -->

## What this is

The Muse Space demo is a **mock-data demo only**. It is not the product.
The product is the Tauri v2 desktop app. The demo exists so someone can
click through the approval UI and the tracker without installing anything
or giving any key.

## What the demo contains

- The React app in `app/`, built with `VITE_HME_API=mock` (the `MockApi`
  adapter in `app/src/lib/api.ts`).
- The sample data in `demo/fixtures/` (the same data the mock adapter
  uses, in JSON form so a Space host can serve it without the app bundle).
- The landing page in `landing/` as the demo's front door.

## What the demo does NOT do

- **Submission is disabled.** Approving a card in the demo records the
  decision locally and nothing else. No application is sent anywhere,
  no browser is launched, no email is sent.
- **No real jobs.** Every company, role, salary, and score in the
  fixtures is invented sample data (companies use `example.invalid`
  URLs). Nothing in the demo is a claim about a real employer.
- **No keys.** The demo never asks for an API key. Settings shows
  "no key saved" and the key field is inert.
- **No heartbeat.** No digest email is sent from the demo.

## How to run it (Space)

1. Build the app: `cd app && npm install && VITE_HME_API=mock npm run build`.
   (npm build was NOT run on this VM — see staging README.md.)
2. Serve `app/dist/` plus `landing/index.html` as the entry page, or
   serve the landing page with a link to the app build.
3. Optional: serve `demo/fixtures/*.json` at `/demo/` so the event
   stream and tracker can be inspected as raw data.

## Mock backend contract

When `HME_MOCK=1`, the future Python sidecar serves `demo/fixtures/`
instead of the SQLite DB, behind the same `/api/v1/` endpoints
(docs/API-CONTRACT.md). That is the only difference between demo mode
and desktop mode at the API level; the demo host must still disable
submission server-side (the mock adapter already does).

## Sample data

- `demo/fixtures/leads.json` — 5 sample leads (3 pass the gate, 1
  seniority-mismatched, 1 suspect ghost risk).
- `demo/fixtures/approvals.json` — 3 pending approval cards with diffs,
  cover letters, verification badges, and per-application cost.
- `demo/fixtures/tracker.json` — the same 5 rows in 19-column form.
- `demo/fixtures/events.json` — the "watch it think" event stream.

Regenerate them from the app mock data with
`python3 tests/test_demo_fixtures.py` (validates, does not generate).

## Demo video

`landing/demo-video.mp4` (32 s, 1280×720, silent) records the mock-data
demo: landing hero → "Watch it think" event stream → Dashboard →
Approvals (approve one card) → Tracker. It is embedded on the landing
page right after the hero (`landing/index.html`, "Watch it work").
Recorded 7 Dec 2026 on a headless VM (Xvfb + headed Chromium + ffmpeg
x11grab); two loading-state pauses were cut in post (approvals load,
tracker load) and nothing else was staged or altered. The desktop app
itself is not in the video — it needs a display and a Rust toolchain,
neither of which the recording VM has. Poster frame:
`landing/demo-poster.jpg`.
