"""Tests for the scheduler run loop (discovery/scheduler.py)."""

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from discovery.models import JobPosting, UserProfile
from discovery.registry import Registry
from discovery.scheduler import Scheduler

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
LONG_TEXT = " ".join(["We build backend systems with Python and tests."] * 40)


def posting(url, title="Backend Engineer"):
    return JobPosting(
        id=f"gh:{url}", title=title, company="Acme", url=url,
        posted_at=NOW - timedelta(hours=2), description=LONG_TEXT,
        source="greenhouse")


class TestSchedulerRun(unittest.TestCase):
    def _scheduler(self, tmp):
        reg = Registry()
        calls = {"n": 0}

        def fetch(board):
            calls["n"] += 1
            return [posting("https://boards.example.com/jobs/1"),
                    posting("https://boards.example.com/jobs/2", "Frontend Engineer")]

        reg.register("greenhouse", "A", fetch, boards=[{"slug": "acme"}])
        sched = Scheduler(reg, profile=UserProfile(skills=["python"]),
                          data_dir=Path(tmp))
        return sched, calls

    def test_run_discovers_gates_and_ranks(self):
        with tempfile.TemporaryDirectory() as tmp:
            sched, calls = self._scheduler(tmp)
            summary = sched.run(now=NOW)
            self.assertEqual(summary["boards_run"], 1)
            self.assertEqual(summary["fetched"], 2)
            self.assertEqual(summary["new"], 2)
            self.assertEqual(summary["gate_passed"], 2)
            self.assertEqual(summary["rings"]["0"], 2)
            self.assertGreaterEqual(summary["ranked"], 1)
            self.assertEqual(calls["n"], 1)

    def test_second_run_same_day_is_not_due(self):
        with tempfile.TemporaryDirectory() as tmp:
            sched, calls = self._scheduler(tmp)
            sched.run(now=NOW)
            summary = sched.run(now=NOW + timedelta(hours=1))
            self.assertEqual(summary["boards_run"], 0)
            self.assertEqual(calls["n"], 1)

    def test_dedup_across_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            sched, calls = self._scheduler(tmp)
            sched.run(now=NOW)
            summary = sched.run(now=NOW + timedelta(hours=13))
            self.assertEqual(summary["fetched"], 2)
            self.assertEqual(summary["duplicates"], 2)
            self.assertEqual(summary["new"], 0)

    def test_top50_runs_more_often_than_others(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = Registry()
            reg.register("greenhouse", "A", lambda b: [],
                         boards=[{"slug": "top", "_top50": True},
                                 {"slug": "rest", "_top50": False}])
            sched = Scheduler(reg, data_dir=Path(tmp))
            sched.run(now=NOW)
            # 7h later: top-50 is due again (6h interval), the rest is not (12h).
            due = sched.due_boards(now=NOW + timedelta(hours=7))
            self.assertEqual([b["slug"] for _, b in due], ["top"])

    def test_failed_board_does_not_kill_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = Registry()
            reg.register("greenhouse", "A", lambda b: (_ for _ in ()).throw(RuntimeError("down")),
                         boards=[{"slug": "bad"}])
            reg.register("lever", "A", lambda b: [posting("https://x/1")],
                         boards=[{"slug": "ok"}])
            sched = Scheduler(reg, data_dir=Path(tmp))
            summary = sched.run(now=NOW)
            self.assertEqual(summary["boards_failed"], 1)
            self.assertEqual(summary["boards_run"], 1)
            self.assertEqual(len(summary["errors"]), 1)


if __name__ == "__main__":
    unittest.main()
