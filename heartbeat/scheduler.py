# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 4 MCP Server + Heartbeat. AGPL-3.0.
"""Per-host scheduler definitions (PRD §11, R15; Plan §9).

MCP is the interface, not the clock: MCP is request/response only, so
no scheduler lives inside the MCP server. The scheduler is per-host,
and this module *generates the definitions* — it does not install
them and does not run a daemon:

- **Desktop:** OS cron (Linux/macOS) crontab text, or a macOS
  launchd plist. The user installs it once; the OS calls the trigger.
- **Space demo:** cron + watch-hook + signal-file definition.
- **Hosted demo:** a GitHub Actions workflow (cron schedule).

Every definition invokes the ``send_heartbeat`` tool through the CLI
entry point :mod:`heartbeat.heartbeat_cli` (``heartbeat_cli.py send``),
which calls the same ``send_heartbeat`` tool implementation the MCP
server exposes — one code path, not two. The CLI path is used instead
of piping JSON-RPC into the stdio server because a cron line that
shells out to a one-shot CLI is auditable in one line; the stdio
server stays the interface for agents.

Times are the user's configured local times (D11: 1–5×/day, default
5×). Cron/launchd run in local time, so the generated entries use the
times as given. GitHub Actions cron runs in UTC, so the workflow
generator takes an explicit ``utc_offset_hours`` and converts — it
never silently assumes the runner's timezone.
"""

from __future__ import annotations

import re
from pathlib import Path

from heartbeat.heartbeat import (
    DEFAULT_HEARTBEAT_TIMES,
    HEARTBEAT_MAX_PER_DAY,
    HEARTBEAT_MIN_PER_DAY,
    HeartbeatError,
)

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

# Resolved at generation time from this file's location, so the
# generated trigger works wherever the staging tree is checked out.
# At repository assembly this becomes the installed package path.
_CLI_PATH = Path(__file__).resolve().parent / "heartbeat_cli.py"


def trigger_command(cli_path: str | Path | None = None,
                    python: str = "python3") -> str:
    """The command every scheduler definition runs: one digest now.

    ``heartbeat_cli.py send`` calls the same ``send_heartbeat`` tool
    implementation the MCP server exposes.
    """
    path = Path(cli_path) if cli_path else _CLI_PATH
    return f"{python} {path} send"


def validate_times(times: list[str]) -> list[str]:
    """Validate 1–5 HH:MM times (D11). Returns the list unchanged."""
    if not HEARTBEAT_MIN_PER_DAY <= len(times) <= HEARTBEAT_MAX_PER_DAY:
        raise HeartbeatError(
            f"heartbeat times per day must be {HEARTBEAT_MIN_PER_DAY}-"
            f"{HEARTBEAT_MAX_PER_DAY}, got {len(times)}"
        )
    for time_text in times:
        if not _TIME_RE.match(time_text):
            raise HeartbeatError(f"bad heartbeat time {time_text!r}; use HH:MM")
    return list(times)


def _split(time_text: str) -> tuple[int, int]:
    hour, minute = time_text.split(":")
    return int(hour), int(minute)


# --- desktop: cron ----------------------------------------------------------

def crontab(times: list[str] | None = None,
            cli_path: str | Path | None = None,
            python: str = "python3") -> str:
    """Crontab text: one line per configured time (default 5×).

    Install with ``crontab -e`` (or ``crontab <file>``). Cron runs in
    local time, so the times are used as given.
    """
    times = validate_times(list(times) if times is not None else list(DEFAULT_HEARTBEAT_TIMES))
    command = trigger_command(cli_path, python)
    lines = [
        "# HireMeOrElse heartbeat — digest email, 1-5x/day (PRD §11, D11).",
        "# Install: crontab <this file>. Each line sends one digest.",
    ]
    for time_text in times:
        hour, minute = _split(time_text)
        lines.append(f"{minute} {hour} * * * {command}")
    return "\n".join(lines) + "\n"


# --- desktop (macOS): launchd ------------------------------------------------

def launchd_plist(times: list[str] | None = None,
                  cli_path: str | Path | None = None,
                  python: str = "python3",
                  label: str = "com.hiremeorelse.heartbeat") -> str:
    """macOS launchd plist text with one StartCalendarInterval per time.

    Install: copy to ``~/Library/LaunchAgents/<label>.plist`` then
    ``launchctl load ~/Library/LaunchAgents/<label>.plist``.
    """
    times = validate_times(list(times) if times is not None else list(DEFAULT_HEARTBEAT_TIMES))
    intervals = []
    for time_text in times:
        hour, minute = _split(time_text)
        intervals.append(
            "\t\t<dict>\n"
            f"\t\t\t<key>Hour</key>\n\t\t\t<integer>{hour}</integer>\n"
            f"\t\t\t<key>Minute</key>\n\t\t\t<integer>{minute}</integer>\n"
            "\t\t</dict>"
        )
    intervals_text = "\n".join(intervals)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<!-- HireMeOrElse heartbeat — digest email, 1-5x/day (PRD §11, D11). -->
<!-- Install: ~/Library/LaunchAgents/{label}.plist, then launchctl load it. -->
<plist version="1.0">
<dict>
\t<key>Label</key>
\t<string>{label}</string>
\t<key>ProgramArguments</key>
\t<array>
\t\t<string>{python}</string>
\t\t<string>{cli_path or _CLI_PATH}</string>
\t\t<string>send</string>
\t</array>
\t<key>StartCalendarInterval</key>
\t<array>
{intervals_text}
\t</array>
\t<key>StandardOutPath</key>
\t<string>/tmp/hiremeorelse-heartbeat.log</string>
\t<key>StandardErrorPath</key>
\t<string>/tmp/hiremeorelse-heartbeat.log</string>
</dict>
</plist>
"""


# --- hosted demo: GitHub Actions ---------------------------------------------

def github_actions_workflow(times: list[str] | None = None,
                            utc_offset_hours: float = 0.0,
                            cli_path: str | Path | None = None,
                            python: str = "python3") -> str:
    """GitHub Actions workflow text (hosted demo).

    Actions cron runs in UTC. ``utc_offset_hours`` converts the user's
    local times to UTC (e.g. WAT = UTC+1 → pass 1.0). The conversion
    is explicit in the generated file's header comment; when the
    offset is 0 the times are used as given and the comment says so.
    """
    times = validate_times(list(times) if times is not None else list(DEFAULT_HEARTBEAT_TIMES))
    command = trigger_command(cli_path, python)
    offset = float(utc_offset_hours)
    cron_lines = []
    for time_text in times:
        hour, minute = _split(time_text)
        utc_hour = (hour - int(offset)) % 24
        # Fractional offsets shift the minute as well.
        utc_minute = (minute - int(round((offset - int(offset)) * 60))) % 60
        cron_lines.append(f"    - cron: '{utc_minute} {utc_hour} * * *'")
    cron_text = "\n".join(cron_lines)
    note = (
        f"User local times {', '.join(times)} converted to UTC with "
        f"offset UTC{offset:+g}."
        if offset else
        f"Times {', '.join(times)} used as UTC (offset 0 — set "
        "utc_offset_hours when generating for a non-UTC user)."
    )
    return f"""# HireMeOrElse heartbeat — digest email (PRD §11, D11).
# Hosted-demo scheduler: GitHub Actions cron. {note}
# NOTE: the hosted demo runs on mock data and never sends real email
# unless HIREMEORELSE_SMTP_* secrets are configured in the repo.
name: hiremeorelse-heartbeat

on:
  schedule:
{cron_text}
  workflow_dispatch:

jobs:
  heartbeat:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Send heartbeat digest
        env:
          HIREMEORELSE_SMTP_HOST: ${{{{ secrets.HIREMEORELSE_SMTP_HOST }}}}
          HIREMEORELSE_SMTP_USER: ${{{{ secrets.HIREMEORELSE_SMTP_USER }}}}
          HIREMEORELSE_SMTP_PASSWORD: ${{{{ secrets.HIREMEORELSE_SMTP_PASSWORD }}}}
          HIREMEORELSE_HEARTBEAT_TO: ${{{{ secrets.HIREMEORELSE_HEARTBEAT_TO }}}}
        run: {command}
"""


# --- Space demo: cron + watch-hook + signal-file -----------------------------

def space_definition(times: list[str] | None = None,
                     cli_path: str | Path | None = None,
                     python: str = "python3",
                     signal_file: str = "~/.hiremeorelse/heartbeat.signal") -> str:
    """Space demo definition: cron + watch-hook + signal-file.

    On Muse Space there is no Actions runner and no persistent
    daemon of ours, so the heartbeat is: a host cron line runs the
    CLI, which writes a JSON signal file; a watch-hook in the Space
    app watches that file and surfaces the digest in the UI. The
    signal file is the contract between the two halves — its schema
    is documented in the generated text.
    """
    times = validate_times(list(times) if times is not None else list(DEFAULT_HEARTBEAT_TIMES))
    command = trigger_command(cli_path, python)
    cron_lines = []
    for time_text in times:
        hour, minute = _split(time_text)
        cron_lines.append(f"{minute} {hour} * * * {command} --signal-file {signal_file}")
    cron_text = "\n".join(cron_lines)
    return f"""# HireMeOrElse heartbeat — Space demo (PRD §11, R15).
# Cron + watch-hook + signal-file. The cron line sends one digest per
# configured time; the CLI writes a signal file; the Space app's
# watch-hook reads the file and shows the digest in the UI.
#
# 1. Cron (host running the Space container):
{cron_text}
#
# 2. Signal file (written by `heartbeat_cli.py send --signal-file <path>`):
#    {signal_file}
#    Schema: {{"sent_at": "<ISO datetime UTC>", "kind": "digest",
#              "new_high_fit_roles": n, "pending_approvals": n,
#              "quiet_follow_ups": n, "total_tracked": n,
#              "top_actions": ["...", "...", "..."]}}
#    The file is overwritten on every send (latest digest wins).
#
# 3. Watch-hook (Space app): watch the signal file's mtime; on change,
#    read it and render the counts + top 3 actions in the dashboard.
#    The Space demo uses mock data and submission is disabled, so the
#    digest there is a demo digest unless real SMTP is configured.
"""
