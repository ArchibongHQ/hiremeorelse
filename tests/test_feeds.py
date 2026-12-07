"""Tests for Tier B feeds (discovery/feeds.py). No live network:
parsers run on inline fixtures; fetchers run on stub http_get."""

import unittest

from discovery import feeds

RSS_FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>RemoteOK</title>
    <item>
      <title>Backend Engineer — Acme</title>
      <link>https://remoteok.com/remote-jobs/123</link>
      <guid>remoteok-123</guid>
      <pubDate>Mon, 07 Dec 2026 09:00:00 GMT</pubDate>
      <description><![CDATA[<p>Build backend systems with Python.</p>]]></description>
    </item>
    <item>
      <title>Frontend Engineer — Beta</title>
      <link>https://remoteok.com/remote-jobs/124</link>
      <pubDate>Sun, 06 Dec 2026 09:00:00 GMT</pubDate>
      <description>React and TypeScript role.</description>
    </item>
  </channel>
</rss>"""

ATOM_FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>We Work Remotely</title>
  <entry>
    <title>DevOps Engineer</title>
    <link href="https://weworkremotely.com/remote-jobs/devops-1"/>
    <id>tag:wwr,2026:devops-1</id>
    <updated>2026-12-07T08:30:00Z</updated>
    <summary>Kubernetes and Terraform role.</summary>
  </entry>
  <entry>
    <title>Support Engineer</title>
    <link href="https://weworkremotely.com/remote-jobs/support-1"/>
    <id>tag:wwr,2026:support-1</id>
    <published>2026-12-06</published>
    <summary>Customer support role.</summary>
  </entry>
</feed>"""

HN_THREAD_FIXTURE = {
    "id": 46123456,
    "title": "Ask HN: Who is hiring? (December 2026)",
    "children": [
        {
            "id": 46123457,
            "created_at_i": 1765090800,
            "text": "Acme Corp | Backend Engineer | Remote | $120k-$160k<br>We build payments infra.",
            "children": [],
        },
        {
            "id": 46123458,
            "created_at_i": 1765090900,
            "text": "We are hiring a designer. Come join our small team in Lagos.",
            "children": [],
        },
        {
            "id": 46123459,
            "created_at_i": 1765091000,
            "text": "",
            "children": [],
        },
    ],
}

HN_SEARCH_FIXTURE = {
    "hits": [
        {"objectID": "46120000", "title": "Ask HN: Who is hiring? (November 2026)",
         "created_at_i": 1762500000},
        {"objectID": "46123456", "title": "Ask HN: Who is hiring? (December 2026)",
         "created_at_i": 1765090000},
        {"objectID": "46129999", "title": "Ask HN: Who is hiring? (December 2025)",
         "created_at_i": 1733000000},
    ]
}


class TestRssParsing(unittest.TestCase):
    def test_rss_items(self):
        jobs = feeds.parse_rss(RSS_FIXTURE, "remoteok")
        self.assertEqual(len(jobs), 2)
        first = jobs[0]
        self.assertEqual(first.title, "Backend Engineer — Acme")
        self.assertEqual(first.url, "https://remoteok.com/remote-jobs/123")
        self.assertEqual(first.source, "remoteok")
        self.assertEqual(first.posted_at.day, 7)
        self.assertFalse(first.date_only)
        self.assertIn("Build backend systems", first.description)
        self.assertNotIn("<p>", first.description)

    def test_rss_missing_title_skipped(self):
        payload = RSS_FIXTURE.replace(
            "<title>Frontend Engineer — Beta</title>", "<title></title>")
        jobs = feeds.parse_rss(payload, "remoteok")
        self.assertEqual(len(jobs), 1)

    def test_invalid_xml_raises(self):
        from discovery.http_client import FetchError
        with self.assertRaises(FetchError):
            feeds.parse_rss("<rss><unclosed>", "remoteok")


class TestAtomParsing(unittest.TestCase):
    def test_atom_entries_with_namespace(self):
        jobs = feeds.parse_rss(ATOM_FIXTURE, "weworkremotely")
        self.assertEqual(len(jobs), 2)
        self.assertEqual(jobs[0].title, "DevOps Engineer")
        self.assertEqual(jobs[0].url, "https://weworkremotely.com/remote-jobs/devops-1")
        self.assertFalse(jobs[0].date_only)
        # Date-only published date sets the flag (D4: counts as "today").
        self.assertTrue(jobs[1].date_only)
        self.assertEqual(jobs[1].posted_at.day, 6)


class TestHnParsing(unittest.TestCase):
    def test_pipe_format_comment(self):
        jobs = feeds.parse_hn_thread(HN_THREAD_FIXTURE)
        self.assertEqual(len(jobs), 2)  # empty-text comment skipped
        first = jobs[0]
        self.assertEqual(first.company, "Acme Corp")
        self.assertEqual(first.title, "Backend Engineer")
        self.assertEqual(first.location, "Remote")
        self.assertEqual(first.source, "hackernews")
        self.assertIn("46123457", first.url)

    def test_free_text_comment_has_no_company(self):
        jobs = feeds.parse_hn_thread(HN_THREAD_FIXTURE)
        second = jobs[1]
        self.assertEqual(second.company, "")
        self.assertTrue(second.title.startswith("We are hiring a designer"))

    def test_latest_thread_picker(self):
        thread_id = feeds._latest_hiring_thread_id(HN_SEARCH_FIXTURE)
        self.assertEqual(thread_id, 46123456)

    def test_no_thread_found(self):
        self.assertIsNone(feeds._latest_hiring_thread_id({"hits": []}))


class TestFeedFetchersWithStub(unittest.TestCase):
    def test_fetch_rss_uses_stub(self):
        def stub(url, headers=None, data=None, method="GET"):
            self.assertIn("remoteok", url)
            return RSS_FIXTURE.encode("utf-8")
        jobs = feeds.fetch_rss("https://remoteok.com/rss", "remoteok", http_get=stub)
        self.assertEqual(len(jobs), 2)

    def test_fetch_hn_latest_uses_stub(self):
        import json

        def stub(url, headers=None, data=None, method="GET"):
            if "search" in url:
                return json.dumps(HN_SEARCH_FIXTURE).encode("utf-8")
            return json.dumps(HN_THREAD_FIXTURE).encode("utf-8")
        jobs = feeds.fetch_hn_latest(http_get=stub)
        self.assertEqual(len(jobs), 2)
        self.assertEqual(jobs[0].company, "Acme Corp")


if __name__ == "__main__":
    unittest.main()
