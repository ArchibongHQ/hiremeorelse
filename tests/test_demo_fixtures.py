"""Phase 5 tests: demo fixtures + sample configs are valid and consistent.

Stdlib only (unittest). Run: python3 -m unittest discover -s tests -v
from the p5-polish staging dir. These tests validate data, not the
frontend: the npm build/typecheck was deliberately not run here.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

STATUSES = {
    "Discovered", "Gate Passed", "Ranked", "Tailoring",
    "Awaiting Approval", "Approved", "Submitted", "Interview",
    "Rejected", "Offer", "Withdrawn", "Manual Submission Required",
}

TRACKER_COLUMNS = [
    "job_id", "position_title", "company", "industry", "role_family",
    "location_work_mode", "source", "apply_url", "date_posted",
    "date_found", "date_applied", "follow_up_date", "last_update",
    "assessment_json", "salary_normalised", "materials_json",
    "contacts_json", "status", "resume_via_form", "notes",
]


def load(path: str):
    with open(ROOT / path, encoding="utf-8") as f:
        return json.load(f)


class TestDemoFixtures(unittest.TestCase):
    def test_fixtures_parse_and_cross_reference(self):
        leads = load("demo/fixtures/leads.json")["leads"]
        approvals = load("demo/fixtures/approvals.json")["approvals"]
        tracker = load("demo/fixtures/tracker.json")
        events = load("demo/fixtures/events.json")["events"]
        self.assertEqual(len(leads), 5)
        lead_ids = {lead["id"] for lead in leads}
        self.assertEqual(len(lead_ids), 5)  # unique dedup keys
        for lead in leads:
            self.assertTrue(lead["apply_url"].startswith("https://example.invalid/"))
            self.assertIn(lead["ghost_risk"], ("Low", "Suspect"))
            if lead["fit_score"] is not None:
                self.assertGreaterEqual(lead["fit_score"], 0)
                self.assertLessEqual(lead["fit_score"], 100)
        for card in approvals:
            self.assertIn(card["lead_id"], lead_ids)
            self.assertIn(card["status"], ("pending", "approved", "rejected"))
        self.assertEqual(tracker["columns"], TRACKER_COLUMNS)
        self.assertEqual(len(tracker["rows"]), 5)
        for row in tracker["rows"]:
            self.assertEqual(set(row), set(TRACKER_COLUMNS))
            self.assertIsInstance(row["resume_via_form"], bool)
            self.assertIn(row["status"], STATUSES)
            self.assertIn(row["job_id"], lead_ids)
        for event in events:
            self.assertIn("type", event)
            self.assertIn("payload", event)

    def test_no_real_urls_or_secrets_in_fixtures(self):
        text = "".join(
            (ROOT / f"demo/fixtures/{name}").read_text(encoding="utf-8")
            for name in ("leads.json", "approvals.json", "tracker.json", "events.json")
        )
        self.assertNotIn("sk-", text)
        self.assertNotIn("api_key", text.lower())
        self.assertIn("example.invalid", text)  # sample data is labelled


class TestSampleConfigs(unittest.TestCase):
    def test_configs_are_placeholders_only(self):
        prefs = load("config/preferences.example.json")
        self.assertEqual(prefs["seniority"], "mid")
        self.assertEqual(prefs["daily_cap"], 100)
        self.assertEqual(prefs["heartbeat_per_day"], 5)
        llm = load("config/llm.example.json")
        self.assertIn("PLACEHOLDER", llm["api_key"])
        self.assertEqual(llm["model"], "YOUR-MODEL-ID-HERE")
        sources = load("config/sources.example.json")
        self.assertNotIn("hiringcafe", sources["adapters"])
        self.assertTrue(sources["adapters"]["greenhouse"]["enabled"])


if __name__ == "__main__":
    unittest.main()
