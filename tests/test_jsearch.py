"""Tests for JSearch (discovery/jsearch.py). No live network: a stub
http_get stands in for RapidAPI. The key is passed via env/constructor
only and must never appear in cache or usage files."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from discovery import jsearch

PAYLOAD = {
    "status": "OK",
    "request_id": "req-1",
    "data": [
        {
            "job_id": "abc123",
            "job_title": "Backend Engineer",
            "employer_name": "Acme Corp",
            "job_location": "Remote",
            "job_is_remote": True,
            "job_apply_link": "https://linkedin.com/jobs/view/abc123",
            "job_description": "Build backend systems with Python.",
            "job_publisher": "LinkedIn",
            "job_posted_at_datetime_utc": "2026-12-07T08:00:00.000Z",
            "job_min_salary": 120000,
            "job_max_salary": 160000,
            "job_salary_currency": "USD",
        },
        {
            "job_id": "def456",
            "job_title": "Frontend Engineer",
            "employer_name": "Beta Ltd",
            "job_location": "Lagos, Nigeria",
            "job_is_remote": False,
            "job_apply_link": "https://indeed.com/viewjob?jk=def456",
            "job_description": "React role.",
            "job_publisher": "Indeed",
            "job_posted_at_timestamp": 1765090800,
        },
    ],
}


def make_client(monthly_budget=200, **kwargs):
    tmp = tempfile.mkdtemp()
    calls = {"n": 0, "headers": []}

    def stub(url, headers=None, data=None, method="GET"):
        calls["n"] += 1
        calls["headers"].append(dict(headers or {}))
        calls.setdefault("urls", []).append(url)
        assert "jsearch.p.rapidapi.com" in url
        return json.dumps(PAYLOAD).encode("utf-8")

    client = jsearch.JSearchClient(
        api_key="TEST-KEY-DO-NOT-USE", http_get=stub,
        state_dir=Path(tmp), monthly_budget=monthly_budget, **kwargs)
    return client, calls, tmp


class TestJSearchParsing(unittest.TestCase):
    def test_publisher_labelling(self):
        jobs = jsearch.parse(PAYLOAD)
        self.assertEqual(len(jobs), 2)
        self.assertEqual(jobs[0].source, "jsearch:linkedin")
        self.assertEqual(jobs[1].source, "jsearch:indeed")
        self.assertEqual(jobs[0].company, "Acme Corp")
        self.assertEqual(jobs[0].work_mode, "remote")
        self.assertEqual(jobs[0].salary_raw, "120000 - 160000 USD")
        self.assertEqual(jobs[1].posted_at.day, 7)

    def test_empty_payload(self):
        self.assertEqual(jsearch.parse({}), [])
        self.assertEqual(jsearch.parse({"data": None}), [])


class TestJSearchClient(unittest.TestCase):
    def test_missing_key_raises_before_request(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            client, calls, _ = make_client()
            client._api_key = None
            with self.assertRaises(jsearch.MissingApiKey):
                client.search("backend engineer")
            self.assertEqual(calls["n"], 0)

    def test_key_sent_as_header_not_in_url(self):
        client, calls, _ = make_client()
        client.search("backend engineer")
        self.assertEqual(calls["n"], 1)
        self.assertEqual(calls["headers"][0]["X-RapidAPI-Key"], "TEST-KEY-DO-NOT-USE")
        self.assertNotIn("TEST-KEY", calls["urls"][0])

    def test_cache_avoids_second_request(self):
        client, calls, _ = make_client()
        first = client.search("backend engineer")
        second = client.search("backend engineer")
        self.assertEqual(calls["n"], 1)
        self.assertEqual([j.id for j in first], [j.id for j in second])

    def test_monthly_budget_enforced(self):
        client, calls, _ = make_client(monthly_budget=1)
        client.search("backend engineer")
        self.assertEqual(client.requests_remaining(), 0)
        with self.assertRaises(jsearch.JSearchBudgetExhausted):
            client.search("frontend engineer")
        self.assertEqual(calls["n"], 1)

    def test_key_never_written_to_disk(self):
        client, calls, tmp = make_client()
        client.search("backend engineer")
        for path in Path(tmp).rglob("*"):
            if path.is_file():
                self.assertNotIn("TEST-KEY-DO-NOT-USE", path.read_text(errors="ignore"))

    def test_error_payload_raises(self):
        def stub(url, headers=None, data=None, method="GET"):
            return json.dumps({"status": "ERROR", "message": "bad key"}).encode("utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            client = jsearch.JSearchClient(
                api_key="k", http_get=stub, state_dir=Path(tmp))
            with self.assertRaises(jsearch.JSearchError):
                client.search("backend engineer")

    def test_search_nigeria_uses_nigeria_location(self):
        seen = {}

        def stub(url, headers=None, data=None, method="GET"):
            seen["url"] = url
            return json.dumps(PAYLOAD).encode("utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            client = jsearch.JSearchClient(
                api_key="k", http_get=stub, state_dir=Path(tmp))
            client.search_nigeria("backend engineer")
            self.assertIn("location=Nigeria", seen["url"])


if __name__ == "__main__":
    unittest.main()
