# Inbox sync — status updates from forwarded emails (PRD §10)

The tracker proposes status updates from employer emails. The pattern
is the forwarded-email tracker: the app **never reads the inbox**. The
user forwards only the job emails they choose, saves one, and ingests
it. No Gmail password, no OAuth read access, no inbox connection.

## Setup (about 5 minutes, once)

1. In Gmail, create a filter for job emails — for example, from
   addresses containing `greenhouse.io`, `lever.co`, `ashbyhq.com`,
   or your own list of employer domains — and set it to forward
   matching mail to your own address (or to a label you check).
2. When a job email arrives, save it as a file (`.eml`, or copy the
   text into a `.txt` file). Only the emails you save are ever read.
3. Ingest it:

```bash
python -m heartbeat.inbox_sync ingest ~/Downloads/interview-invite.eml
```

or via the sidecar:

```bash
curl -X POST localhost:8765/api/v1/inbox/ingest \
  -H 'Content-Type: application/json' \
  -d "{\"raw\": \"$(python -c 'import json,sys; print(json.dumps(open(sys.argv[1]).read()))' ~/Downloads/interview-invite.eml)\"}"
```

## What happens

Ingest only **proposes**. Each proposal carries its citation — sender,
subject, snippet — and waits in the queue:

- `python -m heartbeat.inbox_sync list` — pending proposals,
  including the needs-review queue.
- `python -m heartbeat.inbox_sync approve <id> ...` — apply the
  approved batch. This is the approval the PRD requires: nothing
  changes until you approve it.
- `python -m heartbeat.inbox_sync reject <id> ...` — dismiss proposals.
- `python -m heartbeat.inbox_sync silence` — applications with no
  reply for 21+ days ("silence spotted"), so you can follow up or
  move on. It is a flag, not a draft.

The same four actions are sidecar endpoints: `POST /api/v1/inbox/ingest`,
`GET /api/v1/inbox/proposals`, `POST /api/v1/inbox/proposals/{id}/approve`,
`POST /api/v1/inbox/proposals/{id}/reject`, `GET /api/v1/inbox/silence`.

## Rules (kept from the pattern)

- **An email never moves an application backwards.** A late
  confirmation cannot pull an Interview back to Submitted. Only the
  tracker transition table allows a move.
- **Nothing overrides an accepted offer** — with one exception: a
  rejection can arrive at any stage, including after an offer, so
  Offer → Rejected is the single allowed override.
- **Unsure emails wait.** An email the reader cannot classify, one
  that matches no tracker row (or two rows equally), or one asking
  for a forbidden move waits in the needs-review queue. A proposal
  that asks for a forbidden move, or has no row to apply to, is
  marked blocked and can only be dismissed — never applied. A
  low-confidence proposal (for example an interview invite with no
  readable date) waits for your confirmation, then applies.
- **Interview dates:** when an invitation includes a parseable date
  and time, the approved update stores it in the tracker's
  `assessment_json` as `interview_at`. When no date parses, the
  proposal carries none — no date is ever guessed.
- **Only sender, subject, snippet and meaning are kept.** The full
  message body is read once to classify it and is not stored.

## Honest limits

- Matching is by company and role words in the sender, subject and
  body. An email from an ATS domain (`greenhouse.io`) that never
  names the employer will not match — it waits in the review queue.
- Classification is keyword-based, not a language model. A
  creatively worded rejection ("we've decided to go in a different
  direction") classifies as "other" and waits for you.
- The tracker has no interview-date column; the date lives in
  `assessment_json.interview_at` until the frontend surfaces it.
