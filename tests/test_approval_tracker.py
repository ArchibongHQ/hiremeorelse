# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 3. AGPL-3.0.
"""Tests for tracker updates (PRD §10): vocabulary, transitions, dates."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers_p3 import make_fit

from approval.tracker_updates import (
    ALLOWED_TRANSITIONS,
    STATUSES,
    TrackerError,
    follow_up_date,
    mark_approved,
    mark_awaiting_approval,
    mark_manual_submission_required,
    mark_rejected,
    mark_submitted,
    new_tracker_row,
    set_ghost_risk,
    transition_status,
    validate_status,
)


def _walk(row, *statuses):
    for status in statuses:
        transition_status(row, status)
    return row


class TestVocabulary(unittest.TestCase):
    def test_statuses_match_p0_exactly(self):
        from hiremeorelse.models import STATUSES as P0_STATUSES

        self.assertEqual(STATUSES, tuple(P0_STATUSES))

    def test_statuses_match_prd(self):
        self.assertEqual(
            STATUSES,
            (
                "Discovered", "Gate Passed", "Ranked", "Tailoring",
                "Awaiting Approval", "Approved", "Submitted", "Interview",
                "Rejected", "Offer", "Withdrawn",
                "Manual Submission Required",
            ),
        )

    def test_unknown_status_refused(self):
        with self.assertRaises(TrackerError):
            validate_status("Applied")  # not in the vocabulary
        with self.assertRaises(TrackerError):
            validate_status("approved")  # case matters
        row = new_tracker_row(job_id="x")
        with self.assertRaises(TrackerError):
            transition_status(row, "Applied")

    def test_terminal_states_have_no_outgoing_transitions(self):
        for terminal in ("Rejected", "Offer", "Withdrawn"):
            self.assertEqual(ALLOWED_TRANSITIONS[terminal], ())


class TestTransitions(unittest.TestCase):
    def test_full_happy_path(self):
        row = new_tracker_row(job_id="lead-1", company="Acme")
        _walk(row, "Gate Passed", "Ranked", "Tailoring", "Awaiting Approval",
              "Approved")
        mark_submitted(row, today="2026-12-07")
        self.assertEqual(row["status"], "Submitted")
        _walk(row, "Interview", "Offer")
        self.assertEqual(row["status"], "Offer")

    def test_illegal_jump_refused(self):
        row = new_tracker_row(job_id="lead-1")
        with self.assertRaises(TrackerError) as ctx:
            transition_status(row, "Submitted")
        self.assertIn("illegal status transition", str(ctx.exception))
        self.assertEqual(row["status"], "Discovered")

    def test_no_transition_out_of_terminal_state(self):
        row = new_tracker_row(job_id="lead-1")
        _walk(row, "Gate Passed", "Ranked", "Tailoring", "Awaiting Approval")
        mark_rejected(row, reason="not a fit")
        with self.assertRaises(TrackerError):
            transition_status(row, "Approved")

    def test_manual_submission_required_then_submitted(self):
        row = new_tracker_row(job_id="lead-1")
        _walk(row, "Gate Passed", "Ranked", "Tailoring", "Awaiting Approval",
              "Approved")
        mark_manual_submission_required(row, reason="Tier C (Workable)")
        self.assertEqual(row["status"], "Manual Submission Required")
        mark_submitted(row, today="2026-12-08")
        self.assertEqual(row["status"], "Submitted")
        self.assertEqual(row["date_applied"], "2026-12-08")

    def test_reject_from_awaiting_approval_records_reason(self):
        row = new_tracker_row(job_id="lead-1")
        _walk(row, "Gate Passed", "Ranked", "Tailoring", "Awaiting Approval")
        mark_rejected(row, reason="salary too low")
        self.assertEqual(row["status"], "Rejected")
        assessment = json.loads(row["assessment_json"])
        self.assertEqual(assessment["gate_rejection_reason"], "salary too low")

    def test_ghost_risk_values_only(self):
        row = new_tracker_row(job_id="lead-1")
        set_ghost_risk(row, "Suspect")
        self.assertEqual(
            json.loads(row["assessment_json"])["ghost_job_risk"], "Suspect"
        )
        with self.assertRaises(TrackerError):
            set_ghost_risk(row, "High")


class TestAutoDates(unittest.TestCase):
    def test_date_applied_and_follow_up_auto(self):
        row = new_tracker_row(job_id="lead-1")
        _walk(row, "Gate Passed", "Ranked", "Tailoring", "Awaiting Approval",
              "Approved")
        mark_submitted(row, today="2026-12-07")
        self.assertEqual(row["date_applied"], "2026-12-07")
        self.assertEqual(row["follow_up_date"], "2026-12-14")  # +7 days
        self.assertEqual(row["last_update"], "2026-12-07")

    def test_follow_up_matches_p0_helper(self):
        from hiremeorelse.tracker import follow_up_date as p0_follow_up

        for applied in ("2026-12-07", "2026-01-31", "2026-02-28", "2024-02-29"):
            self.assertEqual(follow_up_date(applied), p0_follow_up(applied))

    def test_mark_submitted_records_materials(self):
        row = new_tracker_row(job_id="lead-1")
        _walk(row, "Gate Passed", "Ranked", "Tailoring", "Awaiting Approval",
              "Approved")
        mark_submitted(
            row, today="2026-12-07",
            resume_pdf="/docs/resume.pdf",
            resume_latex="/docs/resume.tex",
            cover_letter="/docs/cover.pdf",
        )
        materials = json.loads(row["materials_json"])
        self.assertEqual(materials["tailored_resume_pdf"], "/docs/resume.pdf")
        self.assertEqual(materials["tailored_resume_latex"], "/docs/resume.tex")
        self.assertEqual(materials["cover_letter"], "/docs/cover.pdf")

    def test_awaiting_approval_records_fit_breakdown(self):
        row = new_tracker_row(job_id="lead-1")
        _walk(row, "Gate Passed", "Ranked", "Tailoring")
        mark_awaiting_approval(row, fit_breakdown=make_fit().to_dict())
        assessment = json.loads(row["assessment_json"])
        self.assertEqual(assessment["fit_score"], 82.0)
        self.assertEqual(assessment["fit_breakdown"]["band"], "strong")


class TestNewRow(unittest.TestCase):
    def test_new_row_has_20_columns(self):
        row = new_tracker_row(job_id="lead-1")
        self.assertEqual(len(row), 20)
        self.assertEqual(row["status"], "Discovered")
        self.assertFalse(row["resume_via_form"])
        self.assertEqual(row["date_applied"], "")
        self.assertEqual(row["follow_up_date"], "")

    def test_new_row_columns_match_p0_schema(self):
        from hiremeorelse.db import TRACKER_COLUMNS

        row = new_tracker_row(job_id="lead-1")
        self.assertEqual(sorted(row.keys()), sorted(TRACKER_COLUMNS))


if __name__ == "__main__":
    unittest.main()
