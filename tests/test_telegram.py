# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Telegram channel tests. AGPL-3.0.
"""Tests for hiremeorelse.telegram + the sidecar Telegram endpoints.

No live Telegram, no live network anywhere in this suite: the Bot API
is always a fake transport. The token used in tests is fake, and
several tests assert it never appears in a file, a response, a log
line, or a rendered message.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from heartbeat.heartbeat import build_digest  # noqa: E402
from hiremeorelse.telegram import (  # noqa: E402
    MAX_SENDS_PER_HOUR,
    TelegramClient,
    TelegramConfig,
    TelegramError,
    parse_chat_ids,
    redact,
    render_digest_message,
    render_reminder,
    send_digest_via_telegram,
    send_reminder_via_telegram,
)

FAKE_TOKEN = "123456789:AAEfakeTokenForTestsOnly-DoNotUse1234567"
OTHER_TOKEN = "987654321:AAEanotherFakeTokenForTestsOnly7654321"


def _fake_post_factory(calls, get_me=None, updates=None):
    def fake_post(url, payload):
        calls.append((url, dict(payload)))
        if url.endswith("/getMe"):
            if get_me is not None:
                raise TelegramError(get_me)
            return {"id": 123456789, "username": "test_bot", "first_name": "Test"}
        if url.endswith("/getUpdates"):
            return {"result": updates or []}
        if url.endswith("/sendMessage"):
            return {"message_id": 42}
        raise AssertionError(f"unexpected Bot API call: {url}")
    return fake_post


def _digest():
    rows = [
        {"status": "Awaiting Approval", "company": "Acme", "position_title": "Dev",
         "date_found": "2026-12-07", "fit_score": 80, "job_id": "a",
         "date_applied": "", "last_update": ""},
        {"status": "Submitted", "company": "Beta", "position_title": "PM",
         "date_found": "2026-12-01", "fit_score": 60, "job_id": "b",
         "date_applied": "2026-11-20", "last_update": "2026-11-20"},
    ]
    return build_digest(rows, today=date(2026, 12, 7))


class TestRedact(unittest.TestCase):
    def test_token_removed_from_log_lines(self):
        line = f"send failed for token {FAKE_TOKEN} to chat 1"
        self.assertNotIn(FAKE_TOKEN, redact(line, FAKE_TOKEN))
        self.assertIn("[bot token]", redact(line, FAKE_TOKEN))

    def test_no_token_is_noop(self):
        self.assertEqual(redact("plain text", None), "plain text")


class TestConfig(unittest.TestCase):
    def test_round_trip_never_holds_a_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = TelegramConfig(chat_id="123456789", enabled=True)
            cfg.save(tmp)
            raw = (Path(tmp) / "telegram.json").read_text()
            self.assertNotIn("token", raw.lower())
            self.assertNotIn(FAKE_TOKEN, raw)
            loaded = TelegramConfig.from_file(tmp)
            self.assertEqual(loaded.chat_id, "123456789")
            self.assertTrue(loaded.enabled)

    def test_missing_file_means_not_linked(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = TelegramConfig.from_file(tmp)
            self.assertFalse(cfg.enabled)
            self.assertEqual(cfg.chat_id, "")

    def test_bad_chat_ids_refused(self):
        for bad in ("", "abc", "12.5", "123/456", "123 456"):
            with self.subTest(bad=bad):
                with self.assertRaises(TelegramError):
                    TelegramConfig(chat_id=bad).validate_chat_id()

    def test_group_chat_id_allowed(self):
        TelegramConfig(chat_id="-1001234567890").validate_chat_id()

    def test_token_shape_checked(self):
        cfg = TelegramConfig()
        cfg.validate_token_shape(FAKE_TOKEN)
        for bad in ("not-a-token", "123:short", "abc:AAAA", ""):
            with self.subTest(bad=bad):
                with self.assertRaises(TelegramError):
                    cfg.validate_token_shape(bad)


class TestTelegramClient(unittest.TestCase):
    def test_get_me_success(self):
        calls: list = []
        client = TelegramClient(post=_fake_post_factory(calls))
        me = client.get_me(FAKE_TOKEN)
        self.assertEqual(me["username"], "test_bot")
        # The token legitimately travels in the Bot API URL (Telegram's
        # design) — it must never appear in a payload, a log, or a file.
        payloads = [payload for _, payload in calls]
        self.assertNotIn(FAKE_TOKEN, json.dumps(payloads))

    def test_get_me_failure_surfaces_without_token(self):
        calls: list = []
        client = TelegramClient(
            post=_fake_post_factory(calls, get_me="Telegram API error 401: Unauthorized"))
        with self.assertRaises(TelegramError) as ctx:
            client.get_me(FAKE_TOKEN)
        self.assertNotIn(FAKE_TOKEN, str(ctx.exception))

    def test_send_rate_limit_gap(self):
        calls: list = []
        clock = [1000.0]
        client = TelegramClient(post=_fake_post_factory(calls), now=lambda: clock[0])
        client.send_message(FAKE_TOKEN, "1", "hello")
        with self.assertRaises(TelegramError):
            client.send_message(FAKE_TOKEN, "1", "again too soon")
        clock[0] += 2.0
        client.send_message(FAKE_TOKEN, "1", "after the gap")
        self.assertEqual(len(calls), 2)

    def test_send_hourly_cap(self):
        calls: list = []
        clock = [1000.0]
        client = TelegramClient(post=_fake_post_factory(calls), now=lambda: clock[0])
        for _ in range(MAX_SENDS_PER_HOUR):
            clock[0] += 2.0
            client.send_message(FAKE_TOKEN, "1", "x")
        clock[0] += 2.0
        with self.assertRaises(TelegramError):
            client.send_message(FAKE_TOKEN, "1", "over the cap")
        self.assertEqual(len(calls), MAX_SENDS_PER_HOUR)

    def test_message_truncated_to_telegram_limit(self):
        calls: list = []
        client = TelegramClient(post=_fake_post_factory(calls))
        client.send_message(FAKE_TOKEN, "1", "x" * 5000)
        self.assertLessEqual(len(calls[0][1]["text"]), 4096)


class TestParseChatIds(unittest.TestCase):
    def test_extracts_unique_chats(self):
        updates = [
            {"message": {"chat": {"id": 111, "first_name": "Ada"}}},
            {"message": {"chat": {"id": 111, "first_name": "Ada"}}},
            {"message": {"chat": {"id": -222, "title": "Family"}}},
            {"message": {"chat": {"id": 333, "username": "bob"}}},
            {"update_id": 9},
        ]
        chats = parse_chat_ids(updates)
        self.assertEqual(
            chats,
            [{"chat_id": "111", "title": "Ada"},
             {"chat_id": "-222", "title": "Family"},
             {"chat_id": "333", "title": "bob"}],
        )


class TestRendering(unittest.TestCase):
    def test_digest_message_counts_and_no_token(self):
        text = render_digest_message(_digest())
        self.assertIn("Pending approvals: 1", text)
        self.assertIn("New high-fit roles: 1", text)
        self.assertNotIn(FAKE_TOKEN, text)
        self.assertNotIn("123456789:AAE", text)

    def test_reminders(self):
        self.assertIn("2 approval(s) waiting",
                      render_reminder("approvals", {"pending_approvals": 2, "oldest_waiting_days": 3}))
        self.assertIn("Acme — Dev",
                      render_reminder("submissions", {"company": "Acme", "title": "Dev", "outcome": "submitted"}))
        self.assertIn("1 new high-fit role(s)",
                      render_reminder("new_roles", {"new_high_fit_roles": 1,
                                                   "top_role": {"company": "Acme", "title": "Dev"}}))
        with self.assertRaises(TelegramError):
            render_reminder("nope", {})


class TestSendGates(unittest.TestCase):
    def setUp(self):
        self.calls: list = []
        self.client = TelegramClient(post=_fake_post_factory(self.calls))
        self.cfg = TelegramConfig(chat_id="123456789", enabled=True)

    def test_unlinked_refuses(self):
        with self.assertRaises(TelegramError):
            send_digest_via_telegram(_digest(), self.cfg, None, client=self.client)
        self.assertEqual(self.calls, [])

    def test_disabled_refuses(self):
        cfg = TelegramConfig(chat_id="123456789", enabled=False)
        with self.assertRaises(TelegramError):
            send_digest_via_telegram(_digest(), cfg, FAKE_TOKEN, client=self.client)
        self.assertEqual(self.calls, [])

    def test_digest_toggle_off_refuses(self):
        cfg = TelegramConfig(chat_id="123456789", enabled=True, send_digest=False)
        with self.assertRaises(TelegramError):
            send_digest_via_telegram(_digest(), cfg, FAKE_TOKEN, client=self.client)
        self.assertEqual(self.calls, [])

    def test_kind_toggle_off_refuses(self):
        cfg = TelegramConfig(chat_id="123456789", enabled=True, send_approvals=False)
        with self.assertRaises(TelegramError):
            send_reminder_via_telegram("approvals", {"pending_approvals": 1},
                                       cfg, FAKE_TOKEN, client=self.client)
        self.assertEqual(self.calls, [])

    def test_send_happy_path(self):
        result = send_digest_via_telegram(_digest(), self.cfg, FAKE_TOKEN, client=self.client)
        self.assertTrue(result["sent"])
        self.assertEqual(result["chat_id"], "123456789")
        self.assertEqual(len(self.calls), 1)
        # The token travels in the URL (Bot API design) — it must never
        # appear in the message body or in anything the app stores.
        self.assertNotIn(FAKE_TOKEN, self.calls[0][1].get("text", ""))


try:
    import fastapi  # noqa: F401
    from fastapi.testclient import TestClient
    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False


@unittest.skipUnless(HAS_FASTAPI, "FastAPI not installed (sidecar extra)")
class TestTelegramEndpoints(unittest.TestCase):
    def setUp(self):
        from hiremeorelse.sidecar import SidecarState, create_app

        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.state = SidecarState(db_path=tmp / "test.db", data_dir=tmp / "data")
        self.client = TestClient(create_app(self.state))
        self.calls: list = []
        self.clock = [1000.0]
        self.fake_client = TelegramClient(
            post=_fake_post_factory(self.calls), now=lambda: self.clock[0])

    def tearDown(self):
        self._tmp.cleanup()

    def _patch_client(self):
        return mock.patch("hiremeorelse.telegram.TelegramClient",
                          return_value=self.fake_client)

    def test_get_settings_never_contains_token(self):
        r = self.client.get("/api/v1/telegram/settings")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["linked"])
        # The response carries a boolean presence flag (the same
        # pattern as llm_key_present) — never a token value.
        self.assertIs(r.json()["token_present"], False)
        self.assertNotIn(FAKE_TOKEN, r.text)

    def test_patch_rejects_token_keys(self):
        for key in ("token", "bot_token", "botToken"):
            r = self.client.patch("/api/v1/telegram/settings", json={key: FAKE_TOKEN})
            self.assertEqual(r.status_code, 400, key)
        raw = (self.state.data_dir / "telegram.json")
        if raw.exists():
            self.assertNotIn(FAKE_TOKEN, raw.read_text())

    def test_link_success_stores_nothing_secret(self):
        with self._patch_client():
            r = self.client.post("/api/v1/telegram/link",
                                 json={"token": FAKE_TOKEN, "chat_id": "123456789"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["bot_username"], "test_bot")
        self.assertTrue(r.json()["linked"])
        self.assertNotIn(FAKE_TOKEN, r.text)
        raw = (self.state.data_dir / "telegram.json").read_text()
        self.assertNotIn(FAKE_TOKEN, raw)
        self.assertIn("123456789", raw)
        # Token is in memory only — the sidecar can now send.
        self.assertEqual(self.state.telegram_token, FAKE_TOKEN)

    def test_link_bad_token_fails_closed(self):
        with mock.patch("hiremeorelse.telegram.TelegramClient") as cls:
            cls.return_value.get_me.side_effect = TelegramError("401 Unauthorized")
            r = self.client.post("/api/v1/telegram/link",
                                 json={"token": FAKE_TOKEN, "chat_id": "123456789"})
        self.assertEqual(r.status_code, 502)
        self.assertIsNone(self.state.telegram_token)
        self.assertFalse((self.state.data_dir / "telegram.json").exists())

    def test_link_bad_chat_id_refused(self):
        r = self.client.post("/api/v1/telegram/link",
                             json={"token": FAKE_TOKEN, "chat_id": "not-a-number"})
        self.assertEqual(r.status_code, 400)

    def test_test_message_requires_link(self):
        r = self.client.post("/api/v1/telegram/test")
        self.assertEqual(r.status_code, 502)

    def test_unlink_clears_memory_and_config(self):
        with self._patch_client():
            self.client.post("/api/v1/telegram/link",
                             json={"token": FAKE_TOKEN, "chat_id": "123456789"})
        r = self.client.post("/api/v1/telegram/unlink")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["linked"])
        self.assertIsNone(self.state.telegram_token)
        cfg = TelegramConfig.from_file(self.state.data_dir)
        self.assertFalse(cfg.enabled)
        self.assertEqual(cfg.chat_id, "")

    def test_chats_lists_seen_chats(self):
        updates = [{"message": {"chat": {"id": 111, "first_name": "Ada"}}}]
        client = TelegramClient(post=_fake_post_factory(self.calls, updates=updates))
        with mock.patch("hiremeorelse.telegram.TelegramClient", return_value=client):
            self.client.post("/api/v1/telegram/link",
                             json={"token": FAKE_TOKEN, "chat_id": "111"})
            r = self.client.get("/api/v1/telegram/chats")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json(), [{"chat_id": "111", "title": "Ada"}])

    def test_send_digest_endpoint(self):
        with self._patch_client():
            self.client.post("/api/v1/telegram/link",
                             json={"token": FAKE_TOKEN, "chat_id": "123456789"})
            # The link call sends a test message; the rate-limit gap
            # means the digest send needs a later clock time.
            self.clock[0] += 2.0
            r = self.client.post("/api/v1/telegram/send-digest")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["sent"])
        self.assertEqual(r.json()["chat_id"], "123456789")


class TestTelegramCliRoute(unittest.TestCase):
    def test_via_telegram_refuses_when_unlinked(self):
        import os

        from heartbeat.heartbeat import HeartbeatError, dispatch_digest
        from mcp_server.store import Store

        with tempfile.TemporaryDirectory() as tmp:
            os.environ.pop("HIREMEORELSE_TELEGRAM_BOT_TOKEN", None)
            store = Store(db_path=str(Path(tmp) / "t.db"))
            with self.assertRaises(HeartbeatError):
                dispatch_digest(store=store, via="telegram")


if __name__ == "__main__":
    unittest.main()
