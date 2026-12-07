# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 4 MCP Server + Heartbeat. AGPL-3.0.
"""heartbeat_cli tests: send --dry-run, list-times, show-schedule.

The CLI is the trigger every scheduler definition runs, so its
commands must work without a live SMTP server (dry-run) and must
fail cleanly (exit 1) when a real send is misconfigured.
"""

from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers_p4 import make_store, seed_tracker  # noqa: E402
from heartbeat.heartbeat_cli import main  # noqa: E402


def run_cli(argv, env=None):
    old_env = dict(os.environ)
    if env is not None:
        os.environ.clear()
        os.environ.update(env)
    try:
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = main(argv)
        return code, buffer.getvalue()
    finally:
        os.environ.clear()
        os.environ.update(old_env)


class TestHeartbeatCli(unittest.TestCase):
    def test_send_dry_run_prints_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = make_store(Path(tmp), seed=lambda c: seed_tracker(
                c, "lead-1", "Python Developer", "Acme",
                status="Awaiting Approval")).path()
            code, out = run_cli(
                ["send", "--dry-run"],
                env={"HIREMEORELSE_DB": str(db_path),
                     "PATH": os.environ.get("PATH", "")},
            )
            self.assertEqual(code, 0)
            self.assertIn("HireMeOrElse digest", out)
            self.assertIn("Pending approvals: 1", out)

    def test_send_without_config_fails_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = make_store(Path(tmp)).path()
            code, out = run_cli(
                ["send"],
                env={"HIREMEORELSE_DB": str(db_path),
                     "PATH": os.environ.get("PATH", "")},
            )
            self.assertEqual(code, 1)

    def test_list_times_default_five(self):
        code, out = run_cli(["list-times"], env={"PATH": os.environ.get("PATH", "")})
        self.assertEqual(code, 0)
        self.assertIn("Heartbeat digests per day: 5", out)
        for time_text in ("07:00", "10:00", "13:00", "16:00", "19:00"):
            self.assertIn(time_text, out)

    def test_show_schedule_formats(self):
        for fmt, marker in (
            ("crontab", "heartbeat_cli.py send"),
            ("launchd", "StartCalendarInterval"),
            ("actions", "hiremeorelse-heartbeat"),
            ("space", "signal-file"),
        ):
            code, out = run_cli(
                ["show-schedule", "--format", fmt],
                env={"PATH": os.environ.get("PATH", "")},
            )
            self.assertEqual(code, 0, fmt)
            self.assertIn(marker, out, fmt)


if __name__ == "__main__":
    unittest.main()
