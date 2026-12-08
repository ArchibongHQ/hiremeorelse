# HireMeOrElse

> Apply to 100 jobs. Every one tailored. Every one yours to approve.

HireMeOrElse finds open roles, checks each one is real and fresh, works out
how well it fits you, writes a CV and cover letter tailored to that exact
job, shows them to you, and — only after you say yes — sends the application
and records it in a spreadsheet you can edit. It can prepare up to 100
tailored applications a day, but you are the bottleneck on purpose: nothing
goes out without your approval.

- **Licence:** AGPL-3.0 (see `LICENSE`)
- **Maintainer:** Peter Archibong (ArchibongHQ)
- **Status:** Phases 0–5 merged on `main` (PRs #1–#19, all merged) —
  foundation, discovery, tailoring, approval, MCP + heartbeat, polish.
  Desktop (Tauri v2 + React + Python sidecar) is the product; the Muse
  Space demo uses mock data only, with submission disabled.

## The loop

Setup → Discover → Quality Gate → Rank → Tailor → User Approval → Submit →
Track → Heartbeat (5 digests/day by default, configurable 1–5).

Applications queue independently — new ones pile up while earlier ones await
review. "Pending" is a first-class state, not an error.

Reminders are native desktop notifications (opt-in, Settings → Desktop
notifications): approvals waiting, digest ready, submissions, and new
matching roles, on the same 1–5×/day rhythm as the email heartbeat, with
a quiet-hours window. The email heartbeat stays opt-in and unchanged;
notifications are the recommended reminder channel because they need no
credentials and cannot land in spam.

## Tracker syncs

Two optional one-way syncs keep the tracker current without giving
anything inbox access:

- **Inbox sync** — forward only the job emails you choose, ingest the
  saved file, and the tracker proposes status updates with the sender,
  subject and snippet as citation. Nothing changes until you approve
  the batch; an email never moves an application backwards. See
  `docs/INBOX-SYNC.md`.
- **Notion sync** — publish tracker metadata (company, role, status,
  fit score, priority, URL, date applied, next action) to a Notion
  database, one way only, with a dry-run first. Resume and
  cover-letter contents never leave the machine. See
  `docs/NOTION-SYNC.md`.

## Quick start

Requires Python 3.12+, stdlib only — no third-party packages.

```bash
python3 -m unittest discover -s tests -v
```

Try the pieces:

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

## Secrets

API keys are **never** stored in code, config files, or this repo. At runtime
they live in the OS keychain (Rust `keyring` crate, backend only; the
frontend never sees raw keys). In development, pass them via environment
variables. See `SECURITY.md`. Personal data — master resume, keys, tracker
database, `.env` — is gitignored from day one (see `.gitignore`).

## LLM backends

One interface, `LLMClient.complete()`. API-key providers in the MVP:
Anthropic, OpenAI, Google, OpenRouter, Ollama. Model IDs are never
hardcoded — the model is always supplied in config. A daily budget cap is a
hard stop: once it would be exceeded, no further call is made.

CLI-subscription backends (Claude Code, Codex, Gemini, Copilot CLIs) are also
available, shelling out to the user's own logged-in CLI. They are **opt-in
only, never the default**, and selecting one always shows this warning:

> This backend routes your consumer CLI subscription through its
> command-line tool. Providers do not officially bless re-exposing a consumer
> subscription this way. Account-suspension risk and opaque usage caps land
> on YOUR paid account. Use only if you accept that risk.

## How it compares

Verified against the implementation plan's research (7 Dec 2026). Only
claims verified there are made here.

| | HireMeOrElse | JustHireMe | AutoApplyr | ai-job-search |
|---|---|---|---|---|
| Licence | AGPL-3.0 | AGPL-3.0 | Proprietary SaaS | MIT |
| Local-first desktop | Yes (Tauri v2 shell + React frontend + Python sidecar) | Yes (Tauri) | No (SaaS) | No (Claude Code framework) |
| Approval gate before sending | Yes, L1 default | Yes | Yes (L1 default) | Yes ("proceed?") |
| Deterministic quality gate | Yes | Yes (code-verified) | Yes | Yes |
| Tailored CV per job | Yes (LaTeX, Jake's) | Yes (PDF, no LaTeX) | Yes | Yes |
| Drafter–reviewer + ATS text check | Yes | No | — | Yes |
| Heartbeat digests (5x/day) | Yes | No | No | No |
| Editable tracker as first-class tab | Yes (20 columns) | Tracker exists | Yes | CSV tracker |
| LLM-agnostic engine | Yes | Yes | — | Claude Code required |
| Daily ceiling | 100/day (ceiling, not quota) | — | 500/mo (~16/day) | One job at a time |
| Auto-apply tiers L1/L2/L3 | Yes (L1 default) | Lab only, unsupported | Yes | Manual submit |

**Inspired by:** JustHireMe (AGPL-3.0, local-first design, deterministic gate,
explainable ranking, MCP tools), AutoApplyr (7-step loop, L1/L2/L3 autonomy,
"Never…" pledges), and ai-job-search (posting-integrity guard,
drafter–reviewer loop, ATS text-layer check, follow-up drafts). HireMeOrElse
is a clean-room re-implementation from behaviour specs and tests — no
competitor code is copied. Where JustHireMe behaviour is re-implemented
under the same AGPL-3.0 licence, attribution is kept here, not in code.

> Version note: JustHireMe's site reports v1.7.0, but the code read for
> this project was v1.4.0 — see `docs/justhireme-version-gap.md`. Do not
> quote v1.7.0 as code-verified.

**What HireMeOrElse does not do:** no LinkedIn Easy Apply or Indeed apply
automation, no CAPTCHA solving, no fingerprint evasion, no detector-score
promises. Those are the difference between a tool and a ban.

## Layout

```
hiremeorelse/   Python sidecar core (config, models, db, llm, tracker, sidecar)
discovery/      job discovery: feeds, gate, ranking, registry, scheduler
tailoring/      CV/cover-letter tailoring: templates, LaTeX/Typst compile + verify
approval/       approval queue + submission engine (L1 default; L2/L3 locked
                until Phase 3 proves Tier A — see docs/phase-3-approval.md)
mcp_server/     MCP server: 7 tools over stdio + Streamable HTTP
heartbeat/      digest scheduler (5 digests/day by default, configurable 1–5)
app/            React 19 + TypeScript + Vite + Tailwind frontend
src-tauri/      Tauri v2 shell (Rust) + keychain + sidecar launcher
landing/        landing page (hero, L1/L2/L3 cards, FAQ, pricing)
demo/           Muse Space demo (mock data only, submission disabled)
docs/           PRD-derived docs: API contract, phase notes, release notes
tests/          unittest suite (stdlib only, plus FastAPI/LanceDB extras)
SKILL.md        the HireMeOrElse skill: setup → discover → gate → rank →
                tailor → approve → submit → track → heartbeat
```

## Contributing

See `CONTRIBUTING.md`. No personal data in pull requests, ever.
