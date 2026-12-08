# HireMeOrElse

**Apply to 100 jobs. Every one tailored. Every one yours to approve.**

[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-2ea44f?style=for-the-badge)](LICENSE)
[![Status: v0.1.0](https://img.shields.io/badge/status-v0.1.0-16a34a?style=for-the-badge)](https://github.com/ArchibongHQ/hiremeorelse/releases/tag/v0.1.0)
[![Local-first](https://img.shields.io/badge/local--first-yes-0ea5e9?style=for-the-badge)](#configuration-and-privacy)
[![Desktop: Tauri v2](https://img.shields.io/badge/desktop-Tauri_v2-24c8db?style=for-the-badge)](#architecture)
[![Backend: Python](https://img.shields.io/badge/backend-Python_3.12%2B-3776ab?style=for-the-badge)](#architecture)

[What It Does](#what-it-does) · [Workflow](#visual-workflow) · [Architecture](#architecture) · [Quick Start](#quick-start) · [Standard Procedure](#standard-procedure) · [Agent Skill + MCP](#agent-skill-and-mcp) · [Contributing](#contributing) · [Roadmap](#roadmap)

---

## Star History

[![Star History Chart](https://api.star-history.com/svg?repos=ArchibongHQ/hiremeorelse&type=timeline&legend=top-left)](https://www.star-history.com/?repos=ArchibongHQ/hiremeorelse&type=timeline&legend=top-left)

> The chart is empty for now: the repository is new (created 7 December 2026) and has no stars yet at the time of writing. If this tool helped you, a star is the cheapest way to keep it maintained.

---

## The Short Version

HireMeOrElse is a local-first desktop workbench for people who want to apply to many jobs without sending the same generic CV everywhere — and without handing their job search to a black-box auto-apply service.

It finds open roles from official company hiring feeds, throws out the stale, thin and suspicious ones before you ever see them, scores the rest against your real CV, writes a CV and cover letter tailored to each specific job, and then waits. Nothing is sent until you have read the tailored documents, seen the diff against your master CV, and said yes. The ceiling is 100 tailored applications a day; the honest measure of success is 20–50 submitted a week. You are the bottleneck on purpose.

It is free and open source under the AGPL-3.0 licence. Your CV, your keys and your application history stay on your machine.

## Maintainer

HireMeOrElse is built and maintained by **Peter Archibong ([ArchibongHQ](https://github.com/ArchibongHQ))** — the person who got tired of noisy job boards and apply-spray tools and built the workbench he wanted to use himself.

Questions, bug reports and feature requests go through [GitHub Issues](https://github.com/ArchibongHQ/hiremeorelse/issues). Please never put API keys, CVs, or personal data in a public issue — see [Before Opening An Issue](#before-opening-an-issue).

## Current Status

Phases 0–5 are merged on `main` and **v0.1.0 is released** (7–8 December 2026). The desktop app is the product; the Muse Space demo uses mock data only, with submission disabled.

| Area | Status |
|---|---|
| Frontend workbench (React 19 + TypeScript + Vite + Tailwind) | Shipped in v0.1.0 |
| Python sidecar (FastAPI + WebSockets, localhost only) | Shipped in v0.1.0 |
| Discovery — Greenhouse, Lever, Ashby ATS feeds, RSS, Hacker News hiring threads | Shipped in v0.1.0 |
| Deterministic quality gate + explainable ranking | Shipped in v0.1.0 |
| Tailoring — drafter–reviewer loop, LaTeX compile, ATS text-layer check | Shipped in v0.1.0 |
| Approval queue — side-by-side diff, verification badge, cost per application | Shipped in v0.1.0 |
| Tracker — 20-column editable spreadsheet tab, CSV/JSON export | Shipped in v0.1.0 |
| MCP server — 7 tools, stdio + Streamable HTTP | Shipped in v0.1.0 |
| Heartbeat digests — 5×/day by default, configurable 1–5 | Shipped in v0.1.0 (email plumbing test-verified; no real email sent yet — see [Roadmap](#roadmap)) |
| Native desktop notifications (opt-in, quiet hours) | Shipped in v0.1.0 |
| Windows installer (`.msi` + `.exe`) | Released in v0.1.0 |
| macOS installer (`.dmg`, Apple Silicon) | Released in v0.1.0 |
| Linux packages (`.deb` + `.AppImage`) | Released in v0.1.0 |
| Auto-update | Not built — no auto-update in v0.1.0 (no updater plugin in `src-tauri/`); see [Roadmap](#roadmap) — a P0 import in Phase 3 |
| Code signing / macOS notarization | Not built — v0.1.0 installers are not code-signed or notarized (no signing config in the build workflow or Tauri config); expect a first-launch warning until this lands |
| Dark mode / theming | Not built — light theme only in v0.1.0 (no dark-mode code in `app/`); Light / Dark / System is a P0 import in Phase 3 |
| First-run runtime download | None — the Python sidecar binary is copied into the Tauri resources at build time (`.github/workflows/build.yml`), so the installers bundle everything; nothing downloads on first launch |
| Keyless by default | Discovery, gating, ranking and the hash-fallback matcher run with no API key. LLM tailoring needs either an API key or a local model (Ollama) or your own logged-in CLI subscription (opt-in, with a warning). |
| Channels — Telegram, WhatsApp | Notification channels landed (PRs #26–#30); see `docs/whatsapp-channel.md` |

If you are new here, install the desktop app first. If you want to change how discovery, ranking or tailoring behaves, use the full desktop setup below.

It helps you:

| Stage | What HireMeOrElse Does | Why It Matters |
|---|---|---|
| Discover | Pulls roles from official ATS feeds, RSS and community hiring threads | You are not locked into one job board |
| Quality Gate | Rejects stale, thin, spammy or mismatched postings before ranking | Better signal, less cleanup |
| Rank | Scores fit with a visible, explainable rubric plus semantic matching | You can see why a role is worth attention |
| Tailor | Writes a role-specific CV and cover letter, checked by a reviewer pass and a compile + text-extraction check | You get a package you can defend, not a mail-merge |
| Approve | Shows the diff, the fit breakdown and the verification badge; you approve, edit or reject | Nothing goes out without you |
| Submit | Sends approved applications through per-ATS adapters, or hands off cleanly where automation is not safe | No silent failures, no double applications |
| Track | Records everything in a 20-column spreadsheet you can edit | Your search history stays yours and stays honest |
| Heartbeat | Summarises pending approvals, new high-fit roles and quiet follow-ups up to 5×/day | Nothing waits forever in the queue |

> LinkedIn Easy Apply and Indeed apply automation do not exist here, and never will as a silent feature. The supported core is discovery, gating, ranking, tailoring, approval-gated submission and tracking. Anything beyond that is experimental or locked — see [Experimental Automation](#experimental-automation).

---

## Visual Workflow

```mermaid
flowchart LR
    A["Upload CV / Build master resume<br/>(LaTeX, Jake's template)"] --> B["Profile + Preferences<br/>SQLite"]
    C["ATS Feeds + RSS + HN<br/>Greenhouse / Lever / Ashby"] --> D["Normalized Leads"]
    D --> E["Quality Gate"]
    E --> F["Ranker + Evaluator"]
    B --> F
    F --> G["Tailor: drafter + reviewer<br/>LaTeX compile + ATS check"]
    G --> H["Approval Queue<br/>diff + badge + cost"]
    H --> I["Submit (Tier A/B)<br/>or graceful handoff (Tier C)"]
    I --> J["Tracker<br/>20 columns"]
    J --> K["Heartbeat<br/>up to 5 digests/day"]
```

```mermaid
flowchart TD
    S["Source Adapter"] --> N["Normalize Lead"]
    N --> Q{"Quality Gate"}
    Q -- "Reject + reason logged" --> R["Filtered out"]
    Q -- "Accept" --> C["Rank + semantic match"]
    C --> T["Tailor + verify"]
    T --> U["User review: approve / edit / reject"]
    U -- "Approve" --> V["Submit or handoff"]
    U -- "Reject" --> W["Logged with reason"]
    V --> X["Tracker updated"]
```

---

## What It Does

### Find Roles From Official Sources

HireMeOrElse queries official ATS public APIs first — Greenhouse, Lever and Ashby — then RSS/Atom feeds and the Hacker News "Who is Hiring" threads, plus selected community sources. It never scrapes a rendered careers page when a public feed exists, and it never touches LinkedIn or Indeed apply flows. Nigerian boards (Jobberman, MyJobMag, Hot Nigerian Jobs) are in scope with a published probe first — see `docs/NIGERIA-PROBE.md`. Until that probe lands as adapters, Nigeria coverage comes through JSearch / Google for Jobs, which indexes them.

### Reject Low-Quality Leads

A deterministic quality gate runs before any LLM call and before ranking. It rejects postings with no apply URL (or one that 404s or redirects to a generic careers page), postings older than 30 days, thin postings (under 200 words of extracted text), red-flag postings (unpaid, commission-only, "no budget", homework, "exposure", pay-for-equipment), seniority mismatches against your preference, and postings with no attributable company. Undated postings fail closed. Every rejection is logged with its reason, so you can tune thresholds instead of guessing.

### Rank Fit Transparently

Ranking combines five signals: a deterministic fit rubric (skill overlap, seniority alignment, location/work-mode match, salary overlap when published), vector similarity between your master CV and the job description, a freshness boost for postings under 24 hours old, your own feedback (approvals and rejections with reasons adjust future scores), and — only for high-scoring leads, as a cost control — an optional cheap-model evaluation. Score bands are fixed and visible: 90–100 excellent, 76–89 strong / worth tailoring, 60–75 plausible, 40–59 weak, 0–39 wrong field. The tailor bar is 76; the show bar is 45. The approval screen shows the full breakdown — opaque scores undermine trust.

### Generate Tailored Packages

For each lead above the bar, the tailoring pipeline writes a complete CV and cover letter in LaTeX: the drafter reorders your real bullets so the most relevant evidence comes first, injects exact job-description keywords only where your master CV truthfully supports them, and writes a 3–4 paragraph cover letter with a specific hook, two mapped achievements and a close. A reviewer pass (fresh context, grounding audit against the master CV) checks page count (CV ≤ 2 pages, letter 1 page), keyword coverage and ATS text-extraction validity, iterating up to three times. Then the documents compile and pass `pdftotext` assertions — your name first, contact details as plain text, no `(cid:` artefacts, no soft hyphens. A draft that fails verification never reaches the approval queue. A writing-quality layer (plain, active, one idea per sentence, plus a humanizer pass) keeps the text sounding like you. It never promises to "pass AI detectors" — detector evidence is mixed and unreliable, and no such promise is made.

---

## Why This Exists

Most job-search tools make one of two mistakes:

| Problem | Result |
|---|---|
| They scrape too broadly | You drown in stale, irrelevant or spammy jobs |
| They automate too aggressively | You lose control — and sometimes your account |
| They rank opaquely | Nobody knows why a job was recommended |
| They send the same CV everywhere | Hiring managers can tell, and it shows |
| They are cloud-first | Your CV and search history live on someone else's server |
| They hide their pricing | You find out the cost after you have invested hours |

HireMeOrElse takes a different path:

```
More signal.
More explanation.
More local control.
More honest limits.
Less blind automation.
```

One tailored application you approved beats a hundred identical ones you never saw.

---

## Product Principles

| Principle | Meaning |
|---|---|
| Local-first | Your profile, leads, tracker, generated documents and settings live on your machine by default |
| Explainable | Every important ranking and filtering decision shows its reason |
| Human-controlled | Generated materials are drafts for review, not submissions — nothing goes out without your approval |
| Honest fallback | If vectors, models or source data fail, the app says so and labels the degraded result |
| Approval-gated | L1 approve-each is the default. Higher autonomy is locked until it is proven, not promised |
| Truthful tailoring | Keywords are injected only where your real CV supports them; the reviewer checks grounding, not fluency alone |
| Contributor-friendly | Adding a source adapter should be approachable and testable |

---

## Architecture

```mermaid
flowchart TB
    subgraph Desktop["Tauri v2 Desktop Shell"]
        UI["React 19 + TypeScript UI<br/>Dashboard / Approvals / Tracker / Sources / Settings"]
        Bridge["Tauri Commands<br/>Keychain + Sidecar Launcher"]
    end
    subgraph Backend["Python Sidecar (localhost only)"]
        API["FastAPI + WebSockets"]
        Disc["Discovery + Source Adapters"]
        Gate["Quality Gate"]
        Ranker["Ranker / Evaluator"]
        Tailor["Tailoring: Drafter + Reviewer<br/>LaTeX / Typst compile + verify"]
        Submit["Submission Engine<br/>Tier A / B / C"]
        MCP["MCP Server<br/>7 tools, stdio + Streamable HTTP"]
    end
    subgraph LocalData["Local Data Layer"]
        SQLite["SQLite — profile, leads, tracker"]
        LanceDB["LanceDB Vectors<br/>local ONNX all-MiniLM-L6-v2"]
        Files["Generated PDFs + LaTeX<br/>~/HireMeOrElse/documents/"]
        Keys["OS Keychain<br/>API keys, backend only"]
    end
    UI --> Bridge --> API
    API --> Disc --> Gate --> SQLite
    API --> Ranker
    Ranker --> LanceDB
    API --> Tailor --> Files
    API --> Submit
    API --> MCP
    API --> SQLite
```

| Area | Technology |
|---|---|
| Desktop shell | Tauri v2 (Rust) — small installer, low idle memory; Electron is the documented fallback if Tauri fights back |
| Frontend | React 19, TypeScript, Vite 6, Tailwind CSS 4, TanStack Table for the tracker |
| Backend sidecar | Python 3.12+, FastAPI + WebSockets, localhost only; core is stdlib-only, extras are opt-in (see below) |
| Local store | SQLite (profile, leads, tracker) |
| Vector store | LanceDB, with a bundled local ONNX model (`all-MiniLM-L6-v2`, 384-dim); without the vector extras, ranking degrades honestly to a labelled hash fallback |
| Embeddings | Local ONNX model — no API key required for matching |
| LLM providers | Keyed (optional): Anthropic, OpenAI, Google, OpenRouter, Ollama. CLI-subscription (opt-in only, with warning): Claude Code, Codex, Gemini, Copilot CLIs |
| Documents | LaTeX (Jake's Resume template, pdfLaTeX) with Typst as a fast preview path; `pdftotext` assertions gate both |
| Secrets | OS keychain via the Rust `keyring` crate, backend only — the frontend never sees raw keys |
| Submission | Playwright live driver for Tier A only (optional `live` extra) |
| Demo | Muse Space demo — mock data only, submission disabled (package in `demo/`; not deployed to a public URL — deployment is a maintainer step, see `docs/RELEASE.md`) |

**First-run runtime.** There is none: the Python sidecar is built into a binary and copied into the Tauri resources at build time, so the installers bundle everything and nothing downloads on first launch. A first-run runtime pack (download-once, cache-afterwards) is a P1 import, not a v0.1.0 feature.

**Python extras.** The core runs on the standard library alone. Install extras only for the capability you need:

| Extra | Install | What it enables |
|---|---|---|
| `sidecar` | `pip install "hiremeorelse[sidecar]"` | FastAPI + Uvicorn + python-multipart — the HTTP/WebSocket sidecar |
| `vector` | `pip install "hiremeorelse[vector]"` | onnxruntime + transformers + LanceDB + NumPy — real semantic matching |
| `live` | `pip install "hiremeorelse[live]"` | Playwright — the Tier A live submission driver (`playwright install chromium` once) |

More detail: `docs/API-CONTRACT.md` (sidecar API), `docs/phase-1-discovery.md` through `docs/phase-5-polish.md` (phase notes).

---

## Repository Map

```
hiremeorelse/
|-- app/            React 19 + TypeScript + Vite + Tailwind frontend
|   `-- package.json   scripts: dev, build, typecheck, preview
|-- src-tauri/      Tauri v2 shell (Rust) + keychain + sidecar launcher
|-- hiremeorelse/   Python sidecar core (config, models, db, llm, tracker, sidecar)
|-- discovery/      Job discovery: feeds, gate, ranking, registry, scheduler
|-- tailoring/      CV/cover-letter tailoring: templates, LaTeX/Typst compile + verify,
|                   resume import (PDF/DOCX/TXT/MD/TeX), drafter–reviewer, humanizer
|-- approval/       Approval queue + submission engine (L1 default; L2/L3 locked
|                   until Phase 3 proves Tier A — see docs/phase-3-approval.md)
|-- mcp_server/     MCP server: 7 tools over stdio + Streamable HTTP
|-- heartbeat/      Digest scheduler (5 digests/day by default, configurable 1–5)
|-- channels/       Telegram + WhatsApp notification channels
|-- notifications/  Native desktop notifications (opt-in, quiet hours)
|-- config/         Example configs (preferences / sources / llm — placeholders only)
|-- landing/        Landing page (hero, L1/L2/L3 cards, FAQ, pricing)
|-- demo/           Muse Space demo (mock data only, submission disabled)
|-- docs/           PRD-derived docs: API contract, phase notes, release notes,
|                   Nigeria probe, submission safe-defaults, version-gap note
|-- live_proof/     Live verification evidence
|-- scripts/        Build and maintenance scripts
|-- skills/         Agent skill instructions (skills/SKILL.md + skills/adapters/)
|-- tests/          unittest suite (stdlib only, plus FastAPI/LanceDB extras)
|-- data/           Local data (gitignored personal data lives here at runtime)
|-- deploy/         Deployment notes
|-- SKILL.md        The HireMeOrElse skill: setup → discover → gate → rank →
|                   tailor → approve → submit → track → heartbeat
|-- CONTRIBUTING.md Contribution rules
|-- SECURITY.md     Security policy
|-- LICENSE         AGPL-3.0
|-- pyproject.toml  Python packaging (stdlib core + optional extras)
`-- seed_list.example.json   Example employer seed list
```

---

## Quick Start

### Install The Desktop App

Use this path if you are not a developer and just want to run HireMeOrElse. Open the latest [GitHub Release](https://github.com/ArchibongHQ/hiremeorelse/releases/tag/v0.1.0) and grab the asset for your platform.

| Platform | Download | Notes |
|---|---|---|
| Windows | `HireMeOrElse_0.1.0_x64_en-US.msi` (5,296,128 bytes) or `HireMeOrElse_0.1.0_x64-setup.exe` (3,757,367 bytes) | Run the installer; SmartScreen may ask you to confirm |
| macOS (Apple Silicon) | `HireMeOrElse_0.1.0_aarch64.dmg` (4,527,745 bytes) | Not code-signed or notarized — if macOS says the app is unverified, allow it in **System Settings → Privacy & Security → Open Anyway** |
| Linux (Debian/Ubuntu) | `HireMeOrElse_0.1.0_amd64.deb` (6,144,204 bytes) | `sudo dpkg -i` the file |
| Linux (portable) | `HireMeOrElse_0.1.0_amd64.AppImage` (86,104,568 bytes) | `chmod +x` then run it |

Every installer is built by GitHub Actions from the release tag (workflow `.github/workflows/build.yml`, on push of a `v*` tag). The v0.1.0 Release page itself was assembled by hand — there is no tag-triggered Release job yet, so SHA256 checksums are **not** attached to v0.1.0; verify by filename and byte size for now. A Release job with checksums and `latest.json` is a P0 import in Phase 3.

### Requirements

| Tool | Version |
|---|---|
| Python | 3.12+ (core is stdlib-only) |
| Node.js | 22 (CI: `setup-node` 22) |
| Rust | Stable toolchain (CI: `dtolnay/rust-toolchain@stable`); Python 3.13 on the CI build runners, Python 3.12+ for the core (`pyproject.toml`) |
| Git | Any modern version |

Optional:

- Ollama for local-model tailoring with no API key.
- A LaTeX distribution (pdfLaTeX) for CV compilation, or Typst for the fast preview path.
- Playwright Chromium (`playwright install chromium`) only for Tier A live submission work.

### Fast Frontend Preview

Use this path if you just want to inspect the UI, design direction, or frontend code.

```
git clone https://github.com/ArchibongHQ/hiremeorelse.git
cd hiremeorelse
cd app
npm ci
npm run dev
```

This starts the Vite frontend only. Backend-backed workflows may show empty, mocked, or unavailable states depending on the screen.

### Full Desktop Setup

Use this path if you want the Tauri shell and the Python backend sidecar.

```
git clone https://github.com/ArchibongHQ/hiremeorelse.git
cd hiremeorelse
python3 -m unittest discover -s tests -v
cd app
npm ci
npm run build
```

Then run the desktop shell in development mode (there is no root `package.json`, so there is no `npm run tauri dev` — the Tauri CLI is the dev entry point; `tauri.conf.json` runs `npm run dev` as its `beforeDevCommand` and serves the frontend at `http://localhost:1420`):

```
cargo tauri dev
```

For a production build instead:

```
cargo tauri build
```

`cargo tauri dev` needs the Tauri CLI (`cargo install tauri-cli --version "^2"`, as CI does in `.github/workflows/build.yml`) and, on Linux, the Tauri system libraries (`libgtk-3-dev libwebkit2gtk-4.1-dev libappindicator3-dev librsvg2-dev patchelf`). The native build was not completed on the original build VM for want of those libraries — see the note in `src-tauri/Cargo.toml` — so run the first desktop build on a machine with a Rust toolchain and those libraries installed.

Try the pieces (Python core, no install needed beyond Python 3.12+):

```python
from hiremeorelse.config import Preferences
from hiremeorelse.db import connect, init_db
from hiremeorelse.llm import HttpOpenAICompatibleClient, CostLedger

prefs = Preferences(roles=["Software Engineer"], locations=["Remote"],
                    seniority="mid")
conn = connect("hiremeorelse.db")  # personal data file — gitignored
init_db(conn)

# API key comes from the OS keychain / Secure Vault, never from a file.
import os
client = HttpOpenAICompatibleClient(
    "openai", model="your-model-id-here", api_key=os.environ["OPENAI_API_KEY"],
    ledger=CostLedger(daily_budget_usd=prefs.llm_budget_usd_per_day),
)
```

### Before Opening An Issue

- Check whether the bug is in supported core behaviour or in experimental/locked automation (L2/L3, Tier C handoff paths).
- Remove API keys, cookies, CVs, local databases and generated private documents from logs or screenshots.
- For source requests, include a public example URL and the expected normalized fields.
- For ranking bugs, include the expected score behaviour and sanitized job/profile snippets.
- For tailoring bugs, include which check failed (compile, text extraction, keyword coverage) rather than only the PDF.

---

## Development Commands

| Task | Command |
|---|---|
| Python tests (stdlib only) | `python3 -m unittest discover -s tests -v` |
| Python tests, sidecar extras | Install `hiremeorelse[sidecar]` first, then the same `unittest` command |
| Install frontend dependencies | `cd app && npm ci` |
| Frontend dev server | `cd app && npm run dev` |
| Frontend build | `cd app && npm run build` |
| Frontend typecheck | `cd app && npm run typecheck` |
| Frontend preview | `cd app && npm run preview` |
| Desktop build | `cargo tauri build` |
| Rust check | `cd src-tauri && cargo check` |
| Rust tests | `cd src-tauri && cargo test` |

The Python suite is the source of truth for behaviour: **628 tests, 0 failed** at the v0.1.0 closeout baseline (run twice), 651 on the resume-import branch. There is no single `npm run check` umbrella script in this repo — run the Python suite plus the frontend typecheck and build before opening a PR.

---

## Standard Procedure

Use this workflow for normal development and pull requests:

1. Sync from the lockfiles: `cd app && npm ci`; install the Python extras your change needs (`sidecar` / `vector` / `live`).
2. Keep changes focused. Core product work should preserve local-first storage, explainable ranking, truthful tailoring and human-reviewed generation. L2/L3 stay locked; browser submission stays Tier A only.
3. Run targeted checks for the area you changed, then run the full Python suite plus frontend typecheck and build before opening a PR when practical.
4. Add or update tests for behaviour changes. Use regression tests for ranking, source, API, storage and generation changes.
5. Update docs whenever setup, commands, release behaviour, user-facing workflows, source adapter contracts or privacy expectations change.
6. Do not commit `.env`, API keys, cookies, bearer tokens, private CVs, local databases, vector stores, generated PDFs, app data, or generated sidecar binaries. Personal data is gitignored from day one.
7. Never commit directly to `main`. Every feature or fix gets a descriptive branch off `main`, small atomic signed commits, and a PR against `main` with a brief summary of what was built and why.

Use this release flow for maintainer builds:

1. Bump the version in `pyproject.toml`, `app/package.json` and the Tauri config together.
2. Run local validation: the full Python suite, frontend typecheck + build, and a desktop build on a machine with a Rust toolchain.
3. Push a `vX.Y.Z` tag and let GitHub Actions build the installers (workflow `.github/workflows/build.yml` — the only workflow in the repo). The workflow uploads the installers as CI artifacts; it does **not** publish a GitHub Release, so for v0.1.0 the Release page was assembled by hand. A tag-triggered Release job (checksums + `latest.json`) is a P0 import in Phase 3 — until it lands, never claim a release was published by CI alone.
4. Verify the published assets (all five installers, byte sizes, checksums) before announcing the release.
5. Update the Current Status table in this README and `docs/RELEASE.md` for the new version.

Detailed release notes live in `docs/RELEASE.md`.

---

## Agent Skill And MCP

HireMeOrElse includes two reusable agent surfaces:

- An agent-neutral skill at `skills/SKILL.md` (with `skills/adapters/` and a root `SKILL.md` copy)
- A lightweight MCP server at `mcp_server/` (stdio + Streamable HTTP, spec pinned to 2026-07-28)

The skill is plain Markdown. It is written to be useful in any AI coding assistant that can load local instructions. It tells an agent how to work safely inside this repository: setup → discover → gate → rank → tailor → approve → submit → track → heartbeat, preserving local-first behaviour, keeping ranking explainable, treating L2/L3 as locked, and using the existing backend/frontend patterns.

### Use The Skill

Point your agent or assistant at:

```
skills/SKILL.md
```

If your agent expects skills in a separate directory, copy or symlink the `skills/hiremeorelse` folder into that tool's skill/instruction location. The skill has no runtime dependency on any one assistant's APIs.

### Use The MCP Server

The MCP server exposes:

| Tool | Purpose |
|---|---|
| `score_job_fit` | Score a raw job description against the candidate profile |
| `evaluate_lead_quality` | Run the deterministic quality gate for a normalized lead |
| `extract_lead_intel` | Extract company, location, budget, urgency, stack and signal quality from lead text |
| `send_heartbeat` | Dispatch the email digest summary |
| `get_pending_approvals` | List applications awaiting review, with diff metadata and verification status |
| `get_tracker_summary` | Return counts by status, response rate and follow-up reminders |
| `ats_fetch` | Fetch a job from a company ATS feed |

Start the server over stdio (from the repo root):

```
python3 -m mcp_server.mcp_server
```

Or over Streamable HTTP (localhost only by default; remote binding requires a token — see `mcp_server/http_server.py`):

```
python3 -m mcp_server.http_server --host 127.0.0.1 --port 8766
```

Example MCP client configuration (stdio):

```json
{
  "mcpServers": {
    "hiremeorelse": {
      "command": "/absolute/path/to/hiremeorelse/.venv/bin/python",
      "args": ["-m", "mcp_server.mcp_server"],
      "cwd": "/absolute/path/to/hiremeorelse"
    }
  }
}
```

More detail: `docs/phase-4-mcp-heartbeat.md` and `docs/API-CONTRACT.md`. External MCPs are used, not built: Gmail/Sheets/Drive (Google official hosted endpoints), Notion (one-way sync only), GitHub (repo workflow), Playwright MCP for dev/testing only.

---

## Core Concepts

### Source Adapters

Source adapters turn external job sources into normalized lead dictionaries. Priority order: official ATS public APIs first (Greenhouse, Lever, Ashby — all probed 200 OK on 7 Dec 2026), then company career pages via ATS detection (Workday, SmartRecruiters, Workable, Recruitee, Personio, Breezy), then RSS/Atom feeds, then Hacker News hiring threads and YC Work at a Startup. Discovery runs every 6 hours per source (2–4×/day for the top-50 employers). Deduplication: canonical URL (tracking params stripped, remainder sorted) → MD5, first 16 hex as lead ID, plus a company/title fingerprint. Source health is logged; an adapter is marked degraded after repeated failures. The employer seed list is the critical dependency — Tier A yields nothing without it (~500 employers ≈ 100–300k roles).

```mermaid
flowchart LR
    A["Raw Source"] --> B["Adapter"]
    B --> C["Normalized Lead"]
    C --> D["Quality Gate"]
    D --> E["Rank + Tailor"]
```

### Quality Gate

The gate runs before any LLM call, so no model time is spent on leads that should never have entered the pipeline. It checks:

| Signal | Example |
|---|---|
| Apply URL exists | Reject rows with no source/apply URL, a 404, or a redirect to a generic careers page |
| Posting depth | Reject postings under 200 words of extracted text |
| Freshness | Three rings: under 24h first, 1–7 days auto-queue, 8–30 days manual browse only, over 30 days dropped |
| Seniority | Reject senior/lead/principal roles when your preference is entry or junior (and vice versa unless you override) |
| Red flags | Reject unpaid, commission-only, no-budget, homework, exposure or pay-for-equipment postings |
| Company/context | Penalize missing company name or unattributable source |
| Dates | Undated fails closed; future-dated by more than 1 day is rejected |

### Ranking

Ranking combines:

- Deterministic fit rubric (skill overlap, seniority, location/work mode, salary overlap)
- Vector similarity (master CV vs job description, local ONNX embeddings, honest hash-fallback labelling)
- Freshness boost (postings under 24h get a multiplier)
- User feedback (approvals/rejections with reasons adjust future scores, max delta ±18)
- Optional cheap-model evaluation — only for high-scoring leads, clamped to hard caps, a cost control not a ranking replacement

Reference weights (from the JustHireMe scoring engine this project re-implements from its behaviour spec): role 15 / stack 20 / proof 18 / seniority 20 / logistics 12 / semantic 15; non-software roles are dominated by semantic fit (45). Hard caps: wrong-field 15, seniority 30/38/45/48, stack 42/52, thin 68.

### Vector Matching

```mermaid
flowchart LR
    Resume["Master CV"] --> Embed["Local ONNX embeddings<br/>all-MiniLM-L6-v2, 384-dim"]
    Embed --> Vectors["LanceDB"]
    Job["Job Description"] --> Query["Semantic Query"]
    Query --> Vectors
    Vectors --> Fit["Semantic Fit Signal"]
    Fit --> Rank["Ranker"]
```

Without the vector extras installed, matching falls back to a hash-based similarity that is labelled as degraded in the UI — never presented as real semantic matching.

### Customizer

For a strong lead, the tailoring pipeline produces:

| Output | Purpose |
|---|---|
| Tailored CV (PDF + LaTeX source) | Role-specific CV package, verified for ATS text extraction |
| Cover letter (PDF + LaTeX source) | Focused application narrative, 3–4 paragraphs |
| Side-by-side diff | Master CV vs tailored CV, additions/removals highlighted |
| Verification badge | "PDF verified for ATS text extraction" — or the specific failure reason |
| Keyword coverage | Shows what the generated package covers, and what it honestly does not |
| Cost per application | Estimated LLM cost for this application (~$0.046 at the recommended model mix) |
| Follow-up drafts | Drafts only, never sent — 10-day quiet, max 2 drafts |

The drafter–reviewer loop (up to 3 iterations) and the compile + `pdftotext` assertions are what separate this from a mail-merge: a draft that fails never reaches your approval queue, and a transient LLM error falls back to a deterministic package rather than silently shipping a generic CV as approved.

---

## Configuration And Privacy

Settings are configured inside the desktop app (Dashboard / Approvals / Tracker / Sources / Settings). API keys are **never** stored in code, config files, or this repo. At runtime they live in the OS keychain (Rust `keyring` crate, backend only; the frontend never sees raw keys). In development, pass them via environment variables. See `SECURITY.md`. Personal data — master CV, keys, tracker database, `.env` — is gitignored from day one.

Local data may include:

| Data | Stored Locally |
|---|---|
| Profile + preferences | Yes (SQLite) |
| Lead store + tracker | Yes (SQLite) |
| Vector tables | Yes (LanceDB) |
| Generated PDFs + LaTeX sources | Yes (`~/HireMeOrElse/documents/`) |
| Settings | Yes |
| API keys | Yes (OS keychain, not a file) |
| Activity history | Yes |

What leaves your machine: calls to the LLM provider you configured (with the job text and your CV content needed to tailor), requests to the ATS feeds and sources you enabled, and — only if you turn it on — heartbeat digest emails via SMTP/Gmail. Nothing else is uploaded anywhere. There is no account, no cloud sync, and no telemetry in the desktop app.

Do not share screenshots, logs, local app data, issue attachments or database files that contain API keys, cookies, private CVs or personal data.

### LLM Backends

One interface, `LLMClient.complete()`. API-key providers in the MVP: Anthropic, OpenAI, Google, OpenRouter, Ollama. Model IDs are never hardcoded — the model is always supplied in config (use a live model catalog such as models.dev plus free-form entry; model names and prices move monthly). Task-to-model mapping: JD analysis on the fast/cheap tier, tailoring on the mid tier, reviewer and humanizer on the fast/cheap tier. A daily budget cap is a hard stop: once it would be exceeded, no further call is made. Token usage is logged per operation and the estimated cost is shown per application.

CLI-subscription backends (Claude Code, Codex, Gemini, Copilot CLIs) are also available, shelling out to your own logged-in CLI. They are **opt-in only, never the default**, and selecting one always shows this warning:

> This backend routes your consumer CLI subscription through its command-line tool. Providers do not officially bless re-exposing a consumer subscription this way. Account-suspension risk and opaque usage caps land on YOUR paid account. Use only if you accept that risk.

---

## Release Builds

Every release builds installers for **Windows, macOS, and Linux** from a single `v*` tag via GitHub Actions. The pipeline builds each platform's sidecar and Tauri installer and uploads them as CI artifacts; v0.1.0 ships five installers (see the [Quick Start](#quick-start) table for exact filenames and byte sizes). The Release page itself is still assembled by hand until the P0 Release job lands — see below.

```
# Maintainer release smoke (after tagging):
# 1. Push the vX.Y.Z tag
# 2. GitHub Actions builds all five installers
# 3. Verify every asset (filename, byte size, checksum) before announcing
```

Honest state of the release machine: the only workflow is `.github/workflows/build.yml`. It builds on every PR and on push of a `v*` tag, and uploads the five installers as CI artifacts — it does **not** publish a GitHub Release, generate SHA256 checksums, or write a `latest.json` updater feed, and the v0.1.0 Release page was assembled by hand from those artifacts. Windows and macOS builds are not code-signed or notarized, so the OS may warn on first launch (see the install table above). Code signing, macOS notarization, and a tag-triggered Release job with checksums + `latest.json` are the next packaging milestones — the Release job is a P0 import in Phase 3.

Release notes for each version live in `docs/RELEASE.md`.

---

## How It Compares

Verified against the implementation plan's research (7 Dec 2026). Only claims verified there are made here.

|  | HireMeOrElse | JustHireMe | AutoApplyr | ai-job-search |
|---|---|---|---|---|
| Licence | AGPL-3.0 | AGPL-3.0 | Proprietary SaaS | MIT |
| Local-first desktop | Yes (Tauri v2 shell + React frontend + Python sidecar) | Yes (Tauri) | No (SaaS) | No (Claude Code framework) |
| Approval gate before sending | Yes, L1 default | Yes | Yes (L1 default) | Yes ("proceed?") |
| Deterministic quality gate | Yes | Yes (code-verified) | Yes | Yes |
| Tailored CV per job | Yes (LaTeX, Jake's) | Yes (PDF, no LaTeX) | Yes | Yes |
| Drafter–reviewer + ATS text check | Yes | No | — | Yes |
| Heartbeat digests (5×/day) | Yes | No | No | No |
| Editable tracker as first-class tab | Yes (20 columns) | Tracker exists | Yes | CSV tracker |
| LLM-agnostic engine | Yes | Yes | — | Claude Code required |
| Daily ceiling | 100/day (ceiling, not quota) | — | 500/mo (~16/day) | One job at a time |
| Auto-apply tiers L1/L2/L3 | Yes (L1 default) | Lab only, unsupported | Yes | Manual submit |

**Inspired by:** JustHireMe (AGPL-3.0, local-first design, deterministic gate, explainable ranking, MCP tools), AutoApplyr (7-step loop, L1/L2/L3 autonomy, "Never…" pledges), and ai-job-search (posting-integrity guard, drafter–reviewer loop, ATS text-layer check, follow-up drafts). HireMeOrElse is a clean-room re-implementation from behaviour specs and tests — no competitor code is copied. Where JustHireMe behaviour is re-implemented under the same AGPL-3.0 licence, attribution is kept here, not in code.

> Version note: JustHireMe's site reports v1.7.0, but the code read for this project was v1.4.0 — see `docs/justhireme-version-gap.md`. Do not quote v1.7.0 as code-verified.

**What HireMeOrElse does not do:** no LinkedIn Easy Apply or Indeed apply automation, no CAPTCHA solving, no fingerprint evasion, no detector-score promises. Those are the difference between a tool and a ban.

---

## Contributing

The best first contribution path is source quality and tailoring correctness.

- **Good First Issues** — Add parser fixtures, improve docs, polish UI copy, or add a small source rule.
- **Source Contributors** — Add ATS/company-board adapters with normalized lead fields and quality-gate tests.
- **Ranking Contributors** — Improve score bands, seniority handling, semantic fallback, and feedback learning.
- **Tailoring Contributors** — Improve the reviewer checks, the LaTeX verification assertions, or the writing-quality layer.

Start here:

| Document | Purpose |
|---|---|
| [CONTRIBUTING.md](CONTRIBUTING.md) | Contribution rules and development workflow |
| [SECURITY.md](SECURITY.md) | Privacy and responsible reporting |
| [docs/API-CONTRACT.md](docs/API-CONTRACT.md) | Sidecar API design |
| [docs/phase-1-discovery.md](docs/phase-1-discovery.md) | Source adapter contract |
| [docs/phase-2-tailoring.md](docs/phase-2-tailoring.md) | Tailoring pipeline |
| [docs/phase-3-approval.md](docs/phase-3-approval.md) | Approval + submission rules |
| [docs/phase-4-mcp-heartbeat.md](docs/phase-4-mcp-heartbeat.md) | MCP + heartbeat design |
| [docs/RELEASE.md](docs/RELEASE.md) | Release notes and checklist |
| [docs/NIGERIA-PROBE.md](docs/NIGERIA-PROBE.md) | Nigerian boards probe |

Please do not open public issues or pull requests with API keys, CVs, cookies, bearer tokens, or database files. No personal data in pull requests, ever.

---

## Experimental Automation

Some capability in this repository is deliberately **not** part of the supported job workflow. The line matters, so here it is plainly:

| Status | Meaning |
|---|---|
| Supported core | Discovery, quality gate, ranking, tailoring, L1 approval, Tier A/B submission, tracker, heartbeat, MCP |
| Locked, not experimental | L2 auto-apply and L3 autopilot — code exists, but all four lock layers refuse them until Phase 3 proves Tier A reliability (see `docs/phase-3-approval.md` and `docs/submission-safe-defaults.md`) |
| Experimental / lab | The Playwright live driver beyond Tier A; any submission path that meets a CAPTCHA or a bot check falls back to handoff, never to a bypass |
| Graceful handoff only (Tier C) | Workable hides its submit button behind Cloudflare Turnstile — do not attempt to bypass; the application is marked "manual submission required", the URL opens in your browser with the tailored PDF pre-downloaded, and you submit |
| Not marketed as core | The product works without any of the above |

Safeguards that always apply: at most 5 submissions per hour per source domain; every submission attempt logged with timestamp, status and screenshots on failure; never retry a failed submission more than once, and never retry a CAPTCHA failure automatically; submit-once lock (never apply twice); double opt-in on the approve card; vision/LLM screenshot actions can never authorise a submit.

---

## Roadmap

```mermaid
timeline
    title HireMeOrElse Roadmap
    Shipped : Phases 0-5 (foundation, discovery, tailoring, approval, MCP + heartbeat, polish)
            : v0.1.0 installers (Windows / macOS / Linux)
            : 20-column tracker + native notifications
            : Telegram + WhatsApp channels
            : 628 tests green, closeout verified
    Next : Gmail test send (SMTP app password — maintainer step)
         : Code signing + macOS notarization
         : Nigerian-board adapters from the probe (MyJobMag first)
         : Auto-update from GitHub releases (P0 import)
         : Dark mode — Light / Dark / System (P0 import)
         : Tag-triggered Release job: checksums + latest.json (P0 import)
    Later : L2/L3 proof gate — unlock only after Tier A reliability is proven
          : More ATS adapters and parser fixtures
          : OS keychain polish + settings UX
          : Ranking evaluation dataset
```

Near-term priorities:

- **Prove the heartbeat end to end** — the digest plumbing is test-verified (14/14 tests) but has never sent a real email. The remaining step is a maintainer action: turn on 2-Step Verification, create a Gmail app password, and enter it via the Secure Vault (never in chat). Then one test digest is sent and the result reported.
- **Code signing and macOS notarization** — remove first-launch security warnings.
- **Nigerian-board adapters** — MyJobMag is the least hostile probe result; Jobberman and Hot Nigerian Jobs need lawful routes only (no crawling against their terms).
- **L2/L3 proof gate** — L2/L3 unlock only after Phase 3 proves Tier A reliability on real submissions. No date is promised.
- **More high-quality ATS/company source adapters** and stronger quality-gate tests.
- **Clearer vector-matching state in the UI** — degraded hash fallback must stay visibly labelled.

There is no `ROADMAP.md` in the repo yet; this section is the roadmap until one is written.

---

## Legal & Privacy

HireMeOrElse is local-first: your profile, leads, tracker and generated documents stay on your device. The only things that leave your machine are the ones you enable: LLM calls to your chosen provider, requests to the ATS feeds and sources you enabled, and opt-in heartbeat emails.

- **No account, no cloud sync, no telemetry** in the desktop app.
- **No scraping of LinkedIn or Indeed**, no CAPTCHA solving, no fingerprint evasion — the tool respects the sources' terms and the law as documented in `docs/NIGERIA-PROBE.md` and the PRD.
- **Your data is yours**: export the tracker as CSV/JSON at any time; delete the local database and documents to remove it entirely.
- **Security reporting**: see [SECURITY.md](SECURITY.md). Do not open public issues with secrets or personal data.

These notes govern use of the app; the source code is licensed separately under AGPL-3.0 (below).

---

## License

HireMeOrElse is open source under the **GNU Affero General Public License v3.0 only (AGPL-3.0)** — see [LICENSE](LICENSE) for the full text.

You may use, modify, and self-host HireMeOrElse, including with your own API keys, under the terms of the AGPL-3.0 licence. If you modify HireMeOrElse and make it available over a network, the AGPL requires you to provide the corresponding source code for that modified version to the users of the network service. That network-use clause is what makes the AGPL different from the MIT or GPL licences for a tool like this one: running a modified version as a service counts as distribution.

There is **no commercial licence and no paid tier**. HireMeOrElse is AGPL-3.0 only — free, with pricing published on the landing page (free, AGPL-3.0, no paid tier) because hidden pricing is the top complaint about tools in this space. If you want to use HireMeOrElse outside the AGPL terms, the answer is to comply with the AGPL, not to buy an exception.

> Why was this section missing before? The original README recorded the licence only as a one-line bullet ("Licence: AGPL-3.0 (see `LICENSE`)"). The `LICENSE` file always existed at the repo root and GitHub always showed AGPL-3.0 in the sidebar — the project was licensed, but the README never explained what that licence means. This section fixes that.

---

## Maintainer Note

This project is being built in the open because one person cannot cover every job source, every market, every ranking edge case, and every packaging path alone — and because job seekers deserve a tool that shows its work instead of spraying their CV into the void.

The goal is a useful local tool and a welcoming codebase where contributors can add sources, improve ranking, sharpen tailoring, and help job seekers get better signal with less noise — with a human approving every single application.
