# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — comms + deployment slice. AGPL-3.0.
"""Regenerate the heartbeat scheduler installation definitions.

Reads :mod:`heartbeat.scheduler` (the single source of truth — the
same generators the CLI's ``show-schedule`` prints) and writes the
ready-to-install files under ``deploy/heartbeat/``:

- ``hiremeorelse-heartbeat.crontab`` — desktop Linux/macOS cron
- ``com.hiremeorelse.heartbeat.plist`` — desktop macOS launchd
- ``hiremeorelse-heartbeat.yml`` — hosted-demo GitHub Actions
  workflow (copy into ``.github/workflows/`` when the maintainer
  chooses; it is NOT installed by being here)
- ``space-heartbeat.md`` — Space demo cron + watch-hook + signal-file

Times are the default 5×/day local times (07:00, 10:00, 13:00, 16:00,
19:00). The Actions workflow converts them to UTC with offset +1
(WAT = UTC+1). The trigger path is the placeholder
``/path/to/checkout/heartbeat/heartbeat_cli.py`` — substitute the real
checkout path at install time (see deploy/heartbeat/README.md).

GENERATED, NOT INSTALLED: running this script installs nothing. It
only writes files. Installation is a maintainer step, per host.

Usage: ``python3 deploy/heartbeat/generate.py``
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from heartbeat import scheduler  # noqa: E402
from heartbeat.heartbeat import DEFAULT_HEARTBEAT_TIMES  # noqa: E402

OUT_DIR = REPO_ROOT / "deploy" / "heartbeat"
# Placeholder path: the maintainer substitutes their checkout path.
# Deliberately written as a plain path (no angle brackets) so the
# launchd plist stays valid XML as generated.
CLI_PATH = "/path/to/checkout/heartbeat/heartbeat_cli.py"
# Peter's timezone is WAT (Africa/Lagos, UTC+1) — Actions cron runs
# in UTC, so the workflow converts local times with offset +1.
WAT_UTC_OFFSET_HOURS = 1.0


def generate() -> dict[str, Path]:
    """Write all four definitions. Returns {name: path}."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    times = list(DEFAULT_HEARTBEAT_TIMES)
    written = {
        "hiremeorelse-heartbeat.crontab": scheduler.crontab(
            times, cli_path=CLI_PATH),
        "com.hiremeorelse.heartbeat.plist": scheduler.launchd_plist(
            times, cli_path=CLI_PATH),
        # Actions runs inside the checked-out repo, so the trigger
        # path there is relative — no <checkout> placeholder.
        "hiremeorelse-heartbeat.yml": scheduler.github_actions_workflow(
            times, utc_offset_hours=WAT_UTC_OFFSET_HOURS,
            cli_path="heartbeat/heartbeat_cli.py"),
        "space-heartbeat.md": scheduler.space_definition(
            times, cli_path=CLI_PATH),
    }
    paths = {}
    for name, text in written.items():
        path = OUT_DIR / name
        path.write_text(text)
        paths[name] = path
    return paths


def main() -> int:
    for name, path in generate().items():
        print(f"wrote {path}")
    print("Generated, NOT installed — see deploy/heartbeat/README.md.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
