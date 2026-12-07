# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — comms + deployment slice. AGPL-3.0.
"""Comms-slice tests: SMTP defaults (Gmail), the test-gated Gmail
API send path, dispatch routing (smtp vs gmail_api), and the CLI
--via flag. No live network, no live credentials, ever: SMTP uses
FakeSMTP, the Gmail API uses a fake sender, and the no-sender path
must refuse naming the missing credential."""

from __future__ import annotations

import base64
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers_p4 import FakeSMTP, make_store, seed_tracker  # noqa: E402
from heartbeat.heartbeat import (  # noqa: E402
    DEFAULT_SMTP_HOST,
    DEFAULT_SMTP_PORT,
    GmailApiNotVerified,
    HeartbeatConfig,
    HeartbeatError,
    build_digest,
    dispatch_digest,
    gmail_api_message,
    send_via_gmail_api,
)


class _EnvGuard(unittest.TestCase):
    """Save/restore os.environ around each test."""

    def setUp(self):
        self._old_env = dict(os.environ)
        for key in list(os.environ):
            if key.startswith("HIREMEORELSE_"):
                os.environ.pop(key)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._old_env)


class TestSmtpDefaults(_EnvGuard):
    def test_default_host_is_gmail(self):
        self.assertEqual(DEFAULT_SMTP_HOST, "smtp.gmail.com")
        self.assertEqual(DEFAULT_SMTP_PORT, 587)
        config = HeartbeatConfig()
        self.assertEqual(config.smtp_host, "smtp.gmail.com")
        self.assertEqual(config.smtp_port, 587)

    def test_env_overrides_default(self):
        os.environ["HIREMEORELSE_SMTP_HOST"] = "smtp.example.com"
        os.environ["HIREMEORELSE_SMTP_PORT"] = "2525"
        config = HeartbeatConfig.from_env_and_file(data_dir="/tmp/nope-hme")
        self.assertEqual(config.smtp_host, "smtp.example.com")
        self.assertEqual(config.smtp_port, 2525)

    def test_file_overrides_default_env_wins_over_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "heartbeat.json").write_text(json.dumps({
                "smtp_host": "smtp.file.example",
                "smtp_port": 2526,
                "to_address": "a@example.com",
            }))
            config = HeartbeatConfig.from_env_and_file(data_dir=Path(tmp))
            self.assertEqual(config.smtp_host, "smtp.file.example")
            self.assertEqual(config.smtp_port, 2526)
            os.environ["HIREMEORELSE_SMTP_HOST"] = "smtp.env.example"
            config = HeartbeatConfig.from_env_and_file(data_dir=Path(tmp))
            self.assertEqual(config.smtp_host, "smtp.env.example")

    def test_send_uses_default_host_with_fake_smtp(self):
        # A recording SMTP class captures the (host, port) the
        # production code constructs — the default must be Gmail.
        seen = {}

        class RecordingSMTP(FakeSMTP):
            def __init__(self, host, port, timeout=None):
                super().__init__(host, port, timeout=timeout)
                seen["host"] = host
                seen["port"] = port

        FakeSMTP.reset()
        os.environ["HIREMEORELSE_HEARTBEAT_TO"] = "peter@example.com"
        with tempfile.TemporaryDirectory() as tmp:
            store = make_store(Path(tmp))
            config = HeartbeatConfig.from_env_and_file(data_dir=Path(tmp))
            result = dispatch_digest(store=store, config=config,
                                     smtp_class=RecordingSMTP)
            self.assertTrue(result["sent"])
            self.assertEqual(seen["host"], "smtp.gmail.com")
            self.assertEqual(seen["port"], 587)
            self.assertEqual(len(FakeSMTP.sent), 1)
            self.assertEqual(FakeSMTP.sent[0]["To"], "peter@example.com")

    def test_example_config_matches_defaults(self):
        example = json.loads(
            (Path(__file__).resolve().parent.parent
             / "config" / "heartbeat.example.json").read_text())
        self.assertEqual(example["smtp_host"], "smtp.gmail.com")
        self.assertEqual(example["smtp_port"], 587)
        self.assertEqual(len(example["times_per_day"]), 5)
        # No secrets in the example: no password key at all.
        self.assertNotIn("password", json.dumps(example).lower())


class TestGmailApiTransport(_EnvGuard):
    def _config(self, tmp):
        return HeartbeatConfig(to_address="peter@example.com",
                               data_dir=str(tmp))

    def test_message_is_base64url_rfc822(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = make_store(Path(tmp))
            digest = build_digest(store.tracker_rows(),
                                  today=date(2026, 12, 7))
            raw = gmail_api_message(digest, self._config(tmp))
            decoded = base64.urlsafe_b64decode(raw).decode()
            self.assertIn("To: peter@example.com", decoded)
            self.assertIn("Subject: HireMeOrElse digest", decoded)
            self.assertIn("Nothing needs your attention", decoded)

    def test_no_sender_refuses_naming_missing_credential(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = make_store(Path(tmp))
            digest = build_digest(store.tracker_rows())
            with self.assertRaises(GmailApiNotVerified) as ctx:
                send_via_gmail_api(digest, self._config(tmp))
            message = str(ctx.exception)
            self.assertIn("OAuth", message)
            self.assertIn("users.messages.send", message)

    def test_fake_sender_sends_and_returns_id(self):
        seen = {}

        def fake_sender(raw):
            seen["raw"] = raw
            return {"id": "msg-123"}

        with tempfile.TemporaryDirectory() as tmp:
            store = make_store(Path(tmp))
            digest = build_digest(store.tracker_rows())
            result = send_via_gmail_api(digest, self._config(tmp),
                                        api_sender=fake_sender)
            self.assertTrue(result["sent"])
            self.assertEqual(result["gmail_message_id"], "msg-123")
            self.assertEqual(result["to"], "peter@example.com")
            decoded = base64.urlsafe_b64decode(seen["raw"]).decode()
            self.assertIn("HireMeOrElse digest", decoded)

    def test_sender_failure_is_heartbeat_error(self):
        def failing_sender(raw):
            raise RuntimeError("token expired")

        with tempfile.TemporaryDirectory() as tmp:
            store = make_store(Path(tmp))
            digest = build_digest(store.tracker_rows())
            with self.assertRaises(HeartbeatError):
                send_via_gmail_api(digest, self._config(tmp),
                                   api_sender=failing_sender)

    def test_missing_recipient_refuses_before_sender(self):
        called = []
        with tempfile.TemporaryDirectory() as tmp:
            store = make_store(Path(tmp))
            digest = build_digest(store.tracker_rows())
            config = HeartbeatConfig(to_address="", data_dir=str(tmp))
            with self.assertRaises(HeartbeatError):
                send_via_gmail_api(digest, config,
                                   api_sender=lambda raw: called.append(raw))
            self.assertEqual(called, [])


class TestDispatchVia(_EnvGuard):
    def test_dispatch_via_gmail_api_with_fake_sender(self):
        os.environ["HIREMEORELSE_HEARTBEAT_TO"] = "peter@example.com"
        with tempfile.TemporaryDirectory() as tmp:
            store = make_store(Path(tmp))
            config = HeartbeatConfig.from_env_and_file(data_dir=Path(tmp))
            result = dispatch_digest(
                store=store, config=config, via="gmail_api",
                gmail_api_sender=lambda raw: {"id": "msg-9"})
            self.assertTrue(result["sent"])
            self.assertEqual(result["gmail_message_id"], "msg-9")
            self.assertIsNotNone(result["log_id"])

    def test_dispatch_via_gmail_api_without_sender_refuses(self):
        os.environ["HIREMEORELSE_HEARTBEAT_TO"] = "peter@example.com"
        with tempfile.TemporaryDirectory() as tmp:
            store = make_store(Path(tmp))
            config = HeartbeatConfig.from_env_and_file(data_dir=Path(tmp))
            with self.assertRaises(GmailApiNotVerified):
                dispatch_digest(store=store, config=config,
                                via="gmail_api")

    def test_dispatch_unknown_via_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = make_store(Path(tmp))
            config = HeartbeatConfig.from_env_and_file(data_dir=Path(tmp))
            with self.assertRaises(HeartbeatError):
                dispatch_digest(store=store, config=config, via="pigeon")


class TestCliViaFlag(_EnvGuard):
    def test_cli_send_dry_run_with_gmail_api_flag(self):
        # Dry-run never sends, so --via gmail-api must not refuse.
        from heartbeat.heartbeat_cli import main

        with tempfile.TemporaryDirectory() as tmp:
            os.environ["HOME"] = tmp
            self.assertEqual(
                main(["send", "--dry-run", "--via", "gmail-api"]), 0)

    def test_cli_send_gmail_api_without_sender_fails_clean(self):
        # Not a dry run: no sender is wired in, so the CLI must exit
        # 1 with a clear failure, not a traceback, and send nothing.
        from heartbeat.heartbeat_cli import main

        with tempfile.TemporaryDirectory() as tmp:
            os.environ["HOME"] = tmp
            os.environ["HIREMEORELSE_HEARTBEAT_TO"] = "peter@example.com"
            self.assertEqual(main(["send", "--via", "gmail-api"]), 1)


if __name__ == "__main__":
    unittest.main()
