# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 3. AGPL-3.0.
"""Tests for email submission (SMTP, PDF attached) and handoff (PRD §9)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from email import policy
from email.parser import BytesParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers_p3 import FakeOpener, FakeSmtp, make_approved_card, make_auth, make_request

from approval.handoff import perform_handoff, pre_download_pdf
from approval.submission import (
    SubmissionEngine,
    SubmissionError,
    build_email_message,
    send_email_application,
)
from approval.tracker_updates import new_tracker_row

SMTP_ENV = ("HIREMEORELSE_SMTP_USER", "HIREMEORELSE_SMTP_PASSWORD")


class _EnvGuard:
    """Set SMTP env vars for a test, restore afterwards."""

    def __init__(self, user="peter@example.com", password="not-a-real-password"):
        self.values = {SMTP_ENV[0]: user, SMTP_ENV[1]: password}
        self.saved = {}

    def __enter__(self):
        for key, value in self.values.items():
            self.saved[key] = os.environ.get(key)
            os.environ[key] = value
        return self

    def __exit__(self, *exc):
        for key in self.values:
            if self.saved[key] is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = self.saved[key]
        return False


class TestEmailMessage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pdf = Path(self.tmp.name) / "resume-tailored.pdf"
        self.pdf.write_bytes(b"%PDF-1.4 fake pdf bytes for test")

    def tearDown(self):
        self.tmp.cleanup()

    def _request(self):
        return make_request(
            "lead-email", source="email",
            apply_url="https://example.com/jobs/1",
            resume_pdf_path=str(self.pdf),
        )

    def test_builds_correct_mime_with_pdf_attachment(self):
        req = self._request()
        req.email_to = "hiring@acme.example"
        req.email_subject = "Application: Software Engineer"
        req.email_body = "Dear Acme team, please find my application attached."
        msg = build_email_message(req, "peter@example.com")
        self.assertEqual(msg["From"], "peter@example.com")
        self.assertEqual(msg["To"], "hiring@acme.example")
        self.assertEqual(msg["Subject"], "Application: Software Engineer")
        attachments = [p for p in msg.iter_attachments()]
        self.assertEqual(len(attachments), 1)
        att = attachments[0]
        self.assertEqual(att.get_content_type(), "application/pdf")
        self.assertEqual(att.get_filename(), "resume-tailored.pdf")
        self.assertEqual(att.get_content(), b"%PDF-1.4 fake pdf bytes for test")
        body = msg.get_body(preferencelist=("plain",))
        self.assertIn("Dear Acme team", body.get_content())

    def test_missing_pdf_refused(self):
        req = self._request()
        req.email_to = "hiring@acme.example"
        req.resume_pdf_path = str(Path(self.tmp.name) / "missing.pdf")
        with self.assertRaises(SubmissionError):
            build_email_message(req, "peter@example.com")

    def test_missing_recipient_refused(self):
        req = self._request()
        req.email_to = ""
        with self.assertRaises(SubmissionError):
            build_email_message(req, "peter@example.com")

    def test_send_uses_injected_transport_no_live_smtp(self):
        req = self._request()
        req.email_to = "hiring@acme.example"
        req.email_subject = "Application: Software Engineer"
        req.email_body = "Hello."
        fake = FakeSmtp()
        with _EnvGuard():
            send_email_application(req, smtp_sender=fake)
        self.assertEqual(len(fake.sent), 1)
        sent = fake.sent[0]
        self.assertEqual(sent["recipient"], "hiring@acme.example")
        parsed = BytesParser(policy=policy.default).parsebytes(sent["message_bytes"])
        self.assertEqual(parsed["Subject"], "Application: Software Engineer")
        self.assertEqual(len([p for p in parsed.iter_attachments()]), 1)

    def test_send_without_credentials_refused(self):
        req = self._request()
        req.email_to = "hiring@acme.example"
        saved = {k: os.environ.pop(k, None) for k in SMTP_ENV}
        try:
            with self.assertRaises(SubmissionError) as ctx:
                send_email_application(req, smtp_sender=FakeSmtp())
            self.assertIn("SMTP credentials not set", str(ctx.exception))
        finally:
            for key, value in saved.items():
                if value is not None:
                    os.environ[key] = value

    def test_email_goes_through_engine_with_rate_limit(self):
        from helpers_p3 import FakeClock

        clock = FakeClock()
        engine = SubmissionEngine(clock=clock.monotonic, now=clock.iso)
        fake = FakeSmtp()
        with _EnvGuard():
            for i in range(5):
                card = make_approved_card(f"lead-e{i}")
                req = self._request()
                req.lead_id = f"lead-e{i}"
                req.email_to = "hiring@acme.example"
                outcome = engine.submit(
                    req, make_auth(card), smtp_sender=fake
                )
                self.assertEqual(outcome.status, "submitted")
            # 6th email to the same domain is rate-limited.
            card = make_approved_card("lead-e5")
            req = self._request()
            req.lead_id = "lead-e5"
            req.email_to = "hiring@acme.example"
            from approval.submission import RateLimitExceeded

            with self.assertRaises(RateLimitExceeded):
                engine.submit(req, make_auth(card), smtp_sender=fake)
        self.assertEqual(len(fake.sent), 5)


class TestHandoff(unittest.TestCase):
    def test_handoff_opens_url_and_records_pdf(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "resume-tailored.pdf"
            pdf.write_bytes(b"%PDF-1.4 fake")
            downloads = Path(tmp) / "downloads"
            opener = FakeOpener()
            record = perform_handoff(
                lead_id="lead-w",
                apply_url="https://apply.workable.com/acme/jobs/1",
                reason="Tier C (Workable): Turnstile",
                pdf_path=str(pdf),
                download_dir=str(downloads),
                tracker_row=None,  # tracker asserted separately below
                opener=opener,
            )
            self.assertEqual(opener.opened, ["https://apply.workable.com/acme/jobs/1"])
            self.assertTrue(record.browser_opened)
            self.assertEqual(record.pdf_path, str(downloads / "resume-tailored.pdf"))
            self.assertTrue(Path(record.pdf_path).exists())
            self.assertEqual(record.reason, "Tier C (Workable): Turnstile")

    def test_handoff_updates_tracker_row(self):
        from approval.tracker_updates import transition_status

        row = new_tracker_row(job_id="lead-w", company="Acme", source="workable")
        transition_status(row, "Gate Passed")
        transition_status(row, "Ranked")
        transition_status(row, "Tailoring")
        transition_status(row, "Awaiting Approval")
        transition_status(row, "Approved")
        opener = FakeOpener()
        record = perform_handoff(
            lead_id="lead-w",
            apply_url="https://apply.workable.com/acme/jobs/1",
            reason="Tier C (Workable): Turnstile",
            tracker_row=row,
            opener=opener,
        )
        self.assertEqual(row["status"], "Manual Submission Required")
        self.assertEqual(record.lead_id, "lead-w")

    def test_handoff_without_pdf_still_records_url(self):
        opener = FakeOpener()
        record = perform_handoff(
            lead_id="lead-x",
            apply_url="https://apply.workable.com/acme/jobs/1",
            reason="CAPTCHA detected",
            opener=opener,
        )
        self.assertTrue(record.browser_opened)
        self.assertEqual(record.pdf_path, "")

    def test_pre_download_missing_pdf_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                pre_download_pdf(str(Path(tmp) / "nope.pdf"), tmp)

    def test_browser_failure_still_records_handoff(self):
        def failing_opener(url):
            raise RuntimeError("no browser available")

        record = perform_handoff(
            lead_id="lead-x",
            apply_url="https://apply.workable.com/acme/jobs/1",
            reason="Tier C",
            opener=failing_opener,
        )
        self.assertFalse(record.browser_opened)
        self.assertEqual(record.apply_url, "https://apply.workable.com/acme/jobs/1")


if __name__ == "__main__":
    unittest.main()
