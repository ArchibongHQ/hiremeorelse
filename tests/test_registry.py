"""Tests for the adapter registry + health (discovery/registry.py)."""

import json
import tempfile
import unittest
from pathlib import Path

from discovery import registry
from discovery.http_client import FetchError
from discovery.linkout import TierDGuardError
from discovery.models import JobPosting

EXAMPLE_SEED = Path(__file__).resolve().parent.parent / "seed_list.example.json"


def posting():
    return JobPosting(id="x:1", title="Engineer", company="Acme",
                      url="https://example.com/jobs/1", description="x",
                      source="greenhouse")


class TestRegistration(unittest.TestCase):
    def test_register_and_fetch(self):
        reg = registry.Registry()
        reg.register("greenhouse", "A", lambda board: [posting()],
                     boards=[{"slug": "stripe"}])
        self.assertEqual(len(reg.fetch_board("greenhouse", {"slug": "stripe"})), 1)
        self.assertEqual(reg.get("greenhouse").status, "healthy")

    def test_tier_d_registration_refused(self):
        reg = registry.Registry()
        for source in ("linkedin", "indeed", "jobberman", "hotnigerianjobs"):
            with self.subTest(source=source):
                with self.assertRaises(TierDGuardError):
                    reg.register(source, "D", lambda board: [])

    def test_unknown_tier_a_module_refused(self):
        reg = registry.Registry()
        with self.assertRaises(ValueError):
            reg.register_tier_a("not-an-adapter")

    def test_register_tier_a_by_name(self):
        reg = registry.Registry()
        entry = reg.register_tier_a("greenhouse", boards=[{"slug": "stripe"}])
        self.assertEqual(entry.tier, "A")
        self.assertEqual(entry.name, "greenhouse")


class TestHealth(unittest.TestCase):
    def test_degraded_after_three_consecutive_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = registry.Registry(health_log_path=Path(tmp) / "health.jsonl")

            def failing(board):
                raise FetchError("boom")

            reg.register("lever", "A", failing, boards=[{"slug": "spotify"}])
            for _ in range(2):
                with self.assertRaises(FetchError):
                    reg.fetch_board("lever", {"slug": "spotify"})
            self.assertEqual(reg.get("lever").status, "healthy")
            with self.assertRaises(FetchError):
                reg.fetch_board("lever", {"slug": "spotify"})
            self.assertEqual(reg.get("lever").status, "degraded")
            self.assertEqual(len(reg.degraded_adapters()), 1)

    def test_success_recovers_from_degraded(self):
        reg = registry.Registry()
        state = {"fail": True}

        def flaky(board):
            if state["fail"]:
                raise FetchError("boom")
            return [posting()]

        reg.register("lever", "A", flaky, boards=[{"slug": "spotify"}])
        for _ in range(3):
            with self.assertRaises(FetchError):
                reg.fetch_board("lever", {"slug": "spotify"})
        self.assertTrue(reg.get("lever").degraded)
        state["fail"] = False
        reg.fetch_board("lever", {"slug": "spotify"})
        self.assertEqual(reg.get("lever").status, "healthy")
        self.assertEqual(reg.get("lever").consecutive_failures, 0)

    def test_health_log_records_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "health.jsonl"
            reg = registry.Registry(health_log_path=log_path)
            reg.register("lever", "A", lambda b: (_ for _ in ()).throw(FetchError("boom")))
            with self.assertRaises(FetchError):
                reg.fetch_board("lever", {"slug": "spotify"})
            record = json.loads(log_path.read_text().strip().split("\n")[0])
            self.assertFalse(record["ok"])
            self.assertEqual(record["source"], "lever")
            self.assertIn("boom", record["error"])


class TestSeedList(unittest.TestCase):
    def test_load_example_seed_list(self):
        entries = registry.load_seed_list(EXAMPLE_SEED)
        self.assertEqual(len(entries), 5)
        self.assertEqual(sum(1 for e in entries if e["top50"]), 4)
        self.assertEqual(entries[0]["source"], "greenhouse")

    def test_register_seed_list(self):
        reg = registry.Registry()
        added = reg.register_seed_list(EXAMPLE_SEED)
        self.assertEqual(added, 5)
        self.assertEqual(len(reg.get("greenhouse").boards), 2)
        self.assertEqual(len(reg.all_boards()), 5)
        report = {row["source"]: row for row in reg.health_report()}
        self.assertEqual(report["greenhouse"]["boards"], 2)

    def test_bad_seed_list_entry_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text(json.dumps([{"source": "greenhouse"}]))
            with self.assertRaises(ValueError):
                registry.load_seed_list(path)


if __name__ == "__main__":
    unittest.main()
