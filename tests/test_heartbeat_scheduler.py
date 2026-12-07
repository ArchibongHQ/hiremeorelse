# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 4 MCP Server + Heartbeat. AGPL-3.0.
"""Scheduler definition tests: 5x default, 1-5x configurable,
correct trigger command, launchd intervals, Actions UTC conversion,
Space signal-file contract."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from heartbeat.heartbeat import HeartbeatError  # noqa: E402
from heartbeat import scheduler  # noqa: E402


class TestCrontab(unittest.TestCase):
    def test_default_is_five_entries(self):
        text = scheduler.crontab()
        lines = [l for l in text.splitlines()
                 if l and not l.startswith("#")]
        self.assertEqual(len(lines), 5)
        for line in lines:
            self.assertRegex(line, r"^\d+ \d+ \* \* \* .*heartbeat_cli\.py send$")

    def test_default_times(self):
        text = scheduler.crontab()
        for expected in ("0 7 * * *", "0 10 * * *", "0 13 * * *",
                         "0 16 * * *", "0 19 * * *"):
            self.assertIn(expected, text)

    def test_configurable_one_to_five(self):
        self.assertEqual(
            len([l for l in scheduler.crontab(["08:30"]).splitlines()
                 if l and not l.startswith("#")]), 1)
        self.assertIn("30 8 * * *", scheduler.crontab(["08:30"]))
        five = scheduler.crontab(["06:00", "09:00", "12:00", "15:00", "18:00"])
        self.assertEqual(
            len([l for l in five.splitlines() if l and not l.startswith("#")]), 5)

    def test_zero_or_six_rejected(self):
        with self.assertRaises(HeartbeatError):
            scheduler.crontab([])
        with self.assertRaises(HeartbeatError):
            scheduler.crontab(["07:00"] * 6)

    def test_bad_time_rejected(self):
        with self.assertRaises(HeartbeatError):
            scheduler.crontab(["7am"])
        with self.assertRaises(HeartbeatError):
            scheduler.crontab(["24:00"])

    def test_trigger_command_invokes_send_heartbeat_path(self):
        command = scheduler.trigger_command()
        self.assertIn("heartbeat_cli.py", command)
        self.assertTrue(command.endswith(" send"))


class TestLaunchd(unittest.TestCase):
    def test_five_intervals(self):
        text = scheduler.launchd_plist()
        self.assertEqual(text.count("<key>Hour</key>"), 5)
        self.assertEqual(text.count("<key>Minute</key>"), 5)
        self.assertIn("<string>com.hiremeorelse.heartbeat</string>", text)
        self.assertIn("heartbeat_cli.py", text)
        self.assertIn("<string>send</string>", text)

    def test_one_time(self):
        text = scheduler.launchd_plist(["08:30"])
        self.assertEqual(text.count("<key>Hour</key>"), 1)
        self.assertIn("<integer>8</integer>", text)
        self.assertIn("<integer>30</integer>", text)


class TestGithubActions(unittest.TestCase):
    def test_five_cron_lines_default_utc(self):
        text = scheduler.github_actions_workflow()
        self.assertEqual(text.count("- cron:"), 5)
        self.assertIn("- cron: '0 7 * * *'", text)
        self.assertIn("name: hiremeorelse-heartbeat", text)
        self.assertIn("workflow_dispatch", text)
        self.assertIn("HIREMEORELSE_SMTP_PASSWORD", text)

    def test_wat_offset_converts_to_utc(self):
        # WAT is UTC+1: 07:00 local -> 06:00 UTC.
        text = scheduler.github_actions_workflow(
            ["07:00", "19:00"], utc_offset_hours=1.0)
        self.assertIn("- cron: '0 6 * * *'", text)
        self.assertIn("- cron: '0 18 * * *'", text)
        self.assertIn("UTC+1", text)

    def test_configurable_count(self):
        text = scheduler.github_actions_workflow(["08:00"])
        self.assertEqual(text.count("- cron:"), 1)


class TestSpaceDefinition(unittest.TestCase):
    def test_space_contract(self):
        text = scheduler.space_definition()
        cron_lines = [l for l in text.splitlines()
                      if l and not l.startswith("#") and " * * *" in l]
        self.assertEqual(len(cron_lines), 5)
        self.assertIn("heartbeat_cli.py send --signal-file", text)
        self.assertIn("new_high_fit_roles", text)
        self.assertIn("top_actions", text)
        self.assertIn("watch-hook", text)

    def test_space_custom_times(self):
        text = scheduler.space_definition(["09:15"])
        self.assertIn("15 9 * * *", text)


if __name__ == "__main__":
    unittest.main()
