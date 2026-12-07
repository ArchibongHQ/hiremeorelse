# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — comms + deployment slice. AGPL-3.0.
"""Deployment-definition tests: the checked-in files under
deploy/heartbeat/ match what deploy/heartbeat/generate.py produces
from heartbeat.scheduler (no drift), every definition parses, the
Actions workflow is a UTC-converted scheduler (not a deploy step),
and the README states plainly that nothing is installed."""

from __future__ import annotations

import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from heartbeat import scheduler  # noqa: E402
from heartbeat.heartbeat import DEFAULT_HEARTBEAT_TIMES  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
DEPLOY_DIR = REPO_ROOT / "deploy" / "heartbeat"
CLI_PLACEHOLDER = "/path/to/checkout/heartbeat/heartbeat_cli.py"


def _read(name: str) -> str:
    return (DEPLOY_DIR / name).read_text()


class TestGeneratedFilesMatchGenerator(unittest.TestCase):
    def test_files_match_scheduler_output(self):
        times = list(DEFAULT_HEARTBEAT_TIMES)
        expected = {
            "hiremeorelse-heartbeat.crontab": scheduler.crontab(
                times, cli_path=CLI_PLACEHOLDER),
            "com.hiremeorelse.heartbeat.plist": scheduler.launchd_plist(
                times, cli_path=CLI_PLACEHOLDER),
            "hiremeorelse-heartbeat.yml": scheduler.github_actions_workflow(
                times, utc_offset_hours=1.0,
                cli_path="heartbeat/heartbeat_cli.py"),
            "space-heartbeat.md": scheduler.space_definition(
                times, cli_path=CLI_PLACEHOLDER),
        }
        for name, text in expected.items():
            with self.subTest(name=name):
                self.assertEqual(_read(name), text)

    def test_generator_is_deterministic(self):
        before = {p.name: p.read_text()
                  for p in DEPLOY_DIR.iterdir() if p.is_file()
                  and p.name != "README.md"}
        sys.path.insert(0, str(REPO_ROOT))
        import importlib
        import deploy.heartbeat.generate as gen
        importlib.reload(gen)
        gen.generate()
        after = {p.name: p.read_text()
                 for p in DEPLOY_DIR.iterdir() if p.is_file()
                 and p.name != "README.md"}
        self.assertEqual(before, after)


class TestCrontabFile(unittest.TestCase):
    def test_five_valid_cron_lines(self):
        lines = [line for line in
                 _read("hiremeorelse-heartbeat.crontab").splitlines()
                 if line and not line.startswith("#")]
        self.assertEqual(len(lines), 5)
        for line in lines:
            fields = line.split()
            self.assertEqual(fields[2:5], ["*", "*", "*"])
            minute, hour = int(fields[0]), int(fields[1])
            self.assertTrue(0 <= minute <= 59)
            self.assertTrue(0 <= hour <= 23)
            self.assertIn("heartbeat_cli.py send", line)
            self.assertIn(CLI_PLACEHOLDER, line)
        self.assertIn("0 7 * * *", _read("hiremeorelse-heartbeat.crontab"))
        self.assertIn("0 19 * * *", _read("hiremeorelse-heartbeat.crontab"))


class TestLaunchdFile(unittest.TestCase):
    def test_valid_plist_five_intervals(self):
        tree = ET.parse(DEPLOY_DIR / "com.hiremeorelse.heartbeat.plist")
        text = _read("com.hiremeorelse.heartbeat.plist")
        self.assertEqual(text.count("<key>Hour</key>"), 5)
        self.assertIn("com.hiremeorelse.heartbeat", text)
        self.assertIn(CLI_PLACEHOLDER, text)
        self.assertIn("<string>send</string>", text)
        self.assertIsNotNone(tree.getroot())


class TestActionsFile(unittest.TestCase):
    def test_wat_times_converted_to_utc(self):
        # WAT is UTC+1: 07:00 local -> 06:00 UTC, ..., 19:00 -> 18:00.
        text = _read("hiremeorelse-heartbeat.yml")
        for expected in ("'0 6 * * *'", "'0 9 * * *'", "'0 12 * * *'",
                         "'0 15 * * *'", "'0 18 * * *'"):
            self.assertIn(f"- cron: {expected}", text)
        self.assertEqual(text.count("- cron:"), 5)

    def test_workflow_is_scheduler_not_deploy(self):
        text = _read("hiremeorelse-heartbeat.yml")
        self.assertIn("workflow_dispatch", text)
        self.assertIn("HIREMEORELSE_SMTP_PASSWORD", text)
        self.assertIn("run: python3 heartbeat/heartbeat_cli.py send", text)
        # No deploy step, no Pages, no placeholder path (the runner
        # checks the repo out, so the path is relative).
        lowered = text.lower()
        self.assertNotIn("deploy", lowered)
        self.assertNotIn("pages", lowered)
        self.assertNotIn("/path/to/checkout", text)


class TestSpaceFile(unittest.TestCase):
    def test_space_contract(self):
        text = _read("space-heartbeat.md")
        cron_lines = [line for line in text.splitlines()
                      if line and not line.startswith("#")
                      and " * * *" in line]
        self.assertEqual(len(cron_lines), 5)
        self.assertIn("heartbeat_cli.py send --signal-file", text)
        self.assertIn("new_high_fit_roles", text)
        self.assertIn("top_actions", text)
        self.assertIn("watch-hook", text)
        self.assertIn(CLI_PLACEHOLDER, text)


class TestDeployReadme(unittest.TestCase):
    def test_readme_says_not_installed(self):
        text = _read("README.md")
        self.assertIn("NOT INSTALLED", text)
        self.assertIn("/path/to/checkout", text)
        self.assertIn("HIREMEORELSE_SMTP_PASSWORD", text)
        # No live credential, no real address anywhere in deploy/.
        for path in DEPLOY_DIR.iterdir():
            if path.is_file():
                body = path.read_text()
                self.assertNotIn("sk-", body)
                self.assertNotIn("effile2010", body)


if __name__ == "__main__":
    unittest.main()
