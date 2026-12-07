# HireMeOrElse — Phase 4: MCP Server + Heartbeat

Copyright (c) 2026 Peter Archibong (ArchibongHQ). AGPL-3.0.

MCP server over stdio and Streamable HTTP, plus the digest heartbeat
(5×/day email, configurable 1–5×), per-host scheduler definitions,
and follow-up draft logic. PRD §11 (D11, D12, R15); Plan §9.

Stdlib Python only — no pip installs, no new dependencies.

## Layout

```
mcp_server/
  mcp_server.py   stdio JSON-RPC server (python3 -m mcp_server.mcp_server)
  http_server.py  Streamable HTTP transport (python3 -m mcp_server.http_server)
  tools.py        the 7 tools + input validation + dispatcher
  store.py        read access to the P0 tracker DB + P0/P1/P2/P3 imports
heartbeat/
  heartbeat.py    digest builder + SMTP sender + Gmail API stub
  scheduler.py    cron / launchd / GitHub Actions / Space definitions
  followups.py    10-day-quiet follow-up drafts (drafts only, never sends)
  heartbeat_cli.py  CLI entry point: send one digest / list times / show schedule
tests/            stdlib unittest suite (88 tests)
```

## Protocol — pinned to 2026-07-28

- **No sessions, no `Mcp-Session-Id`, no `initialize` handshake,
  no HTTP+SSE.** A client that sends `initialize` gets JSON-RPC
  `-32601 Method not found` (with an explanation) — it is not
  honoured, and the server keeps working.
- Supported methods: `ping`, `tools/list`, `tools/call`.
- stdio: one JSON-RPC message per line on stdin, one response per
  line on stdout. Notifications (no `id`) get no response.
- HTTP: single POST endpoint (`/` or `/mcp`), one JSON-RPC object
  per request. A request carrying `Mcp-Session-Id` is rejected
  (HTTP 400). A GET — including an `Accept: text/event-stream`
  SSE handshake — is rejected (HTTP 405); no stream is ever opened.
- Errors are JSON-RPC errors, never tracebacks.

## The 7 tools

| Tool | What it does |
|---|---|
| `score_job_fit` | Score a raw JD against the user profile. Calls the real P1 ranking module; returns the explainable breakdown (role/stack/proof/seniority/logistics/semantic), caps applied, band, and `tailor`/`show` flags. |
| `evaluate_lead_quality` | Run the deterministic P1 gate: pass/fail, freshness ring, rejection reasons, ghost-job risk. No LLM call. `check_apply_url: true` live-checks the apply URL (404 / generic-redirect). |
| `extract_lead_intel` | Company, stack, seniority, red flags (P1 gate/ranking helpers, read-only). The stack is matched against the supplied profile skills only — never guessed. |
| `send_heartbeat` | Dispatch one digest email. `dry_run: true` builds it without sending. |
| `get_pending_approvals` | Applications with status `Awaiting Approval`, with fit breakdown, diff metadata, and verification status where recorded. |
| `get_tracker_summary` | Counts by status, response rate, follow-up reminders (7-day quiet). |
| `ats_fetch` | Fetch one company board from a Tier A ATS feed (Greenhouse, Lever, Ashby, Workday, SmartRecruiters, Workable, Recruitee, Personio, Breezy) via the P1 registry. Tier D sources are refused by schema and by the registry guard. |

Every tool validates its input (JSON-schema-style: types, required
fields, enums, ranges, unknown fields rejected) and returns a
structured JSON result. `tools/call` returns both `content`
(text) and `structuredContent` (the result object).

### Honesty rules

- **Empty tracker/queue → empty results.** When the database does
  not exist yet, `get_pending_approvals` returns `count: 0` and
  `get_tracker_summary` returns zero counts and a null response
  rate — nothing is invented.
- **Diff / verification metadata** in `get_pending_approvals` come
  from the tracker JSON columns *only when the P2/P3 pipeline stored
  them there*; otherwise they are `null` with `diff_available` /
  `verification_available: false` and a note saying so. The P3
  approval queue is in-memory only, so the MCP server reads the P0
  tables instead.
- **Profile:** when `score_job_fit` / `evaluate_lead_quality` /
  `extract_lead_intel` are called without a `profile`, P1 defaults
  are used and the result reports `profile_source: "defaults"`. The
  master resume text (semantic dimension) comes from the tool input
  first, then the P0 profile row, else empty (semantic backend then
  reports `"none"`).
- **Response rate** (`get_tracker_summary`): responded
  (Interview/Offer/Rejected with a `date_applied`) ÷ submitted (any
  row with a `date_applied`); `null` when nothing has been submitted.

### Assumed interfaces (recorded because no earlier phase defines them)

- Tracker database default: `~/.hiremeorelse/hiremeorelse.db`
  (P1's data dir is `~/.hiremeorelse`; P0 defines the schema but no
  default path). Override with `HIREMEORELSE_DB`.
- Phase packages are found under
  `~/workspace/scratch/hiremeorelse-build/p{0,1,2,3}-*/` by default;
  override with `HIREMEORELSE_P0_ROOT` … `HIREMEORELSE_P3_ROOT`.
  A missing phase package makes the tools that need it return a
  JSON-RPC error saying so.
- `extract_lead_intel` uses P1's internal `_matched_terms` helper
  (read-only) for skill matching — the only P1 helper with no public
  equivalent.
- P3 as found contains only `approval/approval.py` (approval cards
  + queue, no submission module yet, no persisted queue). This
  phase builds against PRD §8–§9 and the P0 tables for pending
  approvals, as the task brief allows. If P3 later persists diff /
  verification into `tracker.materials_json` /
  `tracker.assessment_json`, `get_pending_approvals` picks them up
  with no code change (it reads the `diff` and `verification` keys
  when present).

## Heartbeat — digest only

`heartbeat/heartbeat.py` builds a digest from tracker rows:
counts + top 3 actions + follow-up reminders. Never a full report.
Templated text email, ~zero token cost — **no LLM call anywhere in
the digest path**.

- New high-fit roles: found today with fit ≥ 76 (the tailor bar).
- Pending approvals: rows with status `Awaiting Approval`.
- Follow-up reminders: `Submitted` rows quiet 7+ days.
- Top 3 actions: pending approvals first, then new high-fit roles,
  then the oldest quiet follow-up.

### The 7-day vs 10-day quiet windows (spec ambiguity resolved)

PRD §11 says the heartbeat lists "7-day-quiet follow-ups"; PRD §10
says follow-up *drafts* are created on "10-day quiet". Both stand:
the digest **reminds** at 7 days, but `heartbeat/followups.py`
only **creates a draft** at 10 days. The digest never creates or
sends a follow-up itself.

### Sending

SMTP via `smtplib` in the MVP. Configuration: non-secrets in
`~/.hiremeorelse/heartbeat.json` (`to_address`, `smtp_host`, …);
**credentials from env vars only** — `HIREMEORELSE_SMTP_HOST`,
`HIREMEORELSE_SMTP_PORT`, `HIREMEORELSE_SMTP_USER`,
`HIREMEORELSE_SMTP_PASSWORD`, `HIREMEORELSE_HEARTBEAT_TO`,
`HIREMEORELSE_HEARTBEAT_FROM`. The password is never read from a
file. Every send is logged to the P0 `heartbeat_log` table when the
database exists.

```bash
export HIREMEORELSE_SMTP_HOST=smtp.example.com
export HIREMEORELSE_SMTP_USER=you@example.com
export HIREMEORELSE_SMTP_PASSWORD='...'
export HIREMEORELSE_HEARTBEAT_TO=you@example.com
python3 -m heartbeat.heartbeat_cli send          # send one digest now
python3 -m heartbeat.heartbeat_cli send --dry-run  # print it instead
python3 -m heartbeat.heartbeat_cli list-times    # configured times
```

The Gmail API send is a **stub that refuses**
(`send_via_gmail_api` raises `GmailApiNotVerified`) — the send tool
is unverified at this build (see "Still open"). Gmail MCP is not
implemented: it is still Developer Preview.

## Scheduler — MCP is the interface, not the clock

MCP is request/response only, so no scheduler lives inside the MCP
server. `heartbeat/scheduler.py` **generates the definitions** (it
does not install them or run a daemon); every definition invokes
`heartbeat_cli.py send`, which calls the same `send_heartbeat` tool
implementation the MCP server exposes — one code path, not two.

```bash
python3 -m heartbeat.heartbeat_cli show-schedule --format crontab  # default 5x
python3 -m heartbeat.heartbeat_cli show-schedule --format launchd
python3 -m heartbeat.heartbeat_cli show-schedule --format actions
python3 -m heartbeat.heartbeat_cli show-schedule --format space
```

- **Desktop cron:** 5 lines by default (`07:00 10:00 13:00 16:00
  19:00` local), configurable 1–5×. Install with `crontab <file>`.
- **macOS launchd:** plist with one `StartCalendarInterval` per
  time; install under `~/Library/LaunchAgents/`.
- **Hosted demo (GitHub Actions):** workflow with cron entries;
  Actions cron runs in UTC, so the generator takes an explicit
  `utc_offset_hours` (WAT = UTC+1 → `1.0`) and converts.
- **Space demo:** cron + watch-hook + signal-file; the CLI writes a
  JSON signal file the Space app's watch-hook reads.

## Follow-ups — drafts only, never sends

`heartbeat/followups.py`:

- **10-day quiet:** a draft is only created for a `Submitted`
  application whose last update is 10+ days ago.
- **Max 2 drafts** per application, ever; a third is refused.
- **Drafts only:** the module has no SMTP, socket, or HTTP client —
  a draft is stored as JSON in
  `~/.hiremeorelse/follow_up_drafts.json` for the user to approve.
- **Deterministic text:** fixed template filled from tracker data
  (company, title, contact 1 when recorded, date applied); no LLM.

## Transports

```bash
# stdio (local agents)
python3 -m mcp_server.mcp_server

# Streamable HTTP (remote agents) — localhost by default
python3 -m mcp_server.http_server --host 127.0.0.1 --port 8765
```

Remote binding requires an auth token: set
`HIREMEORELSE_MCP_TOKEN` and send `Authorization: Bearer <token>`.
Binding a non-loopback host without a token is refused at startup.
This is a minimal stdio-equivalent transport for remote agents, not
a production web server.

## Tests

```bash
python3 -m unittest discover -s tests -t . -v
```

88 tests, stdlib `unittest` only. Coverage: all 7 tools via stdio
(subprocess, piped stdin/stdout) and directly, input validation
errors, Streamable HTTP endpoint (local ephemeral port), digest
content (counts + top 3, no full report, no LLM call), scheduler
definitions (5× default, 1–5× configurable, correct trigger
command), follow-up rules (10-day quiet, max 2 drafts, never sends),
and the no-SSE / no-session properties (`Mcp-Session-Id` rejected,
SSE handshake rejected, `initialize` rejected). No live network and
no live SMTP in tests (fake HTTP fetcher, fake SMTP).

**Result at build: 88 tests, 88 passed, 0 failed.**

## Still open

- **Gmail API send verification at build time** (PRD §11): the
  `send_via_gmail_api` stub refuses until the Gmail API send tool is
  verified live. MVP send is SMTP.
- **Live SMTP credentials:** no real SMTP host/user/password is
  configured here — set the `HIREMEORELSE_SMTP_*` env vars on the
  host that runs the scheduler.
- **Space cron wiring:** the Space definition (cron + watch-hook +
  signal-file) is generated text; the host cron line and the Space
  app's watch-hook still need to be installed where the demo runs.
- **P3 submission module:** P3 as found has the approval queue but
  no submission engine yet; nothing in this phase depends on it.
- **Diff/verification persistence:** `get_pending_approvals`
  reports diff/verification as unavailable until the P2/P3 pipeline
  stores them in the tracker JSON columns (see "Assumed interfaces").
- **Heartbeat times source of truth:** times live in
  `heartbeat.json` / `HeartbeatConfig` (default 07:00, 10:00, 13:00,
  16:00, 19:00 local). There is no Settings-screen writer for them
  yet — that belongs to the desktop app (Phase 0 Settings).
