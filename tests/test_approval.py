# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 3. AGPL-3.0.
"""Tests for the approval card + queue (PRD §8)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers_p3 import make_approved_card, make_card, make_fit, verified_badge

from approval.approval import (
    ApprovalCard,
    ApprovalQueue,
    BatchApprovalError,
    FitBreakdown,
    VerificationBadge,
    cost_for_application,
    diff_from_p2,
    fit_breakdown_from_p1,
    posting_age_text,
    verification_badge_from_p2,
)


class TestApprovalCardActions(unittest.TestCase):
    def test_approve_pending_card(self):
        card = make_card()
        decision = card.approve()
        self.assertEqual(card.status, "approved")
        self.assertEqual(decision.decision, "approved")
        self.assertEqual(decision.card_id, card.card_id)
        self.assertTrue(decision.decided_at)

    def test_approve_twice_refused(self):
        card = make_card()
        card.approve()
        with self.assertRaises(ValueError):
            card.approve()

    def test_reject_with_reason(self):
        card = make_card()
        decision = card.reject("role is not a fit after all")
        self.assertEqual(card.status, "rejected")
        self.assertEqual(card.rejection_reason, "role is not a fit after all")
        self.assertEqual(decision.reason, "role is not a fit after all")

    def test_reject_without_reason_allowed(self):
        card = make_card()
        card.reject()
        self.assertEqual(card.status, "rejected")
        self.assertEqual(card.rejection_reason, "")

    def test_edit_returns_latex_sources(self):
        card = make_card()
        sources = card.edit()
        self.assertEqual(sources["resume_latex"], "\\documentclass{article} resume")
        self.assertEqual(sources["cover_letter_latex"], "\\documentclass{article} letter")
        self.assertEqual(card.status, "pending")  # edit does not decide

    def test_edit_after_decision_refused(self):
        card = make_approved_card()
        with self.assertRaises(ValueError):
            card.edit()

    def test_approve_refused_when_verification_failed(self):
        badge = VerificationBadge(
            passed=False,
            text="Verification failed: first_line_is_name: first substantial "
            "line is 'Curriculum Vitae', expected 'Peter Archibong'",
            failed_assertions=["first_line_is_name"],
        )
        card = make_card(verification=badge)
        with self.assertRaises(ValueError) as ctx:
            card.approve()
        self.assertIn("Verification failed", str(ctx.exception))
        self.assertEqual(card.status, "pending")

    def test_approve_refused_when_no_verification_badge(self):
        # Review fix (7 Dec 2026): a card with NO badge at all used to be
        # approvable. No badge means P2 verification never ran.
        card = make_card()
        card.verification = None
        with self.assertRaises(ValueError) as ctx:
            card.approve()
        self.assertIn("no verification badge", str(ctx.exception))
        self.assertEqual(card.status, "pending")

    def test_simulated_verification_badge_says_so(self):
        # Review fix (7 Dec 2026): a passed badge claimed "PDF verified"
        # even when no PDF was compiled (simulated extraction).
        from tailoring.pipeline import TailoringPackage

        badge = verification_badge_from_p2(TailoringPackage(
            status="ready_for_approval", verification_passed=True,
            compiled=False, compile_tool="none",
        ))
        self.assertTrue(badge.passed)
        self.assertNotIn("PDF verified", badge.text)
        self.assertIn("simulated extraction", badge.text)
        compiled_badge = verification_badge_from_p2(TailoringPackage(
            status="ready_for_approval", verification_passed=True,
            compiled=True, compile_tool="pdflatex",
        ))
        self.assertEqual(compiled_badge.text, "PDF verified for ATS text extraction")

    def test_job_summary_shape(self):
        card = make_card()
        summary = card.job_summary()
        self.assertEqual(summary["company"], "Acme Corp")
        self.assertEqual(summary["title"], "Software Engineer")
        self.assertEqual(summary["location"], "Lagos, Nigeria")
        self.assertEqual(
            summary["source_url"], "https://boards.greenhouse.io/acme/jobs/123"
        )
        self.assertEqual(summary["date_posted"], "2026-12-06")
        self.assertIn("posting_age", summary)

    def test_posting_age_text(self):
        from datetime import datetime, timezone

        now = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
        self.assertEqual(posting_age_text("2026-12-07T06:00:00+00:00", now), "6h ago")
        self.assertEqual(posting_age_text("2026-12-04", now), "3d ago")
        self.assertEqual(posting_age_text("", now), "undated")
        self.assertEqual(posting_age_text("not-a-date", now), "undated")

    def test_update_materials_resets_diff_viewed(self):
        card = make_card()
        card.mark_diff_viewed()
        self.assertTrue(card.diff_viewed)
        card.update_materials(diff={"added": [], "removed": [], "moved": [],
                                    "modified": [], "summary_before": "a",
                                    "summary_after": "b", "summary_changed": True,
                                    "keyword_coverage_pct": 90.0,
                                    "counts": {"added": 0, "removed": 0,
                                               "moved": 0, "modified": 0}})
        self.assertFalse(card.diff_viewed)  # new diff must be reviewed again

    def test_negative_cost_refused(self):
        with self.assertRaises(ValueError):
            ApprovalCard(card_id="x", company="c", title="t", cost_usd=-1.0)


class TestBatchApproval(unittest.TestCase):
    def _two_cards(self):
        queue = ApprovalQueue()
        a, b = make_card("lead-a"), make_card("lead-b")
        queue.add(a)
        queue.add(b)
        return queue, a, b

    def test_batch_approve_after_diffs_reviewed(self):
        queue, a, b = self._two_cards()
        a.mark_diff_viewed()
        b.mark_diff_viewed()
        decisions = queue.approve_batch(["lead-a", "lead-b"])
        self.assertEqual([d.decision for d in decisions], ["approved", "approved"])
        self.assertEqual(a.status, "approved")
        self.assertEqual(b.status, "approved")

    def test_batch_approve_refused_when_diff_not_viewed(self):
        queue, a, b = self._two_cards()
        a.mark_diff_viewed()  # b not viewed
        with self.assertRaises(BatchApprovalError) as ctx:
            queue.approve_batch(["lead-a", "lead-b"])
        self.assertIn("lead-b", ctx.exception.problems)
        self.assertIn("diff has not been reviewed", ctx.exception.problems["lead-b"])
        # Whole batch refused: NO partial approvals.
        self.assertEqual(a.status, "pending")
        self.assertEqual(b.status, "pending")

    def test_batch_approve_refused_for_failed_verification(self):
        queue, a, b = self._two_cards()
        a.mark_diff_viewed()
        b.mark_diff_viewed()
        b.verification = VerificationBadge(passed=False, text="Verification failed: x")
        with self.assertRaises(BatchApprovalError) as ctx:
            queue.approve_batch(["lead-a", "lead-b"])
        self.assertIn("lead-b", ctx.exception.problems)
        self.assertEqual(a.status, "pending")

    def test_batch_approve_unknown_card_reported(self):
        queue, a, b = self._two_cards()
        a.mark_diff_viewed()
        with self.assertRaises(BatchApprovalError) as ctx:
            queue.approve_batch(["lead-a", "lead-missing"])
        self.assertIn("lead-missing", ctx.exception.problems)
        self.assertEqual(a.status, "pending")


class TestQueueIndependence(unittest.TestCase):
    def test_pending_is_first_class_not_error(self):
        queue = ApprovalQueue()
        queue.add(make_card("lead-1"))
        queue.add(make_card("lead-2"))
        queue.add(make_card("lead-3"))
        self.assertEqual(len(queue.pending()), 3)
        queue.get("lead-1").approve()
        # Approving one does not touch the others.
        self.assertEqual(len(queue.pending()), 2)
        self.assertEqual(queue.get("lead-2").status, "pending")

    def test_duplicate_card_refused(self):
        queue = ApprovalQueue()
        queue.add(make_card("lead-1"))
        with self.assertRaises(ValueError):
            queue.add(make_card("lead-1"))


class TestP1P2Interfaces(unittest.TestCase):
    def test_fit_breakdown_from_real_p1_fit_score(self):
        from discovery.ranking import FitScore

        fit = FitScore(
            lead_id="lead-001",
            total=82.5,
            band="strong",
            dimensions={"role": 12.0, "stack": 16.0, "proof": 14.0,
                        "seniority": 20.0, "logistics": 9.0, "semantic": 11.0},
            caps_applied=["thin_68"],
            matched_skills=["python"],
            missing_skills=["go"],
        )
        breakdown = fit_breakdown_from_p1(fit)
        self.assertIsInstance(breakdown, FitBreakdown)
        self.assertEqual(breakdown.total, 82.5)
        self.assertEqual(breakdown.band, "strong")
        self.assertEqual(breakdown.caps_applied, ["thin_68"])
        self.assertEqual(breakdown.dimensions["stack"], 16.0)

    def test_fit_breakdown_from_dict(self):
        breakdown = fit_breakdown_from_p1({"total": 61.0, "band": "plausible"})
        self.assertEqual(breakdown.total, 61.0)
        self.assertEqual(breakdown.dimensions, {})

    def test_fit_breakdown_without_total_refused(self):
        with self.assertRaises(ValueError):
            fit_breakdown_from_p1({"band": "strong"})

    def test_diff_from_real_p2_resume_diff(self):
        from tailoring.diff import BulletChange, ResumeDiff

        diff = ResumeDiff(
            added=[BulletChange("added", after="Built X with Python")],
            moved=[BulletChange("moved", before="Did Y", after="Did Y",
                                detail="position 3 -> 0")],
            summary_before="Engineer",
            summary_after="Engineer, Python-focused",
            keyword_coverage_pct=88.0,
        )
        out = diff_from_p2(diff)
        self.assertEqual(out["counts"]["added"], 1)
        self.assertEqual(out["counts"]["moved"], 1)
        self.assertTrue(out["summary_changed"])
        self.assertEqual(out["keyword_coverage_pct"], 88.0)

    def test_diff_none_is_empty_not_invented(self):
        out = diff_from_p2(None)
        self.assertEqual(out["counts"], {"added": 0, "removed": 0,
                                         "moved": 0, "modified": 0})

    def test_badge_from_real_p2_package_verified(self):
        from tailoring.pipeline import TailoringPackage

        pkg = TailoringPackage(status="ready_for_approval", compiled=True,
                               compile_tool="pdflatex",
                               verification_passed=True)
        badge = verification_badge_from_p2(pkg)
        self.assertTrue(badge.passed)
        self.assertEqual(badge.text, "PDF verified for ATS text extraction")

    def test_badge_from_real_p2_package_failed_names_reason(self):
        from tailoring.pipeline import TailoringPackage

        pkg = TailoringPackage(
            status="manual_review",
            verification_passed=False,
            verification_detail=[
                {"name": "first_line_is_name", "passed": False,
                 "detail": "first substantial line is 'CV', expected 'Peter'"},
                {"name": "no_cid_artifacts", "passed": True, "detail": ""},
            ],
        )
        badge = verification_badge_from_p2(pkg)
        self.assertFalse(badge.passed)
        self.assertIn("first_line_is_name", badge.text)
        self.assertIn("CV", badge.text)

    def test_cost_from_p0_ledger_records(self):
        from hiremeorelse.llm import CostLedger, LLMResponse

        ledger = CostLedger(daily_budget_usd=5.0)
        ledger.record(LLMResponse(text="x", model="m", provider="p",
                                  cost_usd=0.02))
        ledger.record(LLMResponse(text="y", model="m", provider="p",
                                  cost_usd=0.026, cost_unknown=True))
        # CLI records carry cost 0.0; the sum is the API spend only.
        self.assertAlmostEqual(cost_for_application(ledger.records), 0.046)


if __name__ == "__main__":
    unittest.main()
