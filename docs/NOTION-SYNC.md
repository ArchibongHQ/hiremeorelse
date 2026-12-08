# Notion sync — one-way publish, tracker → Notion (PRD §10, R8)

The tracker publishes to a Notion database. One way only:
HireMeOrElse → Notion. There is no write-back, ever, and two-way
conflict resolution is deferred indefinitely (PRD R8).

## Setup (about 10 minutes, once)

1. In Notion, create an **internal integration** (Settings →
   Connections → Develop your own integrations) and copy its token.
   Give the integration access to your database (Share → invite it).
2. Create a database with these properties — exact names and types
   (the dry-run checks them and fails fast when one is wrong):

   | Property | Type |
   |---|---|
   | Company | Title |
   | Role | Rich text |
   | Status | Select |
   | Fit score | Number |
   | Priority/Flag | Rich text |
   | URL | URL |
   | Date applied | Date |
   | Next action | Rich text |
   | Key | Rich text |

   The Status select needs one option per tracker status you use
   (`Discovered`, `Submitted`, `Interview`, `Rejected`, `Offer`, …).
   The dry-run names any option that is missing.
3. Save the database ID (the 32-character ID in the database URL)
   and turn the sync on:

```bash
curl -X PATCH localhost:8765/api/v1/notion \
  -H 'Content-Type: application/json' \
  -d '{"enabled": true, "database_id": "<your-database-id>"}'
```

4. Put the token in the environment — never in a file. The desktop
   app stores it in the OS keychain and hands it to the sidecar at
   spawn; for a manual run:

```bash
export HIREMEORELSE_NOTION_TOKEN="<your-integration-token>"
```

5. Dry-run first — it checks the schema and shows the rows it would
   push, and writes nothing:

```bash
curl -X POST localhost:8765/api/v1/notion/dry-run
# or: python -m hiremeorelse.notion_sync --dry-run
```

6. Publish:

```bash
curl -X POST localhost:8765/api/v1/notion/publish
# or: python -m hiremeorelse.notion_sync --publish
```

## What syncs (metadata only)

Company, Role, Status, Fit score, Priority/Flag, URL, Date applied,
Next action — and the `Key`. Resume and cover-letter contents never
leave the machine: nothing from `materials_json` or `contacts_json`
syncs, and only the headline fit score syncs (the breakdown stays
local). Page bodies are never written at all — only properties — so
a later sync cannot overwrite a note you wrote on a Notion page.

## How upsert works

Each job maps to exactly one Notion page via a key computed from
lower-cased company + role (`acme corp|software engineer, backend`).
A re-sync finds the page by that key and updates its properties
instead of creating a duplicate. Do not edit the `Key` property by
hand — a changed key creates a second page on the next sync.

## Honest limits

- A per-row API failure is recorded in the publish report and the
  rest still sync; one bad row never blocks the batch. Re-run the
  publish to retry the failed rows.
- The Status select must contain every tracker status you use. A
  status with no matching option fails the dry-run with the missing
  options named — add them in Notion and re-run.
- The sync reads the tracker at publish time; it does not watch for
  changes. Re-publish (or schedule it) to pick up new rows.
