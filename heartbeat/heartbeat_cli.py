# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 4 MCP Server + Heartbeat. AGPL-3.0.
"""CLI entry point for the heartbeat (PRD §11, D11).

This is the command the per-host schedulers run
(:mod:`heartbeat.scheduler` generates the definitions). It calls the
same ``send_heartbeat`` tool implementation the MCP server exposes —
one code path, not two.

Usage:
    python3 heartbeat_cli.py send [--dry-run] [--signal-file PATH]
        [--via smtp|gmail-api]
    python3 heartbeat_cli.py list-times
    python3 heartbeat_cli.py show-schedule [--format crontab|launchd|actions|space]

``send`` builds the digest from the tracker and sends it via SMTP
(config from ``heartbeat.json`` + ``HIREMEORELSE_SMTP_*`` env vars).
``--dry-run`` prints the digest instead of sending. ``--signal-file``
also writes the digest summary as JSON for the Space watch-hook.
``--via gmail-api`` routes through the Gmail API instead of SMTP; it
refuses unless a live Gmail API sender is wired in (none is on this
machine — see heartbeat.send_via_gmail_api), so the flag is a
test-gated route, not a live send.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Allow running as a script from the p4-mcp tree: the parent dir holds
# the ``mcp_server`` and ``heartbeat`` packages.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from heartbeat.heartbeat import (  # noqa: E402
    DEFAULT_HEARTBEAT_TIMES,
    HeartbeatConfig,
    HeartbeatError,
    dispatch_digest,
)
from heartbeat import scheduler as scheduler_module  # noqa: E402
from mcp_server.store import Store  # noqa: E402


def _cmd_send(args: argparse.Namespace) -> int:
    try:
        config = HeartbeatConfig.from_env_and_file()
        config.validate_times()
        result = dispatch_digest(
            store=Store(), config=config, dry_run=args.dry_run,
            via="gmail_api" if args.via == "gmail-api" else "smtp",
        )
    except HeartbeatError as exc:
        print(f"heartbeat send failed: {exc}", file=sys.stderr)
        return 1
    if args.signal_file:
        signal = {
            "sent_at": result["date"],
            "kind": "digest",
            "new_high_fit_roles": result["new_high_fit_roles"],
            "pending_approvals": result["pending_approvals"],
            "quiet_follow_ups": result["quiet_follow_ups"],
            "total_tracked": result["total_tracked"],
            "top_actions": result["top_actions"],
        }
        path = Path(args.signal_file).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(signal, indent=2))
        print(f"signal file written: {path}")
    if args.dry_run:
        print(result.get("email_text", ""))
    else:
        print(
            f"digest sent to {result.get('to')}: "
            f"{result['new_high_fit_roles']} new high-fit, "
            f"{result['pending_approvals']} pending approvals, "
            f"{result['quiet_follow_ups']} quiet follow-ups "
            f"(log id {result.get('log_id')})"
        )
    return 0


def _cmd_list_times(args: argparse.Namespace) -> int:
    config = HeartbeatConfig.from_env_and_file()
    try:
        config.validate_times()
    except HeartbeatError as exc:
        print(f"invalid heartbeat times: {exc}", file=sys.stderr)
        return 1
    print(f"Heartbeat digests per day: {len(config.times_per_day)}")
    for time_text in config.times_per_day:
        print(f"  {time_text} local")
    print("Recipient:", config.to_address or "(not configured)")
    print("SMTP host:", config.smtp_host or "(not configured)")
    return 0


def _cmd_show_schedule(args: argparse.Namespace) -> int:
    times = list(DEFAULT_HEARTBEAT_TIMES)
    try:
        config = HeartbeatConfig.from_env_and_file()
        times = list(config.times_per_day)
    except HeartbeatError:
        pass
    fmt = args.format
    if fmt == "crontab":
        print(scheduler_module.crontab(times))
    elif fmt == "launchd":
        print(scheduler_module.launchd_plist(times))
    elif fmt == "actions":
        print(scheduler_module.github_actions_workflow(times))
    elif fmt == "space":
        print(scheduler_module.space_definition(times))
    else:
        print(f"unknown format {fmt!r}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="heartbeat_cli.py",
        description="HireMeOrElse heartbeat: send one digest now, or show the schedule.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    send = sub.add_parser("send", help="build and send one digest now")
    send.add_argument("--dry-run", action="store_true",
                      help="print the digest instead of sending it")
    send.add_argument("--signal-file", default=None,
                      help="also write the digest summary JSON here (Space watch-hook)")
    send.add_argument("--via", choices=("smtp", "gmail-api"), default="smtp",
                      help="send route: smtp (default, MVP) or gmail-api "
                           "(refuses unless a live Gmail API sender is wired in)")
    send.set_defaults(func=_cmd_send)

    list_times = sub.add_parser("list-times", help="list configured digest times")
    list_times.set_defaults(func=_cmd_list_times)

    show = sub.add_parser("show-schedule", help="print a scheduler definition")
    show.add_argument("--format", choices=("crontab", "launchd", "actions", "space"),
                      default="crontab")
    show.set_defaults(func=_cmd_show_schedule)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
