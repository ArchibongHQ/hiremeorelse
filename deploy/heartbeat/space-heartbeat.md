# HireMeOrElse heartbeat — Space demo (PRD §11, R15).
# Cron + watch-hook + signal-file. The cron line sends one digest per
# configured time; the CLI writes a signal file; the Space app's
# watch-hook reads the file and shows the digest in the UI.
#
# 1. Cron (host running the Space container):
0 7 * * * python3 /path/to/checkout/heartbeat/heartbeat_cli.py send --signal-file ~/.hiremeorelse/heartbeat.signal
0 10 * * * python3 /path/to/checkout/heartbeat/heartbeat_cli.py send --signal-file ~/.hiremeorelse/heartbeat.signal
0 13 * * * python3 /path/to/checkout/heartbeat/heartbeat_cli.py send --signal-file ~/.hiremeorelse/heartbeat.signal
0 16 * * * python3 /path/to/checkout/heartbeat/heartbeat_cli.py send --signal-file ~/.hiremeorelse/heartbeat.signal
0 19 * * * python3 /path/to/checkout/heartbeat/heartbeat_cli.py send --signal-file ~/.hiremeorelse/heartbeat.signal
#
# 2. Signal file (written by `heartbeat_cli.py send --signal-file <path>`):
#    ~/.hiremeorelse/heartbeat.signal
#    Schema: {"sent_at": "<ISO datetime UTC>", "kind": "digest",
#              "new_high_fit_roles": n, "pending_approvals": n,
#              "quiet_follow_ups": n, "total_tracked": n,
#              "top_actions": ["...", "...", "..."]}
#    The file is overwritten on every send (latest digest wins).
#
# 3. Watch-hook (Space app): watch the signal file's mtime; on change,
#    read it and render the counts + top 3 actions in the dashboard.
#    The Space demo uses mock data and submission is disabled, so the
#    digest there is a demo digest unless real SMTP is configured.
