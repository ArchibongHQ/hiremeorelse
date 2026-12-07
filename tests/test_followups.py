# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 4 MCP Server + Heartbeat. AGPL-3.0.
"""Follow-up tests: 10-day quiet, max 2 drafts, drafts only (never
sends), deterministic text."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers_p4 import iso  # noqa: E402
from heartbeat.followups import (  # noqa: E402
    MAX_DRAFTS_PER_APPLICATION,
    QUIET_DRAFT_DAYS,
    DraftStore,
    FollowUpError,
    create_draft,
    due_follow_ups,
    generate_draft,
    is_quiet_for_draft,
)


def submitted_row(job_id="job-1", days_quiet=12, **overrides):
    row = {
        "job_id": job_id,
        "position_title": "Python Developer",
        "company": "Acme",
        "status": "Submitted",
        "date_applied": iso(days_quiet),
        "last_update": iso(days_quiet),
        "contacts_json": json.dumps({"contact_1": "Ada Lovelace"}),
    }
    row.update(overrides)
    return row


class TestQuietRule(unittest.TestCase):
    def test_nine_days_not_due(self):
        self.assertFalse(is_quiet_for_draft(submitted_row(days_quiet=9)))

    def test_ten_days_due(self):
        self.assertTrue(is_quiet_for_draft(submitted_row(days_quiet=10)))

    def test_non_submitted_never_due(self):
        row = submitted_row(days_quiet=30, status="Interview")
        self.assertFalse(is_quiet_for_draft(row))
        row = submitted_row(days_quiet=30, status="Awaiting Approval")
        self.assertFalse(is_quiet_for_draft(row))

    def test_undated_never_due(self):
        row = submitted_row(days_quiet=30, last_update="", date_applied="")
        self.assertFalse(is_quiet_for_draft(row))

    def test_quiet_constant_is_ten(self):
        self.assertEqual(QUIET_DRAFT_DAYS, 10)


class TestDraftCap(unittest.TestCase):
    def test_max_two_drafts(self):
        self.assertEqual(MAX_DRAFTS_PER_APPLICATION, 2)
        with tempfile.TemporaryDirectory() as tmp:
            store = DraftStore(Path(tmp) / "drafts.json")
            row = submitted_row()
            first = create_draft(row, store)
            self.assertEqual(first.draft_no, 1)
            second = create_draft(row, store)
            self.assertEqual(second.draft_no, 2)
            with self.assertRaises(FollowUpError) as cm:
                create_draft(row, store)
            self.assertIn("max 2", str(cm.exception))
            self.assertEqual(store.draft_count("job-1"), 2)

    def test_due_list_excludes_at_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = DraftStore(Path(tmp) / "drafts.json")
            capped = submitted_row(job_id="capped", days_quiet=15)
            create_draft(capped, store)
            create_draft(capped, store)
            due, at_cap = due_follow_ups(
                [capped, submitted_row(job_id="fresh", days_quiet=12)],
                store,
            )
            self.assertEqual([r["job_id"] for r in due], ["fresh"])
            self.assertEqual(at_cap, ["capped"])

    def test_not_quiet_refuses_draft(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = DraftStore(Path(tmp) / "drafts.json")
            with self.assertRaises(FollowUpError):
                create_draft(submitted_row(days_quiet=5), store)
            self.assertEqual(store.all_drafts(), [])


class TestDraftContent(unittest.TestCase):
    def test_deterministic_text(self):
        row = submitted_row()
        first = generate_draft(row, 1)
        second = generate_draft(row, 1)
        self.assertEqual(first.body, second.body)
        self.assertEqual(first.subject, second.subject)

    def test_uses_tracker_data_only(self):
        row = submitted_row()
        draft = generate_draft(row, 1)
        self.assertIn("Acme", draft.body)
        self.assertIn("Python Developer", draft.body)
        self.assertIn("Ada Lovelace", draft.body)
        self.assertIn(row["date_applied"], draft.body)
        self.assertEqual(draft.status, "draft")
        self.assertIn("Draft only", draft.body)
        self.assertIn("Nothing has been sent", draft.body)

    def test_no_contact_falls_back_to_hiring_team(self):
        row = submitted_row(contacts_json="{}")
        draft = generate_draft(row, 1)
        self.assertIn("Hi Hiring team,", draft.body)
        self.assertEqual(draft.to, "")

    def test_drafts_are_stored_not_sent(self):
        # The module has no send path at all: no SMTP, socket, or
        # HTTP client import, and drafts land in a JSON file.
        import heartbeat.followups as followups

        source = Path(followups.__file__).read_text()
        for forbidden in ("smtplib", "socket", "urllib", "requests",
                          "send_message", "sendmail"):
            self.assertNotIn(forbidden, source)
        with tempfile.TemporaryDirectory() as tmp:
            store = DraftStore(Path(tmp) / "drafts.json")
            create_draft(submitted_row(), store)
            saved = json.loads((Path(tmp) / "drafts.json").read_text())
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0]["status"], "draft")
            self.assertEqual(saved[0]["job_id"], "job-1")


if __name__ == "__main__":
    unittest.main()
