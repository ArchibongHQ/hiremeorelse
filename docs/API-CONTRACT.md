# API contract — React frontend ↔ Python sidecar (PRD §14 R2/R12)
<!-- Owner: Peter Archibong (ArchibongHQ). Licence: AGPL-3.0. -->
<!-- Status: implemented. `hiremeorelse.sidecar` (FastAPI, loopback-only)
<!-- implements this contract (13 tests in tests/test_sidecar.py); the
<!-- frontend in app/ is written against it and also works against the
<!-- mock adapter (VITE_HME_API=mock). -->

## 1. Transport

- Base URL: `http://127.0.0.1:8765` (loopback only — the sidecar binds
  `127.0.0.1`, never `0.0.0.0`).
- REST: `application/json`, all under `/api/v1/`.
- Live events: WebSocket `ws://127.0.0.1:8765/ws/events`. Messages are
  JSON objects `{ "type": string, "payload": object }`. Event types:
  `lead.discovered`, `lead.gated`, `application.tailored`,
  `application.awaiting_approval`, `application.submitted`,
  `heartbeat.sent`, `source.degraded`. The landing page's "watch it think"
  stream replays these shapes from mock data.
- Auth: none on loopback by default (local desktop app; the OS user
  is the trust boundary). Opt-in Bearer token: set
  `HIREMEORELSE_SIDECAR_TOKEN` (or the shared
  `HIREMEORELSE_LOCAL_TOKEN`, or `--token`) and every REST call must
  carry `Authorization: Bearer <token>` (401 otherwise, health
  included); the WebSocket accepts the same header or
  `?token=<token>` (4401 close otherwise). See SECURITY.md. The Space
  demo does not expose this API at all — it serves mock data from its
  own backend (see demo/README.md).
- Errors: `{ "error": { "code": string, "message": string } }` with the
  matching HTTP status. Validation failures are `400`; unknown ids `404`;
  budget-cap stops are `409` with code `budget_cap_exceeded`.

## 2. Types (shared with the frontend — see app/src/lib/types.ts)

```ts
type Status = "Discovered" | "Gate Passed" | "Ranked" | "Tailoring"
  | "Awaiting Approval" | "Approved" | "Submitted" | "Interview"
  | "Rejected" | "Offer" | "Withdrawn" | "Manual Submission Required";

interface FitBreakdown { role: number; stack: number; proof: number;
  seniority: number; logistics: number; semantic: number;
  penalties: { name: string; points: number }[]; }
  // Bands (PRD §6): 90-100 excellent, 76-89 strong, 60-75 plausible,
  // 40-59 weak, 0-39 wrong field. Tailor bar 76, show bar 45.

interface Lead { id: string; title: string; company: string;
  industry: string; role_family: string; location: string;
  work_mode: "onsite" | "hybrid" | "remote";
  source: string; apply_url: string; date_posted: string;
  date_found: string; fit_score: number | null;
  fit_breakdown: FitBreakdown | null;
  gate_passed: boolean | null; gate_reason: string;
  ghost_risk: "Low" | "Suspect"; salary_normalised: string | null; }

interface ApprovalCard { id: string; lead: Lead;
  diff: { added: string[]; removed: string[]; unchanged: string[] };
  cover_letter_preview: string; verification: { passed: boolean;
  reason: string | null }; cost_usd: number; diff_viewed: boolean;
  status: "pending" | "approved" | "rejected"; }
  // The sidecar returns exactly this shape (approval wiring, 7 Dec
  // 2026 — it used to return the P3 presentation shape, which the UI
  // could not render). Extras the UI ignores: `fit` (full P3
  // breakdown), `diff.moved` / `diff.modified` / `diff.counts` /
  // `diff.summary_before|after` / `diff.keyword_coverage_pct`,
  // `verification.text` / `compiled` / `compile_tool` /
  // `failed_assertions`, `fit_breakdown.caps_applied`,
  // `rejection_reason`, `decided_at`. `diff.unchanged` is always []
  // from the sidecar — the P2 diff tracks changes only; the mock
  // adapter shows sample unchanged lines. `lead.work_mode` is "" when
  // unknown; `lead.ghost_risk` falls back to "Low" (the P1 gate
  // default) when the tracker never recorded a risk.

interface TrackerRow { job_id: string; position_title: string;
  company: string; industry: string; role_family: string;
  location_work_mode: string; source: string; apply_url: string;
  date_posted: string; date_found: string; date_applied: string | null;
  follow_up_date: string | null; last_update: string;
  assessment_json: { fit_score: number | null; fit_breakdown: FitBreakdown | null;
    gate_reason: string; ghost_risk: "Low" | "Suspect";
    priority: string }; salary_normalised: string | null;
  materials_json: { resume_pdf: string | null; resume_latex: string | null;
    cover_letter: string | null };
  contacts_json: { connections: string; contact_1: string; referral: string };
  status: Status; resume_via_form: boolean; notes: string; }
  // The 20 columns are P0 db.TRACKER_COLUMNS, in this order. "Next action"
  // is auto-suggested by the client from status + dates, never stored.
```

## 3. Endpoints

| Method | Path | Purpose / backing module |
|---|---|---|
| GET | `/api/v1/health` | `{ "status": "ok", "schema_version": 2 }` |
| GET | `/api/v1/dashboard/summary` | Pending approvals, applications this week, response rate, fit-score distribution (P0 tracker + P3 queue) |
| GET | `/api/v1/tracker?status=&source=&from=&to=` | Full 20-column rows; filter by status/source/date, sort by fit/date (P0 `tracker.py`) |
| PATCH | `/api/v1/tracker/{job_id}` | Inline edit of one row (status, notes, priority, follow-up date, salary, contacts, résumé-form flag) |
| GET | `/api/v1/tracker/export?format=csv\|json` | CSV/JSON export of the filtered rows |
| GET | `/api/v1/approvals` | Pending approval cards (P3 `ApprovalQueue.pending()`) |
| GET | `/api/v1/approvals/{id}` | One card with full diff + cover letter + badge + cost |
| POST | `/api/v1/approvals/{id}/viewed` | Mark the diff viewed (P3 `mark_diff_viewed()` — batch approval requires this) |
| POST | `/api/v1/approvals/{id}/approve` | Approve → submit via P3 `SubmissionEngine` (L1) or queue for L2/L3 |
| POST | `/api/v1/approvals/{id}/reject` | `{ "reason": string }` — reject with reason |
| POST | `/api/v1/approvals/{id}/edit` | `{ "latex": string }` — edited LaTeX, re-compiled + re-verified (P2) before it can be approved |
| POST | `/api/v1/approvals/batch-approve` | `{ "ids": string[] }` — fails with `diff_not_reviewed` for any id whose diff was not viewed (P3 `approve_batch`) |
| POST | `/api/v1/approvals/enqueue` | Pipeline → queue: `{ "lead": {...}, "package": {...}, "cost_records": [...] }` enqueues a `ready_for_approval` P2 package as a card (P3 `approval.enqueue`). A package that is not ready is `400 bad_enqueue`; a duplicate card id is `409 duplicate_card`. On success the tracker row (when it exists) walks to "Awaiting Approval"; the response carries `tracker_updated` + `tracker_note`. |
| GET | `/api/v1/sources` | Adapter registry + health (P1 `Registry.health_report()`) |
| PATCH | `/api/v1/sources/{name}` | `{ "enabled": boolean }` — toggle an adapter on/off |
| GET | `/api/v1/settings` | Preferences + LLM config, keys masked (`{ "provider": "openai", "key_present": true }` — never a raw key) |
| PATCH | `/api/v1/settings` | Preferences (roles, locations, seniority, salary, daily cap ≤100, heartbeat 1–5, autonomy L1/L2/L3). L2/L3 are rejected (`409 autonomy_not_proven`) until Phase 3 Tier A proof is recorded |
| POST | `/api/v1/settings/master-resume` | Upload master resume (PDF/DOCX/text) → P2 master builder |
| GET | `/api/v1/notifications/due` | Due native-notification events (`{ "enabled": bool, "events": [...] }`). The sidecar decides what is due from live state; the React frontend delivers each event through the Tauri notification plugin and acks it. Opt-in only; empty when notifications are off, during quiet hours, or when there is nothing to report |
| POST | `/api/v1/notifications/test` | One immediate test notification (explicit user action; bypasses the master switch and quiet hours) |
| POST | `/api/v1/notifications/due/{id}/ack` | Acknowledge a delivered event (404 `not_found` when unknown) |
| GET | `/api/v1/mcp/tools` | The 7 MCP tools (P4) and their schemas, for agents driving the app |
| GET | `/api/v1/telegram/settings` | Telegram channel settings — chat ID + per-kind toggles + `linked`/`token_present` flags. Never a token value |
| PATCH | `/api/v1/telegram/settings` | Toggles + chat ID only. Any token key is `400 bad_settings` — the token is stored in the OS keychain only |
| GET | `/api/v1/telegram/chats` | Chats the linked bot has seen (from getUpdates) — the setup guide's "find your chat ID" step |
| POST | `/api/v1/telegram/link` | `{ "token", "chat_id" }` — called by the Rust backend over loopback after it stored the token in the keychain. Verifies with getMe + sends a test message; the token is held in sidecar memory only |
| POST | `/api/v1/telegram/unlink` | Clear the in-memory token + disable the channel (the keychain entry is deleted by the Rust backend) |
| POST | `/api/v1/telegram/test` | Send one test message to the linked chat |
| POST | `/api/v1/telegram/send-digest` | Build the digest from the tracker and send it to Telegram (fail-closed: a send failure is `502` and never touches the queue) |
| POST | `/api/v1/inbox/ingest` | Ingest a saved forwarded email (`{ "raw": string }`) — proposes tracker updates with citation; stores proposals only, changes nothing (`heartbeat.inbox_sync`) |
| GET | `/api/v1/inbox/proposals` | Pending inbox proposals, including the needs-review queue |
| POST | `/api/v1/inbox/proposals/{id}/approve` | Apply an approved proposal (409 `proposal_blocked` when it can only be dismissed, 409 `cannot_apply` when the move is illegal now) |
| POST | `/api/v1/inbox/proposals/{id}/reject` | Dismiss a proposal |
| GET | `/api/v1/inbox/silence` | Applications with no reply for 21+ days ("silence spotted") |
| GET | `/api/v1/notion` | Notion sync settings — enabled, database ID, `token_present`. Never a token value |
| PATCH | `/api/v1/notion` | Enabled + database ID only. Any token key is `400 bad_settings` — the token lives in the environment only |
| POST | `/api/v1/notion/dry-run` | Schema check + sync plan; writes nothing (409 `notion_not_configured` / `notion_schema` when the setup is incomplete) |
| POST | `/api/v1/notion/publish` | One-way publish of tracker metadata to Notion; per-row failures are recorded in the report, never fatal to the batch |

## 4. Sidecar entrypoint (to be built — not in P0–P4)

`hiremeorelse/sidecar.py` (FastAPI app) must: mount the P0 SQLite DB,
the P1 registry, the P2 pipeline, the P3 queue/engine and the P4 MCP
tools behind the endpoints above; bind `127.0.0.1:8765`; expose
`/ws/events`; serve no static frontend (Tauri serves the React build).
Mock mode (`HME_MOCK=1`) serves `demo/fixtures/` instead of the DB, for
the Space demo and for frontend development without a backend.
