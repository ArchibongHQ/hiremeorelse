# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — WhatsApp channel tests. AGPL-3.0.
"""Tests for channels.whatsapp (WhatsApp Business Cloud API).

Official Cloud API only — no unofficial client library, no phone
automation. Business-initiated messages MUST be approved templates:
Meta's own pricing docs say non-template messages can only be sent
in an open 24-hour customer service window, and this desktop app has
no inbound webhook, so the sidecar can never know whether a window
is open. The channel therefore sends templates ONLY — there is no
free-form send function anywhere in the module.

No live network, no live Meta account, no real token anywhere in
this suite: the transport is injectable and every test uses a fake.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from channels.whatsapp import (  # noqa: E402
    DEFAULT_TEMPLATE_NAME,
    GRAPH_API_VERSION,
    MAX_BODY_CHARS,
    TEST_TEMPLATE_NAME,
    WhatsAppConfig,
    WhatsAppError,
    WhatsAppNotConfigured,
    build_template_payload,
    send_digest_via_whatsapp,
    send_template_message,
    send_test_message,
    setup_state,
    _RateLimiter,
    validate_e164,
    validate_phone_number_id,
    validate_template_name,
)
from heartbeat.heartbeat import Digest  # noqa: E402

TOKEN = "EAAB_test_token_not_a_real_token"
PHONE_ID = "123456789012345"
RECIPIENT = "+2348012345678"


def make_config(tmp: Path, **overrides) -> WhatsAppConfig:
    cfg = WhatsAppConfig(
        enabled=True,
        phone_number_id=PHONE_ID,
        recipient=RECIPIENT,
        data_dir=str(tmp),
    )
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


def make_digest() -> Digest:
    return Digest(
        date=date(2026, 12, 7).isoformat(),
        new_high_fit_roles=2,
        pending_approvals=3,
        quiet_follow_ups=1,
        total_tracked=12,
        top_actions=[
            "Review 3 pending approval(s).",
            "Look at 2 new high-fit role(s).",
            "Follow up with QuietCorp — Old Role (quiet 9d; draft only, nothing sent).",
        ],
    )


class FakeTransport:
    """Records Cloud API calls; answers like the Graph API."""

    def __init__(self, status: int = 200, body: dict | None = None):
        self.calls: list[dict] = []
        self.status = status
        self.body = body or {"messages": [{"id": "wamid.TEST123"}]}

    def __call__(self, url: str, payload: dict, headers: dict) -> tuple[int, dict]:
        self.calls.append({"url": url, "payload": payload, "headers": headers})
        return self.status, self.body


def fresh_limiter():
    # Every send in a test gets its own limiter: the production
    # limiter is process-wide, and sharing it across tests would
    # trip the one-a-minute guard.
    return _RateLimiter()


class TestE164Validation(unittest.TestCase):
    def test_valid_numbers(self):
        self.assertEqual(validate_e164("+2348012345678"), "2348012345678")
        self.assertEqual(validate_e164("2348012345678"), "2348012345678")
        self.assertEqual(validate_e164("+15551112222"), "15551112222")
        self.assertEqual(validate_e164("  +447911123456  "), "447911123456")

    def test_rejects_national_format(self):
        # A leading 0 is a national trunk prefix, not E.164.
        with self.assertRaises(WhatsAppError):
            validate_e164("08012345678")

    def test_rejects_bad_numbers(self):
        for bad in ["", "123", "123456789012345678", "abc",
                    "+234 801 234 5678", "+234-801-234-5678", None, 2348012345678]:
            with self.assertRaises(WhatsAppError, msg=repr(bad)):
                validate_e164(bad)  # type: ignore[arg-type]


class TestPhoneNumberIdValidation(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(validate_phone_number_id("123456789012345"),
                         "123456789012345")

    def test_rejects_bad_ids(self):
        for bad in ["", "abc", "123 456", "+123456", None]:
            with self.assertRaises(WhatsAppError, msg=repr(bad)):
                validate_phone_number_id(bad)  # type: ignore[arg-type]


class TestTemplateNameValidation(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(validate_template_name("hiremeorelse_digest"),
                         "hiremeorelse_digest")
        self.assertEqual(validate_template_name("hello_world"), "hello_world")

    def test_rejects_bad_names(self):
        for bad in ["", "HelloWorld", "hiremeorelse-digest", "has space",
                    "a" * 513, None]:
            with self.assertRaises(WhatsAppError, msg=repr(bad)):
                validate_template_name(bad)  # type: ignore[arg-type]


class TestConfig(unittest.TestCase):
    def setUp(self):
        self._old_env = dict(os.environ)
        os.environ.pop("HIREMEORELSE_WHATSAPP_TOKEN", None)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._old_env)

    def test_defaults_are_disabled_and_template_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = WhatsAppConfig.from_env_and_file(data_dir=Path(tmp))
            self.assertFalse(cfg.enabled)
            self.assertEqual(cfg.template_name, DEFAULT_TEMPLATE_NAME)
            self.assertEqual(cfg.test_template_name, TEST_TEMPLATE_NAME)
            # All four reminder types default on — the master switch
            # (enabled) is what gates them, so each channel is opt-in
            # once and each type can then be silenced individually.
            self.assertTrue(cfg.notify_digest)
            self.assertTrue(cfg.notify_approvals)
            self.assertTrue(cfg.notify_submission)
            self.assertTrue(cfg.notify_new_role)

    def test_token_comes_from_env_only(self):
        os.environ["HIREMEORELSE_WHATSAPP_TOKEN"] = TOKEN
        with tempfile.TemporaryDirectory() as tmp:
            cfg = WhatsAppConfig.from_env_and_file(data_dir=Path(tmp))
            self.assertEqual(cfg.token(), TOKEN)
            self.assertTrue(cfg.token_present())

    def test_no_token_means_not_configured(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = WhatsAppConfig.from_env_and_file(data_dir=Path(tmp))
            self.assertEqual(cfg.token(), "")
            self.assertFalse(cfg.token_present())

    def test_save_round_trips_non_secrets_and_never_writes_token(self):
        os.environ["HIREMEORELSE_WHATSAPP_TOKEN"] = TOKEN
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_config(Path(tmp), recipient="+15551112222")
            cfg.save()
            saved = (Path(tmp) / "whatsapp.json").read_text()
            self.assertNotIn(TOKEN, saved)
            self.assertNotIn("token", saved.lower())
            reloaded = WhatsAppConfig.from_env_and_file(data_dir=Path(tmp))
            self.assertEqual(reloaded.recipient, "+15551112222")
            self.assertEqual(reloaded.phone_number_id, PHONE_ID)
            # The token still comes from the environment, not the file.
            self.assertEqual(reloaded.token(), TOKEN)

    def test_save_refuses_bad_recipient_and_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = make_config(Path(tmp), recipient="08012345678")
            with self.assertRaises(WhatsAppError):
                bad.save()
            bad2 = make_config(Path(tmp), template_name="Bad Name")
            with self.assertRaises(WhatsAppError):
                bad2.save()


class TestPayloadBuilding(unittest.TestCase):
    def test_digest_payload_is_a_template(self):
        payload = build_template_payload(
            recipient=RECIPIENT, template_name="hiremeorelse_digest",
            body_text="HireMeOrElse digest — 2026-12-07")
        self.assertEqual(payload["messaging_product"], "whatsapp")
        self.assertEqual(payload["to"], "2348012345678")
        self.assertEqual(payload["type"], "template")
        self.assertEqual(payload["template"]["name"], "hiremeorelse_digest")
        self.assertEqual(payload["template"]["language"]["code"], "en_US")
        self.assertEqual(
            payload["template"]["components"][0]["parameters"][0]["text"],
            "HireMeOrElse digest — 2026-12-07")

    def test_body_is_truncated_to_meta_limit(self):
        payload = build_template_payload(
            recipient=RECIPIENT, template_name="hiremeorelse_digest",
            body_text="x" * (MAX_BODY_CHARS + 500))
        text = payload["template"]["components"][0]["parameters"][0]["text"]
        self.assertLessEqual(len(text), MAX_BODY_CHARS)
        self.assertTrue(text.endswith("…"))

    def test_no_free_form_payload_exists(self):
        # The module must not be able to build a "type": "text"
        # payload at all: without an inbound webhook the sidecar can
        # never know whether Meta's 24-hour window is open, so a
        # free-form send would fail (or worse, be sent against the
        # rules) whenever the window is closed.
        import channels.whatsapp as module

        self.assertFalse(hasattr(module, "send_text_message"))
        self.assertFalse(hasattr(module, "build_text_payload"))


class TestTemplateSend(unittest.TestCase):
    def setUp(self):
        self._old_env = dict(os.environ)
        os.environ["HIREMEORELSE_WHATSAPP_TOKEN"] = TOKEN

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._old_env)

    def test_send_posts_to_graph_api_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_config(Path(tmp))
            fake = FakeTransport()
            result = send_template_message(
                cfg, body_text="hello", transport=fake, limiter=fresh_limiter())
            self.assertTrue(result["sent"])
            self.assertEqual(result["message_id"], "wamid.TEST123")
            self.assertEqual(len(fake.calls), 1)
            call = fake.calls[0]
            self.assertEqual(
                call["url"],
                f"https://graph.facebook.com/{GRAPH_API_VERSION}/"
                f"{PHONE_ID}/messages")
            self.assertEqual(call["headers"]["Authorization"],
                             f"Bearer {TOKEN}")
            # The token is in the header (that is what it is for) and
            # nowhere else: never in the URL, never in the body.
            self.assertNotIn(TOKEN, call["url"])
            self.assertNotIn(TOKEN, json.dumps(call["payload"]))

    def test_test_message_uses_hello_world(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_config(Path(tmp))
            fake = FakeTransport()
            result = send_test_message(cfg, transport=fake, limiter=fresh_limiter())
            self.assertTrue(result["sent"])
            payload = fake.calls[0]["payload"]
            self.assertEqual(payload["template"]["name"], "hello_world")
            # hello_world takes no parameters.
            self.assertNotIn("components", payload["template"])

    def test_disabled_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_config(Path(tmp), enabled=False)
            fake = FakeTransport()
            with self.assertRaises(WhatsAppNotConfigured):
                send_template_message(cfg, body_text="hi", transport=fake, limiter=fresh_limiter())
            self.assertEqual(fake.calls, [])

    def test_missing_token_refuses_and_names_the_env_var(self):
        os.environ.pop("HIREMEORELSE_WHATSAPP_TOKEN")
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_config(Path(tmp))
            fake = FakeTransport()
            with self.assertRaises(WhatsAppNotConfigured) as ctx:
                send_template_message(cfg, body_text="hi", transport=fake, limiter=fresh_limiter())
            self.assertIn("HIREMEORELSE_WHATSAPP_TOKEN", str(ctx.exception))
            self.assertEqual(fake.calls, [])

    def test_missing_phone_number_id_and_recipient_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_config(Path(tmp), phone_number_id="")
            with self.assertRaises(WhatsAppNotConfigured):
                send_template_message(cfg, body_text="hi",
                                      transport=FakeTransport(), limiter=fresh_limiter())
            cfg2 = make_config(Path(tmp), recipient="")
            with self.assertRaises(WhatsAppNotConfigured):
                send_template_message(cfg2, body_text="hi",
                                      transport=FakeTransport(), limiter=fresh_limiter())

    def test_meta_error_is_surfaced_with_its_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_config(Path(tmp))
            fake = FakeTransport(status=400, body={
                "error": {"code": 131030,
                          "message": "Recipient phone number not in allowed list",
                          "type": "OAuthException"}})
            with self.assertRaises(WhatsAppError) as ctx:
                send_template_message(cfg, body_text="hi", transport=fake, limiter=fresh_limiter())
            self.assertIn("131030", str(ctx.exception))
            self.assertEqual(len(fake.calls), 1)  # no retry loop

    def test_auth_error_names_the_token_problem(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_config(Path(tmp))
            fake = FakeTransport(status=401, body={
                "error": {"code": 190, "message": "Invalid OAuth access token"}})
            with self.assertRaises(WhatsAppError) as ctx:
                send_template_message(cfg, body_text="hi", transport=fake, limiter=fresh_limiter())
            self.assertIn("190", str(ctx.exception))

    def test_transport_failure_is_fail_closed_not_retried(self):
        def boom(url, payload, headers):
            raise ConnectionError("network down")

        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_config(Path(tmp))
            with self.assertRaises(WhatsAppError):
                send_template_message(cfg, body_text="hi", transport=boom, limiter=fresh_limiter())


class TestRateLimit(unittest.TestCase):
    def setUp(self):
        self._old_env = dict(os.environ)
        os.environ["HIREMEORELSE_WHATSAPP_TOKEN"] = TOKEN

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._old_env)

    def test_second_send_within_a_minute_is_refused(self):
        now = [1_000_000.0]
        limiter = _RateLimiter(clock=lambda: now[0])
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_config(Path(tmp))
            fake = FakeTransport()
            send_template_message(cfg, body_text="one", transport=fake,
                                  limiter=limiter)
            with self.assertRaises(WhatsAppError):
                send_template_message(cfg, body_text="two", transport=fake,
                                      limiter=limiter)
            self.assertEqual(len(fake.calls), 1)
            now[0] += 61.0
            send_template_message(cfg, body_text="three", transport=fake,
                                  limiter=limiter)
            self.assertEqual(len(fake.calls), 2)


class TestDigestSend(unittest.TestCase):
    def setUp(self):
        self._old_env = dict(os.environ)
        os.environ["HIREMEORELSE_WHATSAPP_TOKEN"] = TOKEN

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._old_env)

    def test_digest_goes_out_as_a_template_with_counts_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_config(Path(tmp))
            fake = FakeTransport()
            result = send_digest_via_whatsapp(
                make_digest(), cfg, transport=fake, limiter=fresh_limiter())
            self.assertTrue(result["sent"])
            payload = fake.calls[0]["payload"]
            self.assertEqual(payload["type"], "template")
            self.assertEqual(payload["template"]["name"], "hiremeorelse_digest")
            text = payload["template"]["components"][0]["parameters"][0]["text"]
            self.assertIn("Pending approvals: 3", text)
            self.assertIn("New high-fit roles: 2", text)
            # Counts and role titles only — never a full report, never
            # CV text, never a secret.
            self.assertNotIn(TOKEN, text)

    def test_digest_type_toggle_silences_only_digests(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_config(Path(tmp), notify_digest=False)
            fake = FakeTransport()
            with self.assertRaises(WhatsAppNotConfigured):
                send_digest_via_whatsapp(make_digest(), cfg, transport=fake, limiter=fresh_limiter())
            self.assertEqual(fake.calls, [])


class TestSetupState(unittest.TestCase):
    def test_missing_pieces_are_listed(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = WhatsAppConfig.from_env_and_file(data_dir=Path(tmp))
            state = setup_state(cfg)
            self.assertFalse(state["ready"])
            self.assertIn("access token", " ".join(state["missing"]).lower())
            self.assertIn("phone number id", " ".join(state["missing"]).lower())
            self.assertIn("recipient", " ".join(state["missing"]).lower())
            # The guide is honest about what Meta needs and costs.
            guide = state["setup_guide"]
            self.assertIn("Meta Business", guide)
            self.assertIn("template", guide.lower())
            self.assertIn("24-hour", guide)
            self.assertIn("per delivered message", " ".join(guide.split()))


try:
    import fastapi  # noqa: F401
    from fastapi.testclient import TestClient
    HAS_FASTAPI = True
except ImportError:  # pragma: no cover
    HAS_FASTAPI = False

if HAS_FASTAPI:
    from hiremeorelse.sidecar import SidecarState, create_app


@unittest.skipUnless(HAS_FASTAPI, "FastAPI not installed (sidecar extra)")
class TestWhatsAppEndpoints(unittest.TestCase):
    def setUp(self) -> None:
        self._old_env = dict(os.environ)
        os.environ.pop("HIREMEORELSE_WHATSAPP_TOKEN", None)
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.state = SidecarState(
            db_path=tmp / "test.db", data_dir=tmp / "data")
        self.client = TestClient(create_app(self.state))
        self.data_dir = tmp / "data"

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._old_env)
        self._tmp.cleanup()

    def test_get_status_never_returns_the_token(self):
        os.environ["HIREMEORELSE_WHATSAPP_TOKEN"] = TOKEN
        r = self.client.get("/api/v1/channels/whatsapp")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertTrue(body["token_present"])
        self.assertFalse(body["ready"])
        self.assertNotIn(TOKEN, json.dumps(body))

    def test_patch_saves_non_secrets_and_rejects_bad_recipient(self):
        r = self.client.patch("/api/v1/channels/whatsapp", json={
            "enabled": True, "phone_number_id": PHONE_ID,
            "recipient": "+15551112222",
            "template_name": "hiremeorelse_digest"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["enabled"])
        self.assertEqual(r.json()["recipient"], "+15551112222")
        r2 = self.client.patch("/api/v1/channels/whatsapp",
                               json={"recipient": "08012345678"})
        self.assertEqual(r2.status_code, 400)

    def test_test_endpoint_refuses_when_not_configured(self):
        r = self.client.post("/api/v1/channels/whatsapp/test", json={})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "whatsapp_not_configured")

    def test_test_endpoint_sends_hello_world_with_fake_transport(self):
        os.environ["HIREMEORELSE_WHATSAPP_TOKEN"] = TOKEN
        self.client.patch("/api/v1/channels/whatsapp", json={
            "enabled": True, "phone_number_id": PHONE_ID,
            "recipient": "+15551112222"})
        with mock.patch("channels.whatsapp._default_transport") as fake:
            fake.return_value = (200, {"messages": [{"id": "wamid.X"}]})
            r = self.client.post("/api/v1/channels/whatsapp/test", json={})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["sent"])
        payload = fake.call_args.args[1]
        self.assertEqual(payload["template"]["name"], "hello_world")

    def test_send_digest_endpoint_is_disabled_by_default(self):
        r = self.client.post("/api/v1/channels/whatsapp/send-digest", json={})
        self.assertEqual(r.status_code, 409)


if __name__ == "__main__":
    unittest.main()
