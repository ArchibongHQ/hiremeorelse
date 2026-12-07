"""Tests for the deterministic quality gate (discovery/gate.py).

Every rejection reason in the PRD gets its own test. No live network:
the URL checker is a stub callable.
"""

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from discovery import gate
from discovery.models import JobPosting, UserProfile

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
LONG_TEXT = " ".join(["We build reliable backend systems with Python and tests."] * 40)
SHORT_TEXT = "Great job. Apply now."


def make_posting(**overrides):
    defaults = {
        "id": "test:1",
        "title": "Backend Engineer",
        "company": "Acme Corp",
        "location": "Remote",
        "work_mode": "remote",
        "url": "https://boards.example.com/jobs/backend-engineer-123",
        "posted_at": NOW - timedelta(hours=2),
        "description": LONG_TEXT,
        "source": "greenhouse",
    }
    defaults.update(overrides)
    return JobPosting(**defaults)


def profile(**overrides):
    defaults = {"skills": ["python"], "role_keywords": ["backend engineer"],
                "seniority": "mid"}
    defaults.update(overrides)
    return UserProfile(**defaults)


class TestGatePasses(unittest.TestCase):
    def test_fresh_posting_passes_ring_0(self):
        result = gate.evaluate(make_posting(), profile=profile(), now=NOW)
        self.assertTrue(result.passed)
        self.assertEqual(result.ring, 0)
        self.assertEqual(result.reasons, [])
        self.assertEqual(result.ghost_risk, "Low")

    def test_ring_1_one_to_seven_days(self):
        posting = make_posting(posted_at=NOW - timedelta(days=3))
        result = gate.evaluate(posting, profile=profile(), now=NOW)
        self.assertTrue(result.passed)
        self.assertEqual(result.ring, 1)

    def test_ring_2_eight_to_thirty_days_manual_browse(self):
        posting = make_posting(posted_at=NOW - timedelta(days=10))
        result = gate.evaluate(posting, profile=profile(), now=NOW)
        self.assertTrue(result.passed)
        self.assertEqual(result.ring, 2)
        self.assertEqual(result.ghost_risk, "Suspect")

    def test_date_only_today_counts_as_ring_0(self):
        posting = make_posting(
            posted_at=datetime(2026, 12, 7, 0, 0, tzinfo=timezone.utc),
            date_only=True)
        result = gate.evaluate(posting, profile=profile(), now=NOW)
        self.assertTrue(result.passed)
        self.assertEqual(result.ring, 0)

    def test_future_within_one_day_passes(self):
        posting = make_posting(posted_at=NOW + timedelta(hours=12))
        result = gate.evaluate(posting, profile=profile(), now=NOW)
        self.assertTrue(result.passed)
        self.assertEqual(result.ring, 0)


class TestGateRejections(unittest.TestCase):
    def test_no_apply_url(self):
        result = gate.evaluate(make_posting(url=""), profile=profile(), now=NOW)
        self.assertFalse(result.passed)
        self.assertIn("no_apply_url", result.reasons)

    def test_apply_url_404(self):
        result = gate.evaluate(make_posting(), profile=profile(), now=NOW,
                               url_checker=lambda url: "not_found")
        self.assertIn("apply_url_404", result.reasons)

    def test_apply_url_redirect_generic(self):
        result = gate.evaluate(make_posting(), profile=profile(), now=NOW,
                               url_checker=lambda url: "redirect_generic")
        self.assertIn("apply_url_redirect_generic", result.reasons)

    def test_apply_url_ok_passes(self):
        result = gate.evaluate(make_posting(), profile=profile(), now=NOW,
                               url_checker=lambda url: "ok")
        self.assertTrue(result.passed)
        self.assertTrue(result.url_checked)

    def test_undated_fails_closed(self):
        result = gate.evaluate(make_posting(posted_at=None), profile=profile(), now=NOW)
        self.assertIn("undated", result.reasons)

    def test_future_dated_over_one_day(self):
        posting = make_posting(posted_at=NOW + timedelta(days=2))
        result = gate.evaluate(posting, profile=profile(), now=NOW)
        self.assertIn("future_dated", result.reasons)

    def test_stale_over_30_days(self):
        posting = make_posting(posted_at=NOW - timedelta(days=31))
        result = gate.evaluate(posting, profile=profile(), now=NOW)
        self.assertIn("stale_over_30d", result.reasons)

    def test_thin_content_under_200_words(self):
        posting = make_posting(description=SHORT_TEXT)
        result = gate.evaluate(posting, profile=profile(), now=NOW)
        self.assertIn("thin_content", result.reasons)
        self.assertLess(posting.words, 200)

    def test_missing_company(self):
        result = gate.evaluate(make_posting(company=""), profile=profile(), now=NOW)
        self.assertIn("missing_company", result.reasons)


class TestGateRedFlags(unittest.TestCase):
    def test_each_red_flag(self):
        cases = {
            "unpaid": "This is an unpaid internship with great learning.",
            "commission-only": "This is a commission-only sales role.",
            "no-budget": "We have no budget for this role yet.",
            "homework": "Complete this homework assignment before applying.",
            "exposure": "We pay for exposure and portfolio growth.",
            "pay-for-equipment": "You must pay for your own equipment to start.",
            "pay-to-apply": "There is a fee to apply for this position.",
        }
        for flag, snippet in cases.items():
            with self.subTest(flag=flag):
                text = LONG_TEXT + " " + snippet
                result = gate.evaluate(make_posting(description=text),
                                       profile=profile(), now=NOW)
                self.assertIn(f"red_flag:{flag}", result.reasons)

    def test_exposure_to_aws_is_not_a_flag(self):
        text = LONG_TEXT + " You will get exposure to AWS and Kubernetes."
        result = gate.evaluate(make_posting(description=text),
                               profile=profile(), now=NOW)
        self.assertNotIn("red_flag:exposure", result.reasons)
        self.assertTrue(result.passed)


class TestGateSeniority(unittest.TestCase):
    def test_senior_role_vs_junior_target(self):
        posting = make_posting(title="Senior Backend Engineer")
        result = gate.evaluate(posting, profile=profile(seniority="junior"), now=NOW)
        self.assertIn("seniority_mismatch", result.reasons)

    def test_junior_role_vs_senior_target(self):
        posting = make_posting(title="Junior Backend Engineer")
        result = gate.evaluate(posting, profile=profile(seniority="senior"), now=NOW)
        self.assertIn("seniority_mismatch", result.reasons)

    def test_adjacent_level_is_fine(self):
        posting = make_posting(title="Senior Backend Engineer")
        result = gate.evaluate(posting, profile=profile(seniority="mid"), now=NOW)
        self.assertNotIn("seniority_mismatch", result.reasons)

    def test_override_allows_mismatch(self):
        posting = make_posting(title="Principal Backend Engineer")
        prof = profile(seniority="entry", allow_seniority_mismatch=True)
        result = gate.evaluate(posting, profile=prof, now=NOW)
        self.assertNotIn("seniority_mismatch", result.reasons)


class TestGateLogging(unittest.TestCase):
    def test_rejection_log_records_every_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "rejections.jsonl"
            posting = make_posting(url="", description=SHORT_TEXT)
            passed, rejected = gate.gate_batch(
                [posting, make_posting()], profile=profile(), now=NOW,
                log_path=log_path)
            self.assertEqual(len(passed), 1)
            self.assertEqual(len(rejected), 1)
            lines = log_path.read_text().strip().split("\n")
            self.assertEqual(len(lines), 1)
            record = json.loads(lines[0])
            self.assertIn("no_apply_url", record["reasons"])
            self.assertIn("thin_content", record["reasons"])
            self.assertEqual(record["source"], "greenhouse")


if __name__ == "__main__":
    unittest.main()
