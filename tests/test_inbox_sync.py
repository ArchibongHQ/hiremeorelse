# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — forwarded-email inbox sync tests. AGPL-3.0.
"""Tests for heartbeat.inbox_sync (PRD §10; audit gap G2) and the
sidecar inbox endpoints. No live network, no live Gmail anywhere:
emails are plain strings, the tracker is a temp SQLite file."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from heartbeat.inbox_sync import (
    InboxProposalStore,
    InboxSyncError,
    apply_proposal,
    classify_email,
    extract_interview_datetime,
    match_tracker_row,
    parse_forwarded_email,
    propose_updates,
    silence_spotted,
)

import hiremeorelse.db as dbmod

try:
    import fastapi  # noqa: F401
    from fastapi.testclient import TestClient
    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False

if HAS_FASTAPI:
    from hiremeorelse.sidecar import SidecarState, create_app

CONFIRMATION = """From: Acme Careers <careers@acme.com>
Subject: Your application has been received — Software Engineer, Backend
Date: Mon, 8 Dec 2026 09:00:00 +0100

Hi Ada,

Thank you for applying for the Software Engineer, Backend role at Acme Corp.
Your application has been received and is under review.

Acme hiring team
"""

INTERVIEW = """From: Acme Careers <careers@acme.com>
Subject: Interview invitation — Software Engineer, Backend
Date: Tue, 9 Dec 2026 10:00:00 +0100

Hi Ada,

We would like to invite you to an interview for the Software Engineer,
Backend role at Acme Corp on Monday, 15 December 2026 at 10:00.

Best,
Acme hiring team
"""

INTERVIEW_NO_DATE = """From: Acme Careers <careers@acme.com>
Subject: Interview invitation — Software Engineer, Backend

Hi Ada,

We would like to invite you to an interview for the Software Engineer,
Backend role at Acme Corp. Please reply with your availability.

Best,
Acme hiring team
"""

REJECTION = """From: Acme Careers <careers@acme.com>
Subject: Your application — Software Engineer, Backend

Hi Ada,

Thank you for applying for the Software Engineer, Backend role at Acme Corp.
We regret to inform you that we will not be proceeding with your application.

Acme hiring team
"""

OFFER = """From: Acme Careers <careers@acme.com>
Subject: Offer of employment — Software Engineer, Backend

Hi Ada,

We are pleased to offer you the Software Engineer, Backend role at Acme Corp.

Acme hiring team
"""

NEWSLETTER = """From: Acme News <news@acme.com>
Subject: Our December product update

Hi Ada,

Here is what shipped this month at Acme Corp.
"""


def _row(job_id="lead-001", company="Acme Corp",
         title="Software Engineer, Backend", status="Approved",
         last_update="2026-12-01", date_applied="2026-12-01"):
    return {"job_id": job_id, "company": company, "position_title": title,
            "status": status, "last_update": last_update,
            "date_applied": date_applied, "assessment_json": "{}",
            "notes": ""}


class TestParseForwardedEmail(unittest.TestCase):
    def test_headers_parsed(self):
        email = parse_forwarded_email(CONFIRMATION)
        self.assertEqual(email.sender, "Acme Careers <careers@acme.com>")
        self.assertIn("application has been received", email.subject)
        self.assertIn("Thank you for applying", email.snippet)

    def test_plain_text_without_headers_is_body(self):
        email = parse_forwarded_email("Thank you for applying to Acme Corp.")
        self.assertEqual(email.sender, "")
        self.assertIn("Thank you for applying", email.snippet)

    def test_snippet_capped(self):
        email = parse_forwarded_email("From: x@y.z\nSubject: s\n\n" + "word " * 100)
        self.assertLessEqual(len(email.snippet), 200)


class TestClassifyEmail(unittest.TestCase):
    def test_confirmation(self):
        kind, confidence, _ = classify_email(parse_forwarded_email(CONFIRMATION))
        self.assertEqual((kind, confidence), ("confirmation", "high"))

    def test_interview_with_date_is_high_confidence(self):
        kind, confidence, reason = classify_email(parse_forwarded_email(INTERVIEW))
        self.assertEqual((kind, confidence), ("interview", "high"))
        self.assertIn("2026-12-15T10:00", reason)

    def test_interview_without_date_is_low_confidence(self):
        kind, confidence, _ = classify_email(parse_forwarded_email(INTERVIEW_NO_DATE))
        self.assertEqual((kind, confidence), ("interview", "low"))

    def test_rejection_beats_confirmation_phrasing(self):
        # The rejection also says "thank you for applying" — the
        # stronger signal must win.
        kind, confidence, _ = classify_email(parse_forwarded_email(REJECTION))
        self.assertEqual((kind, confidence), ("rejection", "high"))

    def test_offer(self):
        kind, confidence, _ = classify_email(parse_forwarded_email(OFFER))
        self.assertEqual((kind, confidence), ("offer", "high"))

    def test_newsletter_is_other(self):
        kind, confidence, _ = classify_email(parse_forwarded_email(NEWSLETTER))
        self.assertEqual((kind, confidence), ("other", "low"))


class TestExtractInterviewDatetime(unittest.TestCase):
    def test_iso(self):
        self.assertEqual(
            extract_interview_datetime("Call on 2026-12-15T14:30 please"),
            "2026-12-15T14:30")

    def test_day_month_year(self):
        self.assertEqual(
            extract_interview_datetime(
                "on Monday, 15 December 2026 at 10:00"),
            "2026-12-15T10:00")

    def test_month_day_year_pm(self):
        self.assertEqual(
            extract_interview_datetime(
                "December 15, 2026 at 2:30 PM"),
            "2026-12-15T14:30")

    def test_unparseable_is_none(self):
        self.assertIsNone(extract_interview_datetime("next Tuesday morning"))


class TestMatchTrackerRow(unittest.TestCase):
    def test_domain_match(self):
        row = match_tracker_row(parse_forwarded_email(CONFIRMATION),
                                [_row()])
        self.assertIsNotNone(row)
        self.assertEqual(row["job_id"], "lead-001")

    def test_no_company_evidence_is_no_match(self):
        row = match_tracker_row(
            parse_forwarded_email(CONFIRMATION),
            [_row(company="Globex Inc")])
        self.assertIsNone(row)

    def test_ambiguous_tie_is_no_match(self):
        rows = [_row(job_id="lead-001"), _row(job_id="lead-002")]
        row = match_tracker_row(parse_forwarded_email(CONFIRMATION), rows)
        self.assertIsNone(row)


class TestProposeUpdates(unittest.TestCase):
    def test_confirmation_approved_to_submitted(self):
        proposals, skipped = propose_updates(
            parse_forwarded_email(CONFIRMATION), [_row()],
            today=date(2026, 12, 8))
        self.assertEqual(skipped, [])
        self.assertEqual(len(proposals), 1)
        p = proposals[0]
        self.assertEqual((p.proposed_status, p.kind), ("Submitted", "confirmation"))
        self.assertFalse(p.needs_review)
        self.assertEqual(p.blocked, "")
        self.assertIn("careers@acme.com", p.citation["sender"])

    def test_interview_carries_the_date(self):
        proposals, _ = propose_updates(
            parse_forwarded_email(INTERVIEW),
            [_row(status="Submitted")], today=date(2026, 12, 8))
        self.assertEqual(len(proposals), 1)
        p = proposals[0]
        self.assertEqual(p.proposed_status, "Interview")
        self.assertEqual(p.interview_at, "2026-12-15T10:00")
        self.assertFalse(p.needs_review)

    def test_interview_without_date_needs_review_but_applies(self):
        proposals, _ = propose_updates(
            parse_forwarded_email(INTERVIEW_NO_DATE),
            [_row(status="Submitted")], today=date(2026, 12, 8))
        self.assertEqual(len(proposals), 1)
        p = proposals[0]
        self.assertTrue(p.needs_review)
        self.assertEqual(p.blocked, "")  # User confirms, then it applies.
        self.assertEqual(p.interview_at, "")

    def test_late_confirmation_cannot_move_interview_backwards(self):
        proposals, _ = propose_updates(
            parse_forwarded_email(CONFIRMATION),
            [_row(status="Interview")], today=date(2026, 12, 8))
        self.assertEqual(len(proposals), 1)
        p = proposals[0]
        self.assertTrue(p.needs_review)
        self.assertNotEqual(p.blocked, "")

    def test_rejection_after_offer_is_the_one_override(self):
        proposals, _ = propose_updates(
            parse_forwarded_email(REJECTION),
            [_row(status="Offer")], today=date(2026, 12, 8))
        self.assertEqual(len(proposals), 1)
        self.assertEqual(proposals[0].proposed_status, "Rejected")
        self.assertEqual(proposals[0].blocked, "")

    def test_confirmation_after_offer_is_skipped(self):
        _, skipped = propose_updates(
            parse_forwarded_email(CONFIRMATION),
            [_row(status="Offer")], today=date(2026, 12, 8))
        self.assertEqual(len(skipped), 1)
        self.assertIn("Offer", skipped[0])

    def test_already_submitted_confirmation_is_skipped(self):
        _, skipped = propose_updates(
            parse_forwarded_email(CONFIRMATION),
            [_row(status="Submitted")], today=date(2026, 12, 8))
        self.assertEqual(len(skipped), 1)

    def test_unclassifiable_email_is_blocked_review(self):
        proposals, _ = propose_updates(
            parse_forwarded_email(NEWSLETTER), [_row()],
            today=date(2026, 12, 8))
        self.assertEqual(len(proposals), 1)
        self.assertTrue(proposals[0].needs_review)
        self.assertNotEqual(proposals[0].blocked, "")

    def test_no_match_is_blocked_review(self):
        proposals, _ = propose_updates(
            parse_forwarded_email(CONFIRMATION), [],
            today=date(2026, 12, 8))
        self.assertEqual(len(proposals), 1)
        self.assertNotEqual(proposals[0].blocked, "")


class TestApplyProposal(unittest.TestCase):
    def setUp(self):
        self.conn = dbmod.connect(":memory:")
        dbmod.init_db(self.conn)
        self.conn.execute(
            "INSERT INTO leads(id, title, company, source, apply_url)"
            " VALUES ('lead-001', 'Software Engineer, Backend',"
            " 'Acme Corp', 'Greenhouse', 'https://example.com/j/1')")
        self.conn.execute(
            "INSERT INTO tracker(job_id, position_title, company, status,"
            " date_applied, last_update, assessment_json, notes)"
            " VALUES ('lead-001', 'Software Engineer, Backend',"
            " 'Acme Corp', 'Approved', '2026-12-01', '2026-12-01', '{}', '')")
        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def _proposal(self, **overrides):
        base = {"proposal_id": "abc123", "job_id": "lead-001",
                "kind": "confirmation", "proposed_status": "Submitted",
                "interview_at": "", "needs_review": False, "blocked": "",
                "status": "pending",
                "citation": {"sender": "careers@acme.com",
                             "subject": "Your application has been received",
                             "snippet": "Thank you for applying"}}
        base.update(overrides)
        return base

    def test_apply_confirmation(self):
        result = apply_proposal(self.conn, self._proposal(),
                                today=date(2026, 12, 8))
        self.assertTrue(result["applied"])
        self.assertEqual((result["from"], result["to"]),
                         ("Approved", "Submitted"))
        row = self.conn.execute(
            "SELECT status, last_update, notes FROM tracker"
            " WHERE job_id='lead-001'").fetchone()
        self.assertEqual(row[0], "Submitted")
        self.assertEqual(row[1], "2026-12-08")
        self.assertIn("careers@acme.com", row[2])

    def test_apply_interview_from_submitted_stores_the_date(self):
        self.conn.execute(
            "UPDATE tracker SET status='Submitted' WHERE job_id='lead-001'")
        self.conn.commit()
        result = apply_proposal(
            self.conn, self._proposal(kind="interview",
                                      proposed_status="Interview",
                                      interview_at="2026-12-15T10:00"),
            today=date(2026, 12, 8))
        self.assertTrue(result["applied"])
        self.assertEqual(result["interview_at"], "2026-12-15T10:00")
        assessment = json.loads(self.conn.execute(
            "SELECT assessment_json FROM tracker WHERE job_id='lead-001'"
        ).fetchone()[0])
        self.assertEqual(assessment.get("interview_at"), "2026-12-15T10:00")

    def test_apply_blocked_proposal_refused(self):
        with self.assertRaises(InboxSyncError):
            apply_proposal(self.conn, self._proposal(blocked="no match"))

    def test_apply_offer_to_rejected_override(self):
        self.conn.execute(
            "UPDATE tracker SET status='Offer' WHERE job_id='lead-001'")
        self.conn.commit()
        result = apply_proposal(
            self.conn, self._proposal(kind="rejection",
                                      proposed_status="Rejected"),
            today=date(2026, 12, 8))
        self.assertTrue(result["applied"])
        self.assertEqual(result["to"], "Rejected")

    def test_apply_illegal_move_refused(self):
        # Approved -> Interview skips the pipeline; the guard refuses.
        with self.assertRaises(InboxSyncError):
            apply_proposal(
                self.conn, self._proposal(kind="interview",
                                          proposed_status="Interview"),
                today=date(2026, 12, 8))


class TestSilenceSpotted(unittest.TestCase):
    def test_three_week_quiet_flagged(self):
        rows = silence_spotted(
            [_row(status="Submitted", last_update="2026-11-10")],
            today=date(2026, 12, 8))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["days_quiet"], 28)

    def test_recent_submitted_not_flagged(self):
        rows = silence_spotted(
            [_row(status="Submitted", last_update="2026-12-01")],
            today=date(2026, 12, 8))
        self.assertEqual(rows, [])

    def test_interview_not_flagged(self):
        rows = silence_spotted(
            [_row(status="Interview", last_update="2026-11-01")],
            today=date(2026, 12, 8))
        self.assertEqual(rows, [])


class TestInboxProposalStore(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = InboxProposalStore(Path(tmp) / "inbox_proposals.json")
            proposals, _ = propose_updates(
                parse_forwarded_email(CONFIRMATION), [_row()],
                today=date(2026, 12, 8))
            store.add_many(proposals)
            self.assertEqual(len(store.pending()), 1)
            decided = store.decide(proposals[0].proposal_id, "approved")
            self.assertEqual(decided["status"], "approved")
            self.assertEqual(store.pending(), [])
            with self.assertRaises(InboxSyncError):
                store.decide(proposals[0].proposal_id, "approved")


@unittest.skipUnless(HAS_FASTAPI, "FastAPI not installed (sidecar extra)")
class TestInboxEndpoints(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.state = SidecarState(
            db_path=tmp / "test.db", data_dir=tmp / "data")
        self.client = TestClient(create_app(self.state))
        conn = self.state.connect()
        conn.execute(
            "INSERT INTO leads(id, title, company, source, apply_url)"
            " VALUES ('lead-001', 'Software Engineer, Backend',"
            " 'Acme Corp', 'Greenhouse', 'https://example.com/j/1')")
        conn.execute(
            "INSERT INTO tracker(job_id, position_title, company, status,"
            " date_applied, last_update, assessment_json, notes)"
            " VALUES ('lead-001', 'Software Engineer, Backend',"
            " 'Acme Corp', 'Approved', '2026-12-01', '2026-12-01', '{}', '')")
        conn.commit()
        conn.close()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_ingest_then_approve(self):
        r = self.client.post("/api/v1/inbox/ingest",
                             json={"raw": CONFIRMATION})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(r.json()["proposals"]), 1)
        proposal_id = r.json()["proposals"][0]["proposal_id"]
        r = self.client.post(f"/api/v1/inbox/proposals/{proposal_id}/approve")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["to"], "Submitted")
        rows = self.client.get("/api/v1/tracker").json()
        self.assertEqual(rows[0]["status"], "Submitted")

    def test_approve_blocked_proposal_is_409(self):
        r = self.client.post("/api/v1/inbox/ingest",
                             json={"raw": NEWSLETTER})
        self.assertEqual(r.status_code, 200, r.text)
        proposal_id = r.json()["proposals"][0]["proposal_id"]
        r = self.client.post(f"/api/v1/inbox/proposals/{proposal_id}/approve")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "proposal_blocked")

    def test_silence_endpoint(self):
        r = self.client.get("/api/v1/inbox/silence")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json(), [])


if __name__ == "__main__":
    unittest.main()
