"""Tests for scheduler deduplication (discovery/scheduler.py)."""

import tempfile
import unittest
from pathlib import Path

from discovery.models import JobPosting
from discovery.scheduler import SeenStore, canonical_url, dedup_key, fingerprint, lead_id


def make_posting(url="https://boards.greenhouse.io/stripe/jobs/123",
                 company="Stripe", title="Backend Engineer"):
    return JobPosting(id="x:1", title=title, company=company, url=url,
                      description="x", source="greenhouse")


class TestCanonicalUrl(unittest.TestCase):
    def test_strips_tracking_params(self):
        a = canonical_url("https://boards.greenhouse.io/stripe/jobs/123?utm_source=linkedin&utm_medium=social")
        b = canonical_url("https://boards.greenhouse.io/stripe/jobs/123")
        self.assertEqual(a, b)

    def test_strips_fragment_and_common_click_ids(self):
        a = canonical_url("https://example.com/jobs/1?gclid=abc&fbclid=xyz#section")
        b = canonical_url("https://example.com/jobs/1")
        self.assertEqual(a, b)

    def test_sorts_remaining_params(self):
        a = canonical_url("https://example.com/jobs/1?b=2&a=1")
        b = canonical_url("https://example.com/jobs/1?a=1&b=2")
        self.assertEqual(a, b)

    def test_keeps_meaningful_params(self):
        a = canonical_url("https://example.com/jobs/1?gh_jid=123")
        b = canonical_url("https://example.com/jobs/1?gh_jid=456")
        self.assertNotEqual(a, b)

    def test_lowercases_host_and_scheme(self):
        a = canonical_url("HTTPS://BOARDS.GREENHOUSE.IO/stripe/jobs/123")
        b = canonical_url("https://boards.greenhouse.io/stripe/jobs/123")
        self.assertEqual(a, b)


class TestLeadId(unittest.TestCase):
    def test_same_job_different_tracking_same_id(self):
        a = lead_id("https://example.com/jobs/1?utm_source=linkedin")
        b = lead_id("https://example.com/jobs/1?utm_source=indeed")
        self.assertEqual(a, b)

    def test_id_is_16_hex(self):
        lid = lead_id("https://example.com/jobs/1")
        self.assertEqual(len(lid), 16)
        int(lid, 16)  # raises unless hex

    def test_different_jobs_different_ids(self):
        self.assertNotEqual(lead_id("https://example.com/jobs/1"),
                            lead_id("https://example.com/jobs/2"))


class TestFingerprint(unittest.TestCase):
    def test_case_and_whitespace_insensitive(self):
        self.assertEqual(fingerprint("Stripe", "Backend Engineer"),
                         fingerprint("  stripe ", "backend  engineer"))

    def test_different_title_different_fingerprint(self):
        self.assertNotEqual(fingerprint("Stripe", "Backend Engineer"),
                            fingerprint("Stripe", "Frontend Engineer"))

    def test_dedup_key_pairs_both(self):
        lid, fp = dedup_key(make_posting())
        self.assertEqual(lid, lead_id(make_posting().url))
        self.assertEqual(fp, fingerprint("Stripe", "Backend Engineer"))


class TestSeenStore(unittest.TestCase):
    def test_seen_by_url_or_fingerprint(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SeenStore(Path(tmp) / "seen.json")
            posting = make_posting()
            self.assertFalse(store.is_seen(posting))
            store.mark_seen(posting)
            self.assertTrue(store.is_seen(posting))
            # Same role, different URL: fingerprint catches it.
            reposted = make_posting(url="https://other.example.com/jobs/999")
            self.assertTrue(store.is_seen(reposted))
            # Different role, same URL: lead ID catches it.
            different = make_posting(title="Data Scientist")
            self.assertTrue(store.is_seen(different))
            # Unrelated posting is new.
            self.assertFalse(store.is_seen(make_posting(
                url="https://example.com/jobs/7", company="Other", title="Designer")))

    def test_persists_across_instances(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seen.json"
            store = SeenStore(path)
            store.mark_seen(make_posting())
            store.save()
            reopened = SeenStore(path)
            self.assertTrue(reopened.is_seen(make_posting()))


if __name__ == "__main__":
    unittest.main()
