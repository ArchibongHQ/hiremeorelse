# Heartbeat scheduler — installation definitions

<!-- Owner: Peter Archibong (ArchibongHQ). Licence: AGPL-3.0. -->

## Status: GENERATED, NOT INSTALLED

These files were generated from `heartbeat/scheduler.py` (the single
source of truth) by `deploy/heartbeat/generate.py` on 7 Dec 2026.
**Nothing here is installed anywhere.** No cron line, launchd job,
GitHub Actions workflow, or Space hook is live. Installation is a
maintainer step, per host, below. Re-running the generator rewrites
these files; the test suite (`tests/test_deploy_heartbeat.py`)
fails if a checked-in file drifts from what the generator produces.

Default schedule: 5 digests/day at **07:00, 10:00, 13:00, 16:00,
19:00 local time** (PRD §11, D11; 1–5× configurable). Times are
Peter's local times (WAT, Africa/Lagos, UTC+1).

## Files

| File | Host | What it is |
|---|---|---|
| `hiremeorelse-heartbeat.crontab` | Desktop Linux / macOS | 5 cron lines, one per digest time |
| `com.hiremeorelse.heartbeat.plist` | Desktop macOS | launchd plist, 5 `StartCalendarInterval` entries |
| `hiremeorelse-heartbeat.yml` | Hosted demo | GitHub Actions workflow (cron in UTC: 06:00, 09:00, 12:00, 15:00, 18:00) |
| `space-heartbeat.md` | Space demo | Cron + watch-hook + signal-file definition |
| `generate.py` | — | The generator (stdlib only) |

## Before installing anything

1. **Substitute the checkout path.** The desktop and Space files
   invoke `python3 /path/to/checkout/heartbeat/heartbeat_cli.py send`.
   Replace `/path/to/checkout` with the absolute path of the
   HireMeOrElse checkout on that machine (e.g.
   `/home/peter/hiremeorelse`).
   The Actions workflow already uses a path relative to the repo
   root, so it needs no substitution.
2. **Configure the recipient and SMTP.** Copy
   `config/heartbeat.example.json` to `~/.hiremeorelse/heartbeat.json`
   and set `to_address` (the mailbox that receives the digests).
   The SMTP host defaults to `smtp.gmail.com:587` (STARTTLS); set
   the credentials **in the environment only**, never in a file:
   `HIREMEORELSE_SMTP_USER`, `HIREMEORELSE_SMTP_PASSWORD`
   (an app password for Gmail, not the account password), plus
   `HIREMEORELSE_HEARTBEAT_TO` / `HIREMEORELSE_HEARTBEAT_FROM`
   if they differ from the file. Test first:
   `python3 heartbeat/heartbeat_cli.py send --dry-run`
   prints the digest without sending anything.
3. **Check the digest times.** `python3 heartbeat/heartbeat_cli.py
   list-times` prints the configured times and recipient.

## Install per host

**Desktop cron (Linux/macOS):**
```bash
crontab deploy/heartbeat/hiremeorelse-heartbeat.crontab
crontab -l   # verify the 5 lines are present
```

**Desktop launchd (macOS only):**
```bash
cp deploy/heartbeat/com.hiremeorelse.heartbeat.plist \
   ~/Library/LaunchAgents/com.hiremeorelse.heartbeat.plist
launchctl load ~/Library/LaunchAgents/com.hiremeorelse.heartbeat.plist
```

**Hosted demo (GitHub Actions):** copy
`deploy/heartbeat/hiremeorelse-heartbeat.yml` to
`.github/workflows/hiremeorelse-heartbeat.yml` and set the repo
secrets `HIREMEORELSE_SMTP_HOST`, `HIREMEORELSE_SMTP_USER`,
`HIREMEORELSE_SMTP_PASSWORD`, `HIREMEORELSE_HEARTBEAT_TO`.
Note the demo runs on mock data: the digest it sends is a demo
digest unless real SMTP is configured. This workflow is a
*scheduler*, not a deploy step — GitHub holds code only, and this
file deploys nothing.

**Space demo:** follow `space-heartbeat.md` — install the cron
lines on the host running the Space container (with
`--signal-file`), and wire the Space app's watch-hook to the
signal file (`~/.hiremeorelse/heartbeat.signal`, schema in the
file). The Space demo uses mock data and submission is disabled,
so its digest is a demo digest.

## Verify after install

```bash
python3 heartbeat/heartbeat_cli.py send --dry-run   # digest builds
grep -c . ~/.hiremeorelse/heartbeat.signal 2>/dev/null  # Space: signal file appears after a send
```

A real send is logged to `heartbeat_log` in the tracker database
when one exists.
