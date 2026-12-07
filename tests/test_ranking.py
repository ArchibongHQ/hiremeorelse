"""Tests for explainable fit ranking (discovery/ranking.py).

Covers weights, bands, hard caps, freshness boost, feedback loop
(idempotency + ±18 clamp), the labelled hash fallback, and the clamped
LLM evaluation. No live network; no real embedding model needed.
"""

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from discovery import ranking
from discovery.models import JobPosting, UserProfile

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
SKILLS = ["python", "fastapi", "postgres"]


def long_text(extra=""):
    base = "We build reliable backend systems with Python, FastAPI and Postgres. "
    return " ".join([base] * 30) + " " + extra


def make_posting(**overrides):
    defaults = {
        "id": "test:1",
        "title": "Backend Engineer",
        "company": "Acme Corp",
        "location": "Remote",
        "work_mode": "remote",
        "url": "https://boards.example.com/jobs/1",
        "posted_at": NOW - timedelta(hours=2),
        "description": long_text(),
        "source": "greenhouse",
    }
    defaults.update(overrides)
    return JobPosting(**defaults)


def make_profile(**overrides):
    defaults = {
        "skills": SKILLS,
        "role_keywords": ["backend engineer"],
        "seniority": "mid",
        "locations": ["remote"],
        "work_modes": ["remote"],
    }
    defaults.update(overrides)
    return UserProfile(**defaults)


class TestWeightsAndBands(unittest.TestCase):
    def test_weights_sum_to_100(self):
        self.assertEqual(sum(ranking.WEIGHTS.values()), 100)

    def test_bands(self):
        self.assertEqual(ranking.band_for(95), "excellent")
        self.assertEqual(ranking.band_for(90), "excellent")
        self.assertEqual(ranking.band_for(80), "strong")
        self.assertEqual(ranking.band_for(76), "strong")
        self.assertEqual(ranking.band_for(70), "plausible")
        self.assertEqual(ranking.band_for(60), "plausible")
        self.assertEqual(ranking.band_for(50), "weak")
        self.assertEqual(ranking.band_for(40), "weak")
        self.assertEqual(ranking.band_for(10), "wrong field")
        self.assertEqual(ranking.band_for(0), "wrong field")

    def test_bars(self):
        self.assertEqual(ranking.TAILOR_BAR, 76)
        self.assertEqual(ranking.SHOW_BAR, 45)

    def test_perfect_match_is_tailor_ready_with_breakdown(self):
        posting = make_posting()
        profile = make_profile()
        result = ranking.score(posting, profile, resume_text=long_text(), now=NOW)
        self.assertTrue(result.tailor)
        self.assertTrue(result.show)
        self.assertEqual(result.band, "excellent")
        self.assertEqual(set(result.dimensions),
                         {"role", "stack", "proof", "seniority", "logistics", "semantic"})
        self.assertEqual(result.dimensions["stack"], 20.0)
        self.assertEqual(result.matched_skills, SKILLS)
        self.assertEqual(result.missing_skills, [])
        self.assertEqual(result.semantic_backend, "hash-fallback")
        self.assertEqual(result.freshness_ring, 0)


class TestHardCaps(unittest.TestCase):
    def test_wrong_field_cap_15(self):
        posting = make_posting(
            title="Pastry Chef",
            description=" ".join(["Bake bread and pastries daily."] * 60))
        profile = make_profile()
        result = ranking.score(posting, profile, resume_text="", now=NOW)
        self.assertLessEqual(result.total, 15)
        self.assertIn("wrong_field_15", result.caps_applied)

    def test_seniority_cap_30(self):
        posting = make_posting(title="Principal Backend Engineer")
        profile = make_profile(seniority="entry")
        result = ranking.score(posting, profile, resume_text=long_text(), now=NOW)
        self.assertLessEqual(result.total, 30)
        self.assertIn("seniority_30", result.caps_applied)

    def test_stack_cap_42_no_skills_matched(self):
        posting = make_posting(
            description=" ".join(["We need a backend engineer for our team."] * 40))
        profile = make_profile()
        result = ranking.score(posting, profile, resume_text=posting.description, now=NOW)
        self.assertLessEqual(result.total, 42)
        self.assertIn("stack_42", result.caps_applied)

    def test_stack_cap_52_one_skill_matched(self):
        text = " ".join(["We need a backend engineer who knows Python."] * 40)
        posting = make_posting(description=text)
        profile = make_profile()
        result = ranking.score(posting, profile, resume_text=text, now=NOW)
        self.assertLessEqual(result.total, 52)
        self.assertIn("stack_52", result.caps_applied)
        self.assertEqual(result.matched_skills, ["python"])

    def test_thin_cap_68(self):
        # Under 250 words but otherwise a strong match.
        text = "Backend engineer with Python, FastAPI and Postgres. " * 20
        posting = make_posting(description=text)
        self.assertLess(posting.words, 250)
        profile = make_profile()
        result = ranking.score(posting, profile, resume_text=text, now=NOW)
        self.assertLessEqual(result.total, 68)
        self.assertIn("thin_68", result.caps_applied)


class TestFreshnessBoost(unittest.TestCase):
    def test_under_24h_gets_multiplier(self):
        fresh = make_posting(posted_at=NOW - timedelta(hours=2))
        old = make_posting(posted_at=NOW - timedelta(days=3))
        profile = make_profile()
        fresh_score = ranking.score(fresh, profile, resume_text=long_text(), now=NOW)
        old_score = ranking.score(old, profile, resume_text=long_text(), now=NOW)
        self.assertEqual(fresh_score.freshness_multiplier, 1.10)
        self.assertEqual(old_score.freshness_multiplier, 1.0)
        self.assertGreater(fresh_score.total, old_score.total)


class TestFeedbackLoop(unittest.TestCase):
    def test_idempotent_and_clamped(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ranking.FeedbackStore(Path(tmp) / "feedback.json")
            self.assertEqual(store.apply("lead:1", "up"), 9)
            self.assertEqual(store.apply("lead:1", "up"), 9)  # no-op repeat
            self.assertEqual(store.delta_for("lead:1"), 9)
            self.assertEqual(store.apply("lead:1", "down"), -9)  # switch replaces
            self.assertEqual(store.apply("lead:1", "down"), -9)
            self.assertEqual(store.delta_for("lead:1"), -9)
            store.remove("lead:1")
            self.assertEqual(store.delta_for("lead:1"), 0)

    def test_feedback_delta_clamped_to_18_in_score(self):
        posting = make_posting()
        profile = make_profile()
        result = ranking.score(posting, profile, resume_text=long_text(),
                               feedback_delta=25, now=NOW)
        self.assertEqual(result.feedback_delta, 18)
        result = ranking.score(posting, profile, resume_text=long_text(),
                               feedback_delta=-25, now=NOW)
        self.assertEqual(result.feedback_delta, -18)

    def test_feedback_moves_total(self):
        posting = make_posting()
        profile = make_profile()
        base = ranking.score(posting, profile, resume_text=long_text(), now=NOW)
        up = ranking.score(posting, profile, resume_text=long_text(),
                           feedback_delta=9, now=NOW)
        self.assertAlmostEqual(up.total, min(100.0, base.total + 9), places=2)


class TestSemanticBackend(unittest.TestCase):
    def test_hash_fallback_is_labelled(self):
        result = ranking.score(make_posting(), make_profile(),
                               resume_text=long_text(), now=NOW)
        self.assertEqual(result.semantic_backend, "hash-fallback")

    def test_no_resume_text_means_no_semantic(self):
        result = ranking.score(make_posting(), make_profile(), resume_text="", now=NOW)
        self.assertEqual(result.semantic_backend, "none")
        self.assertEqual(result.dimensions["semantic"], 0.0)

    def test_injected_embedder_is_labelled_embedding(self):
        def fake_embed(text):
            return ranking.hash_embedding(text)
        result = ranking.score(make_posting(), make_profile(),
                               resume_text=long_text(), embed=fake_embed, now=NOW)
        self.assertEqual(result.semantic_backend, "embedding")

    def test_hash_embedding_is_deterministic(self):
        self.assertEqual(ranking.hash_embedding("hello world"),
                         ranking.hash_embedding("hello world"))
        self.assertEqual(len(ranking.hash_embedding("hello")), 384)


class TestLlmEvaluation(unittest.TestCase):
    def test_llm_delta_clamped_to_5(self):
        posting = make_posting()
        profile = make_profile()
        top = ranking.score(posting, profile, resume_text=long_text(),
                            llm_eval=lambda p, pr: 10, now=NOW)
        self.assertEqual(top.llm_delta, 5)
        bottom = ranking.score(posting, profile, resume_text=long_text(),
                               llm_eval=lambda p, pr: 0, now=NOW)
        self.assertEqual(bottom.llm_delta, -5)

    def test_llm_eval_only_for_high_scoring_leads(self):
        posting = make_posting(
            title="Pastry Chef",
            description=" ".join(["Bake bread and pastries daily."] * 60))
        profile = make_profile()
        result = ranking.score(posting, profile, resume_text="",
                               llm_eval=lambda p, pr: 10, now=NOW)
        self.assertEqual(result.llm_delta, 0.0)


if __name__ == "__main__":
    unittest.main()
