"""Tests for the Tier D guard + link-outs (discovery/linkout.py)."""

import unittest

from discovery import linkout


class TestTierDGuard(unittest.TestCase):
    def test_all_tier_d_sources_raise(self):
        for source in ("linkedin", "indeed", "glassdoor", "ziprecruiter",
                       "monster", "dice", "otta", "icims", "taleo"):
            with self.subTest(source=source):
                self.assertTrue(linkout.is_tier_d(source))
                with self.assertRaises(linkout.TierDGuardError):
                    linkout.guard(source)

    def test_tier_a_sources_are_not_tier_d(self):
        for source in ("greenhouse", "lever", "ashby", "workday", "jsearch"):
            self.assertFalse(linkout.is_tier_d(source))
            linkout.guard(source)  # no raise

    def test_nigeria_boards_are_linkout_only(self):
        for source in ("jobberman", "hotnigerianjobs", "myjobmag"):
            with self.subTest(source=source):
                self.assertTrue(linkout.is_tier_d(source))
                with self.assertRaises(linkout.TierDGuardError):
                    linkout.guard(source)
                self.assertFalse(linkout.NIGERIA_BOARDS[source]["crawl"])
                self.assertTrue(linkout.NIGERIA_BOARDS[source]["jsearch"])


class TestLinkouts(unittest.TestCase):
    def test_linkedin_deep_link_24h(self):
        out = linkout.linkout("linkedin", query="backend engineer", location="Remote")
        self.assertEqual(out.kind, "manual")
        self.assertIn("f_TPR=r86400", out.url)
        self.assertIn("backend+engineer", out.url)
        self.assertIn("linkedin.com/jobs/search", out.url)

    def test_indeed_deep_link(self):
        out = linkout.linkout("indeed", query="designer", location="Lagos")
        self.assertIn("indeed.com/jobs", out.url)
        self.assertIn("fromage=1", out.url)

    def test_unknown_source_raises(self):
        with self.assertRaises(ValueError):
            linkout.linkout("not-a-source", query="x")

    def test_nigeria_linkouts_cover_all_three(self):
        outs = linkout.nigeria_linkouts(query="software engineer")
        self.assertEqual(len(outs), 3)
        self.assertEqual({o.source for o in outs},
                         {"jobberman", "hotnigerianjobs", "myjobmag"})
        for out in outs:
            self.assertEqual(out.kind, "manual")
            self.assertIn("JSearch", out.note)

    def test_hiringcafe_is_linkout_only(self):
        self.assertTrue(linkout.is_tier_d("hiringcafe"))
        out = linkout.linkout("hiringcafe", query="engineer")
        self.assertIn("hiring.cafe", out.url)


if __name__ == "__main__":
    unittest.main()
