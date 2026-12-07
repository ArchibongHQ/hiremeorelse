# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — native desktop notifications. AGPL-3.0.
"""Tests for the reminder scheduler (notifications/notifications.py).

The scheduler is pure decision logic with an injected clock: every
test drives it with a fixed datetime, so no test ever waits on a
real schedule.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from notifications.notifications import (
    DEFAULT_QUIET_END,
    DEFAULT_QUIET_START,
    NotificationError,
    NotificationEvent,
    NotificationSettings,
    NotificationStore,
    ReminderScheduler,
)

TUESDAY_08 = datetime(2026, 12, 8, 8, 0)   # outside quiet hours
TUESDAY_23 = datetime(2026, 12, 8, 23, 0)  # inside quiet hours (22:00-07:00)
TUESDAY_0630 = datetime(2026, 12, 8, 6, 30)  # inside overnight quiet
TUESDAY_0730 = datetime(2026, 12, 8, 7, 30)  # just after quiet ends


def _on_settings(**overrides) -> NotificationSettings:
    base = {"enabled": True, "approvals": True, "digest": True,
            "submitted": True, "new_roles": True}
    base.update(overrides)
    return NotificationSettings(**base)


def _scheduler(settings=None, clock=lambda: TUESDAY_08):
    tmp = tempfile.TemporaryDirectory()
    store = NotificationStore(Path(tmp.name) / "notifications.json")
    sched = ReminderScheduler(settings or _on_settings(), store, clock=clock)
    sched._tmp = tmp  # keep the temp dir alive for the test
    return sched


class TestSettings(unittest.TestCase):
    def test_defaults_are_all_off(self):
        s = NotificationSettings()
        self.assertFalse(s.enabled)
        self.assertFalse(s.approvals)
        self.assertFalse(s.digest)
        self.assertFalse(s.submitted)
        self.assertFalse(s.new_roles)
        self.assertEqual(s.quiet_start, DEFAULT_QUIET_START)
        self.assertEqual(s.quiet_end, DEFAULT_QUIET_END)

    def test_bad_quiet_time_rejected(self):
        with self.assertRaises(NotificationError):
            NotificationSettings(quiet_start="25:00")
        with self.assertRaises(NotificationError):
            NotificationSettings(quiet_end="7am")

    def test_non_bool_toggle_rejected(self):
        with self.assertRaises(NotificationError):
            NotificationSettings(enabled="yes")  # type: ignore[arg-type]

    def test_unknown_key_rejected(self):
        with self.assertRaises(NotificationError):
            NotificationSettings.from_dict({"enabled": True, "carrier_pigeon": True})

    def test_round_trip(self):
        s = _on_settings(quiet_start="21:30")
        self.assertEqual(NotificationSettings.from_dict(s.to_dict()), s)


class TestQuietHours(unittest.TestCase):
    def test_overnight_window(self):
        sched = _scheduler()
        self.assertTrue(sched.in_quiet_hours(TUESDAY_23))
        self.assertTrue(sched.in_quiet_hours(TUESDAY_0630))
        self.assertFalse(sched.in_quiet_hours(TUESDAY_0730))
        self.assertFalse(sched.in_quiet_hours(TUESDAY_08))

    def test_daytime_window(self):
        sched = _scheduler(NotificationSettings(
            quiet_start="12:00", quiet_end="13:00"))
        self.assertTrue(sched.in_quiet_hours(datetime(2026, 12, 8, 12, 30)))
        self.assertFalse(sched.in_quiet_hours(datetime(2026, 12, 8, 13, 30)))


class TestApprovals(unittest.TestCase):
    def test_fires_when_pending(self):
        sched = _scheduler()
        events = sched.check(TUESDAY_08, {"pending_approvals": 3})
        kinds = [e.kind for e in events]
        self.assertIn("approvals", kinds)
        ev = [e for e in events if e.kind == "approvals"][0]
        self.assertIn("3", ev.body)
        self.assertNotIn("cover", ev.body.lower())

    def test_empty_queue_is_silent(self):
        sched = _scheduler()
        self.assertEqual(sched.check(TUESDAY_08, {"pending_approvals": 0}), [])

    def test_no_repeat_for_same_count(self):
        sched = _scheduler()
        sched.check(TUESDAY_08, {"pending_approvals": 3})
        # Same snapshot, later the same day: no second event.
        self.assertEqual(
            [e for e in sched.check(datetime(2026, 12, 8, 10, 0),
                                    {"pending_approvals": 3})
             if e.kind == "approvals"], [])

    def test_refires_when_count_changes(self):
        sched = _scheduler()
        sched.check(TUESDAY_08, {"pending_approvals": 3})
        events = sched.check(datetime(2026, 12, 8, 10, 0),
                             {"pending_approvals": 5})
        self.assertEqual(len([e for e in events if e.kind == "approvals"]), 1)

    def test_refires_after_24h_with_same_count(self):
        sched = _scheduler()
        sched.check(TUESDAY_08, {"pending_approvals": 3})
        events = sched.check(datetime(2026, 12, 9, 8, 30),
                             {"pending_approvals": 3})
        self.assertEqual(len([e for e in events if e.kind == "approvals"]), 1)

    def test_off_toggle_is_silent(self):
        sched = _scheduler(_on_settings(approvals=False))
        self.assertEqual(
            [e for e in sched.check(TUESDAY_08, {"pending_approvals": 3})
             if e.kind == "approvals"], [])

    def test_master_off_is_silent(self):
        sched = _scheduler(NotificationSettings())
        self.assertEqual(sched.check(TUESDAY_08, {"pending_approvals": 3}), [])

    def test_quiet_hours_are_silent(self):
        sched = _scheduler()
        self.assertEqual(sched.check(TUESDAY_23, {"pending_approvals": 3}), [])


class TestDigest(unittest.TestCase):
    TIMES = ["07:00", "13:00", "19:00"]

    def test_fires_once_per_slot_when_something_to_report(self):
        sched = _scheduler()
        events = sched.check(datetime(2026, 12, 8, 7, 5),
                             {"pending_approvals": 2}, self.TIMES)
        self.assertEqual(len([e for e in events if e.kind == "digest"]), 1)
        # Same slot again: no repeat.
        events = sched.check(datetime(2026, 12, 8, 7, 20),
                             {"pending_approvals": 2}, self.TIMES)
        self.assertEqual([e for e in events if e.kind == "digest"], [])

    def test_next_slot_fires(self):
        sched = _scheduler()
        sched.check(datetime(2026, 12, 8, 7, 5),
                    {"pending_approvals": 2}, self.TIMES)
        events = sched.check(datetime(2026, 12, 8, 13, 5),
                             {"pending_approvals": 2}, self.TIMES)
        self.assertEqual(len([e for e in events if e.kind == "digest"]), 1)

    def test_no_digest_before_slot_time(self):
        sched = _scheduler()
        self.assertEqual(
            [e for e in sched.check(datetime(2026, 12, 8, 6, 30),
                                    {"pending_approvals": 2}, self.TIMES)
             if e.kind == "digest"], [])

    def test_no_digest_when_nothing_to_report(self):
        sched = _scheduler()
        self.assertEqual(
            sched.check(datetime(2026, 12, 8, 7, 5),
                        {"pending_approvals": 0}, self.TIMES), [])


class TestSubmittedAndNewRoles(unittest.TestCase):
    def test_submitted_event(self):
        sched = _scheduler()
        events = sched.check(TUESDAY_08, {"submitted_today": 2})
        ev = [e for e in events if e.kind == "submitted"]
        self.assertEqual(len(ev), 1)
        self.assertIn("2 submitted", ev[0].body)

    def test_manual_submission_in_body(self):
        sched = _scheduler()
        events = sched.check(TUESDAY_08,
                             {"submitted_today": 1, "manual_today": 1})
        ev = [e for e in events if e.kind == "submitted"][0]
        self.assertIn("manual submission", ev.body)

    def test_new_roles_event_lists_titles_only(self):
        sched = _scheduler()
        roles = [{"title": "Backend Engineer", "company": "Acme"},
                 {"title": "Data Analyst", "company": "Beta"}]
        events = sched.check(TUESDAY_08, {"new_roles_today": roles})
        ev = [e for e in events if e.kind == "new_roles"]
        self.assertEqual(len(ev), 1)
        self.assertIn("Backend Engineer at Acme", ev[0].body)
        self.assertIn("Data Analyst at Beta", ev[0].body)

    def test_new_roles_caps_titles_at_three(self):
        sched = _scheduler()
        roles = [{"title": f"Role {i}", "company": "Co"} for i in range(5)]
        events = sched.check(TUESDAY_08, {"new_roles_today": roles})
        ev = [e for e in events if e.kind == "new_roles"][0]
        self.assertIn("and 2 more", ev.body)


class TestDueAckTest(unittest.TestCase):
    def test_due_returns_pending_outside_quiet(self):
        sched = _scheduler()
        sched.check(TUESDAY_08, {"pending_approvals": 2})
        # Only approvals fired (no times passed to check), so exactly 1.
        self.assertEqual(len(sched.due(TUESDAY_08)), 1)

    def test_due_withholds_in_quiet_hours(self):
        sched = _scheduler()
        sched.check(TUESDAY_08, {"pending_approvals": 2})
        self.assertEqual(sched.due(TUESDAY_23), [])

    def test_test_event_bypasses_toggles_and_quiet(self):
        sched = _scheduler(NotificationSettings())  # everything off
        ev = sched.test_event(TUESDAY_23)
        self.assertEqual(ev.kind, "test")
        self.assertEqual(sched.due(TUESDAY_23), [ev])

    def test_ack_removes_event(self):
        sched = _scheduler()
        sched.check(TUESDAY_08, {"pending_approvals": 2})
        ev = sched.due(TUESDAY_08)[0]
        self.assertTrue(sched.ack(ev.id))
        self.assertEqual(sched.due(TUESDAY_08), [])
        self.assertFalse(sched.ack(ev.id))
        self.assertFalse(sched.ack("no-such-id"))

    def test_events_persist_across_scheduler_instances(self):
        tmp = tempfile.TemporaryDirectory()
        path = Path(tmp.name) / "notifications.json"
        store = NotificationStore(path)
        s1 = ReminderScheduler(_on_settings(), store, clock=lambda: TUESDAY_08)
        s1.check(TUESDAY_08, {"pending_approvals": 2})
        s2 = ReminderScheduler(_on_settings(), NotificationStore(path),
                               clock=lambda: TUESDAY_08)
        self.assertEqual(len(s2.due(TUESDAY_08)), 1)

    def test_corrupt_store_reads_as_empty(self):
        tmp = tempfile.TemporaryDirectory()
        path = Path(tmp.name) / "notifications.json"
        path.write_text("{not json")
        store = NotificationStore(path)
        self.assertEqual(store.pending, [])
        sched = ReminderScheduler(_on_settings(), store,
                                  clock=lambda: TUESDAY_08)
        self.assertEqual(len(sched.check(TUESDAY_08,
                                         {"pending_approvals": 1})), 1)


class TestEventShape(unittest.TestCase):
    def test_to_dict_round_trip(self):
        ev = NotificationEvent(kind="approvals", title="T", body="B",
                               created_at="2026-12-08T08:00:00",
                               dedup_key="3")
        self.assertEqual(NotificationEvent.from_dict(ev.to_dict()).to_dict(),
                         ev.to_dict())

    def test_store_json_is_plain_data(self):
        sched = _scheduler()
        sched.check(TUESDAY_08, {"pending_approvals": 1})
        raw = json.loads(Path(sched.store.path).read_text())
        self.assertIn("pending", raw)
        self.assertIn("last_fired", raw)


if __name__ == "__main__":
    unittest.main()
