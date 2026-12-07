# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 4 MCP Server + Heartbeat. AGPL-3.0.
"""Heartbeat tests: digest content (counts + top 3, never a full
report), no LLM in the digest path, SMTP send via a fake, config
validation, and the Gmail API stub refusal."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers_p4 import FakeSMTP, iso, make_store, seed_tracker  # noqa: E402
from heartbeat.heartbeat import (  # noqa: E402
    GmailApiNotVerified,
    HeartbeatConfig,
    HeartbeatError,
    build_digest,
    dispatch_digest,
    send_via_gmail_api,
)


def seed_many_pending(conn):
    for i in range(10):
        seed_tracker(conn, f"lead-{i}", f"Role {i}", f"Company {i}",
                     status="Awaiting Approval", date_found=iso(1),
                     fit_total=80.0)
    for i in range(4):
        seed_tracker(conn, f"high-{i}", f"Fresh Role {i}", f"FreshCo {i}",
                     status="Ranked", date_found=iso(0), fit_total=90.0)
    seed_tracker(conn, "quiet-1", "Old Role", "QuietCorp",
                 status="Submitted", date_applied=iso(9),
                 last_update=iso(9))


class TestDigestContent(unittest.TestCase):
    def test_counts_plus_top3_never_full_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = make_store(Path(tmp), seed=seed_many_pending)
            digest = build_digest(store.tracker_rows())
            self.assertEqual(digest.pending_approvals, 10)
            self.assertEqual(digest.new_high_fit_roles, 4)
            self.assertEqual(digest.quiet_follow_ups, 1)
            self.assertEqual(digest.total_tracked, 15)
            # At most 3 actions.
            self.assertLessEqual(len(digest.top_actions), 3)
            # The digest text lists counts, not all 10 pending companies.
            text = digest.to_text()
            self.assertIn("Pending approvals: 10", text)
            self.assertNotIn("Company 7", text)
            self.assertNotIn("Company 9", text)
            # High-fit items are capped at 3 in the digest.
            self.assertLessEqual(len(digest.high_fit_items), 3)
            # Quiet items are reminders only.
            self.assertEqual(digest.quiet_items[0]["company"], "QuietCorp")

    def test_empty_tracker_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = make_store(Path(tmp))
            digest = build_digest(store.tracker_rows())
            self.assertEqual(digest.pending_approvals, 0)
            self.assertEqual(digest.new_high_fit_roles, 0)
            self.assertEqual(digest.total_tracked, 0)
            self.assertEqual(digest.top_actions, [])
            self.assertIn("Nothing needs your attention", digest.to_text())

    def test_seven_day_quiet_window(self):
        # 6 days quiet: not a reminder. 7 days: reminder.
        rows_6 = [{"job_id": "a", "position_title": "R", "company": "C",
                   "status": "Submitted", "date_applied": iso(6),
                   "last_update": iso(6)}]
        rows_7 = [{"job_id": "a", "position_title": "R", "company": "C",
                   "status": "Submitted", "date_applied": iso(7),
                   "last_update": iso(7)}]
        self.assertEqual(build_digest(rows_6).quiet_follow_ups, 0)
        self.assertEqual(build_digest(rows_7).quiet_follow_ups, 1)

    def test_new_high_fit_only_today_and_above_bar(self):
        rows = [
            {"job_id": "a", "position_title": "R", "company": "C",
             "status": "Ranked", "date_found": iso(0),
             "assessment_json": '{"fit": {"total": 90}}'},
            {"job_id": "b", "position_title": "R", "company": "C",
             "status": "Ranked", "date_found": iso(0),
             "assessment_json": '{"fit": {"total": 60}}'},
            {"job_id": "c", "position_title": "R", "company": "C",
             "status": "Ranked", "date_found": iso(1),
             "assessment_json": '{"fit": {"total": 95}}'},
        ]
        digest = build_digest(rows)
        self.assertEqual(digest.new_high_fit_roles, 1)

    def test_no_llm_in_digest_path(self):
        # The digest path must not import or call any LLM code.
        # In the integrated suite an earlier, unrelated test may already
        # have imported hiremeorelse.llm, so evict it first: the point
        # of this test is that building the digest does not (re-)import
        # it, not that no other test ever did.
        sys.modules.pop("hiremeorelse.llm", None)
        import heartbeat.heartbeat as hb

        source = Path(hb.__file__).read_text()
        self.assertNotIn("LLMClient", source)
        self.assertNotIn("complete(", source)
        with tempfile.TemporaryDirectory() as tmp:
            store = make_store(Path(tmp), seed=seed_many_pending)
            build_digest(store.tracker_rows())
        self.assertNotIn("hiremeorelse.llm", sys.modules)

    def test_digest_is_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = make_store(Path(tmp), seed=seed_many_pending)
            rows = store.tracker_rows()
            self.assertEqual(build_digest(rows).to_text(),
                             build_digest(rows).to_text())


class TestSmtpSend(unittest.TestCase):
    def setUp(self):
        FakeSMTP.reset()
        self.env = {
            "HIREMEORELSE_SMTP_HOST": "smtp.example.com",
            "HIREMEORELSE_SMTP_PORT": "587",
            "HIREMEORELSE_SMTP_USER": "user@example.com",
            "HIREMEORELSE_SMTP_PASSWORD": "secret",
            "HIREMEORELSE_HEARTBEAT_TO": "peter@example.com",
        }
        self._old_env = dict(os.environ)
        os.environ.update(self.env)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._old_env)

    def test_send_records_log_and_email(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = make_store(Path(tmp), seed=seed_many_pending)
            config = HeartbeatConfig.from_env_and_file(
                data_dir=Path(tmp))
            result = dispatch_digest(store=store, config=config,
                                     smtp_class=FakeSMTP)
            self.assertTrue(result["sent"])
            self.assertFalse(result["dry_run"])
            self.assertEqual(result["pending_approvals"], 10)
            self.assertIsNotNone(result["log_id"])
            self.assertEqual(len(FakeSMTP.sent), 1)
            message = FakeSMTP.sent[0]
            self.assertEqual(message["To"], "peter@example.com")
            self.assertIn("Pending approvals: 10",
                          message.get_content())
            # Logged in heartbeat_log.
            self.assertEqual(store.last_heartbeat()["pending_approvals"], 10)

    def test_dry_run_sends_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = make_store(Path(tmp), seed=seed_many_pending)
            config = HeartbeatConfig.from_env_and_file(data_dir=Path(tmp))
            result = dispatch_digest(store=store, config=config,
                                     dry_run=True, smtp_class=FakeSMTP)
            self.assertFalse(result["sent"])
            self.assertTrue(result["dry_run"])
            self.assertEqual(FakeSMTP.sent, [])
            self.assertIsNone(store.last_heartbeat())

    def test_missing_recipient_refuses(self):
        os.environ.pop("HIREMEORELSE_HEARTBEAT_TO")
        with tempfile.TemporaryDirectory() as tmp:
            store = make_store(Path(tmp))
            config = HeartbeatConfig.from_env_and_file(data_dir=Path(tmp))
            with self.assertRaises(HeartbeatError):
                dispatch_digest(store=store, config=config,
                                smtp_class=FakeSMTP)
            self.assertEqual(FakeSMTP.sent, [])

    def test_missing_smtp_host_refuses(self):
        # The SMTP host now defaults to smtp.gmail.com (comms slice,
        # 7 Dec 2026), so unsetting the env var no longer refuses —
        # the default applies. Only an EXPLICITLY blank host refuses.
        os.environ.pop("HIREMEORELSE_SMTP_HOST")
        with tempfile.TemporaryDirectory() as tmp:
            config = HeartbeatConfig.from_env_and_file(data_dir=Path(tmp))
            self.assertEqual(config.smtp_host, "smtp.gmail.com")
            self.assertEqual(config.smtp_port, 587)
            blank = HeartbeatConfig.from_env_and_file(data_dir=Path(tmp))
            blank.smtp_host = ""
            store = make_store(Path(tmp))
            with self.assertRaises(HeartbeatError):
                dispatch_digest(store=store, config=blank,
                                smtp_class=FakeSMTP)
            self.assertEqual(FakeSMTP.sent, [])
    def test_gmail_api_stub_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = make_store(Path(tmp))
            digest = build_digest(store.tracker_rows())
            config = HeartbeatConfig.from_env_and_file(data_dir=Path(tmp))
            with self.assertRaises(GmailApiNotVerified):
                send_via_gmail_api(digest, config)


class TestHeartbeatConfig(unittest.TestCase):
    def test_times_validation(self):
        config = HeartbeatConfig(times_per_day=["07:00", "19:00"])
        config.validate_times()
        with self.assertRaises(HeartbeatError):
            HeartbeatConfig(times_per_day=[]).validate_times()
        with self.assertRaises(HeartbeatError):
            HeartbeatConfig(
                times_per_day=["07:00"] * 6).validate_times()
        with self.assertRaises(HeartbeatError):
            HeartbeatConfig(times_per_day=["25:00"]).validate_times()
        with self.assertRaises(HeartbeatError):
            HeartbeatConfig(times_per_day=["7am"]).validate_times()

    def test_default_is_five_times(self):
        config = HeartbeatConfig()
        self.assertEqual(len(config.times_per_day), 5)

    def test_save_writes_times_and_round_trips(self):
        # Approval wiring (7 Dec 2026): the Settings writer for
        # heartbeat times. Save -> reload reads the same times.
        import json
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            config = HeartbeatConfig(
                times_per_day=["08:00", "20:00"], data_dir=tmp)
            path = config.save()
            self.assertTrue(path.exists())
            reloaded = HeartbeatConfig.from_env_and_file(data_dir=tmp)
            self.assertEqual(reloaded.times_per_day, ["08:00", "20:00"])

    def test_save_never_writes_the_smtp_password(self):
        # The password lives in the env var only, even when set.
        import json
        import os
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {"HIREMEORELSE_SMTP_PASSWORD": "s3cret"}):
                config = HeartbeatConfig(
                    times_per_day=["08:00"], data_dir=tmp)
                path = config.save()
            stored = json.loads(path.read_text())
            self.assertNotIn("s3cret", path.read_text())
            self.assertNotIn("smtp_password", stored)
            self.assertNotIn("password", stored)

    def test_save_preserves_other_fields(self):
        import json
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            first = HeartbeatConfig(
                to_address="peter@example.com", smtp_host="smtp.example.com",
                times_per_day=["07:00"], data_dir=tmp)
            first.save()
            second = HeartbeatConfig.from_env_and_file(data_dir=tmp)
            second.times_per_day = ["09:00", "18:00"]
            second.save()
            stored = json.loads((Path(tmp) / "heartbeat.json").read_text())
            self.assertEqual(stored["to_address"], "peter@example.com")
            self.assertEqual(stored["smtp_host"], "smtp.example.com")
            self.assertEqual(stored["times_per_day"], ["09:00", "18:00"])

    def test_save_refuses_bad_times(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            config = HeartbeatConfig(times_per_day=["25:00"], data_dir=tmp)
            with self.assertRaises(HeartbeatError):
                config.save()


if __name__ == "__main__":
    unittest.main()
