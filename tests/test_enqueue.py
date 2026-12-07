# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — pipeline -> queue enqueue tests. AGPL-3.0.
"""Pipeline packages actually reach the approval queue (Phase 3
approval wiring, 7 Dec 2026). Before this, the P2 pipeline produced
``ready_for_approval`` packages and nothing enqueued them — the queue
stayed empty in production.

Stdlib only; no FastAPI, no live network.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from approval.approval import ApprovalQueue  # noqa: E402
from approval.enqueue import (  # noqa: E402
    EnqueueRefused,
    build_card_from_package,
    card_from_payload,
    enqueue_package,
)


def _package(status: str = "ready_for_approval") -> dict:
    return {
        "status": status,
        "resume_latex": "\\documentclass{article} tailored",
        "cover_letter_latex": "\\documentclass{letter} Dear team, ...",
        "diff": {
            "added": [{"kind": "bullet", "before": "", "after": "Led X",
                       "detail": "Led X"}],
            "removed": [], "moved": [], "modified": [],
            "summary_before": "Old summary", "summary_after": "New summary",
            "keyword_coverage_pct": 88.0,
        },
        "verification_passed": True,
        "verification_detail": [],
        "compiled": False,
        "compile_tool": "none",
        "reasons": ["no LaTeX compiler on this host; verification ran "
                    "on simulated extraction, not a real PDF"],
    }


def _lead() -> dict:
    return {
        "card_id": "lead-200",
        "company": "Acme",
        "title": "Backend Engineer",
        "location": "Remote (Nigeria)",
        "work_mode": "remote",
        "source": "greenhouse",
        "source_url": "https://boards.greenhouse.io/acme/jobs/1",
        "date_posted": "2026-12-07",
        "fit": {
            "total": 82.0, "band": "strong",
            "dimensions": {"role": 12.0, "stack": 16.0, "proof": 14.0,
                           "seniority": 20.0, "logistics": 9.0,
                           "semantic": 11.0},
        },
    }


class TestEnqueue(unittest.TestCase):
    def test_ready_package_builds_card_with_cost_and_badge(self) -> None:
        card = build_card_from_package(
            **_lead(), package=_package(),
            cost_records=[{"cost_usd": 0.03}, {"cost_usd": 0.016}],
        )
        self.assertEqual(card.card_id, "lead-200")
        self.assertEqual(card.status, "pending")
        self.assertTrue(card.verification.passed)
        self.assertEqual(card.cost_usd, 0.046)
        self.assertEqual(card.fit.total, 82.0)
        self.assertEqual(card.diff["counts"]["added"], 1)
        self.assertEqual(card.resume_latex, "\\documentclass{article} tailored")
        # Cover-letter preview falls back to the LaTeX rendered as text.
        self.assertIn("Dear team", card.cover_letter_preview)

    def test_manual_review_package_is_refused(self) -> None:
        with self.assertRaises(EnqueueRefused):
            build_card_from_package(
                **_lead(), package=_package("manual_review"))

    def test_failed_package_is_refused(self) -> None:
        with self.assertRaises(EnqueueRefused):
            build_card_from_package(**_lead(), package=_package("failed"))

    def test_refusal_names_the_reason(self) -> None:
        package = _package("manual_review")
        package["reasons"] = ["manual review: keyword coverage 40%"]
        try:
            build_card_from_package(**_lead(), package=package)
        except EnqueueRefused as exc:
            self.assertIn("keyword coverage", str(exc))
        else:
            self.fail("EnqueueRefused not raised")

    def test_cli_cost_records_contribute_nothing(self) -> None:
        # CLI-backend records carry cost_usd 0.0 / cost_unknown — they
        # are never counted as API spend.
        card = build_card_from_package(
            **_lead(), package=_package(),
            cost_records=[{"cost_usd": 0.0, "cost_unknown": True}],
        )
        self.assertEqual(card.cost_usd, 0.0)

    def test_enqueue_package_adds_to_queue(self) -> None:
        queue = ApprovalQueue()
        card = enqueue_package(queue, **_lead(), package=_package())
        self.assertEqual(queue.get("lead-200"), card)
        self.assertEqual(len(queue.pending()), 1)

    def test_enqueue_twice_is_a_duplicate(self) -> None:
        queue = ApprovalQueue()
        enqueue_package(queue, **_lead(), package=_package())
        with self.assertRaises(ValueError):
            enqueue_package(queue, **_lead(), package=_package())

    def test_card_from_payload_maps_http_shape(self) -> None:
        payload = {
            "lead": _lead(),
            "package": _package(),
            "cost_records": [{"cost_usd": 0.046}],
        }
        card = card_from_payload(payload)
        self.assertEqual(card.card_id, "lead-200")
        self.assertEqual(card.cost_usd, 0.046)
        self.assertEqual(card.source_url,
                         "https://boards.greenhouse.io/acme/jobs/1")

    def test_card_from_payload_accepts_id_alias(self) -> None:
        lead = _lead()
        lead["id"] = lead.pop("card_id")
        card = card_from_payload({"lead": lead, "package": _package()})
        self.assertEqual(card.card_id, "lead-200")

    def test_card_from_payload_missing_package_refused(self) -> None:
        with self.assertRaises(EnqueueRefused):
            card_from_payload({"lead": _lead()})

    def test_card_from_payload_missing_lead_refused(self) -> None:
        with self.assertRaises(EnqueueRefused):
            card_from_payload({"package": _package()})

    def test_real_p2_package_object_enqueues(self) -> None:
        # The duck-typed path also accepts a real TailoringPackage.
        from tailoring.pipeline import TailoringPackage

        package = TailoringPackage(
            status="ready_for_approval",
            resume_latex="R", cover_letter_latex="Dear team,",
            diff={"added": [], "removed": [], "moved": [], "modified": []},
            verification_passed=True, compiled=False,
        )
        card = build_card_from_package(**_lead(), package=package)
        self.assertTrue(card.verification.passed)


if __name__ == "__main__":
    unittest.main()
