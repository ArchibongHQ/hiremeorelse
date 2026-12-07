# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — WhatsApp channel. AGPL-3.0.

# WhatsApp delivery channel (Cloud API)

WhatsApp is the fourth delivery channel, alongside email (heartbeat),
native desktop notifications, and Telegram. Each channel is an
independent opt-in: turning one on never turns on another.

## What it does

Sends the same digest + reminder content as the other channels —
approvals waiting (with count), digest ready, submission result, new
matching role — to the user's own WhatsApp number, through Meta's
official WhatsApp Business Cloud API. Content is counts, role
titles, and short summaries only — never a full report, never CV
text, never a secret.

## The one rule that shapes the whole channel

Meta only allows **free-form messages inside the 24-hour customer
service window**, which opens when the user messages the business.
Meta's own pricing docs: "Non-template messages can only be sent in
an open 24-hour customer service window... non-template messages
cannot be used to reach out to users." Digests are sent on a
schedule, not as replies, so they **must be approved templates**.

This desktop app has no inbound webhook (no public HTTPS endpoint),
so the sidecar can **never know whether a window is open**. The
channel therefore sends **templates only**. There is no free-form
send function in `channels/whatsapp.py` — that is deliberate, not
missing. If you are reading this because you want free-form sends:
the app would need a public webhook to receive the user's replies
and track the window, which a local-first desktop app does not have.

## What the user must do (Meta setup)

The code works; Meta's setup is the user's step. The in-app "?"
guide in Settings walks through it, and `setup_state()` reports
what is still missing. Short version:

1. Meta Business portfolio at business.facebook.com (free).
2. Meta app (type: Business) at developers.facebook.com with the
   WhatsApp product. Meta provisions a free test phone number.
3. Copy the Phone Number ID (numeric ID, NOT the phone number) and
   the Messaging account ID from WhatsApp > API Setup.
4. Temporary dashboard token (expires < 24h, testing only) →
   permanent System User token (Business Settings > System users,
   permissions `whatsapp_business_messaging`,
   `whatsapp_business_management`, `business_management`).
5. Add your own number as the recipient (international format,
   E.164). The test number can only message verified numbers.
6. Tap Link, then Send test message — the pre-approved `hello_world`
   template arrives, no template of your own needed yet.
7. Create a Utility template called `hiremeorelse_digest` with one
   body variable (`{{1}}`) and wait for Meta's approval (up to 24h).
   Until it is approved, digests refuse to send and say so.

Business verification is NOT required to start: a new portfolio can
reach 250 unique users a day with templates. You are messaging one
person (yourself), so the cap never bites here.

## Costs (Meta's rate card, effective 1 Oct 2026)

- Per **delivered** message, by category and recipient country.
  Utility to a Nigerian number: **$0.0067** — about $1 a month at
  5 digests a day.
- First 1,000 **service** messages a month per number are free.
  Service messages are replies inside the window; digests are
  template messages, so they are charged from the first one.
- Rates change only on quarter days (1 Jan / 1 Apr / 1 Jul / 1 Oct).
  Check Meta's rate card before quoting a cost.

## Limits enforced in code

- One send a minute, at most 20 an hour (in-process guard; the real
  schedule is 1–5 a day, so it never bites legitimate use).
- One attempt per send — no retry loop. A failure is logged with
  Meta's error code and message; the next scheduled digest is the
  retry.
- Template body parameter cut to 1,000 characters with an ellipsis.
- Recipient must be E.164 (digits, optional leading `+`, no leading
  0, no spaces/dashes). Phone Number ID must be digits only.
- Never use unofficial WhatsApp libraries or phone automation:
  they violate WhatsApp's terms and can get the number banned.

## Secrets

- Access token: environment variable `HIREMEORELSE_WHATSAPP_TOKEN`
  only, in the Python side. The desktop shell stores the token the
  user types in Settings in the Rust keychain (provider `whatsapp`)
  and hands it to the sidecar child through its environment at spawn
  (`src-tauri/src/sidecar.rs`). Never in a file, never in a log,
  never in chat. `whatsapp.json` holds non-secrets only and is
  asserted token-free in tests. The sidecar reads the token when the
  app starts, so after saving a token in Settings the app must be
  restarted before Link works — the UI says so after saving.
- Phone Number ID and recipient are settings, not secrets.

## Wiring

- Python: `channels/whatsapp.py` (stdlib only, urllib). Transport
  is injectable (`fn(url, payload, headers) -> (status, body)`) so
  tests use a fake; production posts to
  `POST https://graph.facebook.com/v27.0/{phone_number_id}/messages`.
- Sidecar: `GET`/`PATCH /api/v1/channels/whatsapp`,
  `POST /api/v1/channels/whatsapp/test` (hello_world),
  `POST /api/v1/channels/whatsapp/send-digest`. No endpoint ever
  returns the token — only `token_present`.
- CLI: `python3 heartbeat/heartbeat_cli.py whatsapp status [--guide]`
  and `whatsapp send [--dry-run]`. The scheduled path is the same
  heartbeat times as email; the cron line calls `whatsapp send`.
- Frontend: Settings > WhatsApp — enable toggle, token field
  (keychain via the Tauri `keychain_set` command), Phone Number ID,
  recipient, template name, per-type toggles, Link / Send test
  digest buttons, and the "?" guide (text served by the backend, so
  there is one source of truth).
- Rust: `keychain.rs` lists `whatsapp` as a provider;
  `sidecar.rs` injects `HIREMEORELSE_WHATSAPP_TOKEN` from the
  keychain into the sidecar child's environment at spawn.

## Research sources (verified 7 Dec 2026)

- Meta, Pricing on the WhatsApp Business Platform (updated
  30 Sep 2026): per-message pricing since 1 Jul 2025, templates any
  time, non-template only in the 24-hour window, 1,000 free service
  messages/month. https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing
- Meta, WhatsApp Cloud API Get Started (via secondary guides
  cross-checked against it): test number, temporary vs System User
  token, hello_world template, 24-hour window.
- 360dialog, How to Start With the WhatsApp Business API:
  1,000 free service messages/month, 250 users/day for new
  portfolios, template approval up to 24h.
  https://360dialog.com/blog/whatsapp-api-getting-started/
- Independent rate-card reproductions (Oct 2026 card): Nigeria
  utility $0.0067, marketing $0.0516 per delivered message.
  https://blog.getmanifest.ai/whatsapp-business-api-pricing-2026/
- On-Premises API retirement (23 Oct 2025) and the Cloud API as the
  only supported route: multiple independent guides, cross-checked.
