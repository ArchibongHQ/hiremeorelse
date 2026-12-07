"""Tracker helper tests (Plan §8). Stdlib unittest only."""

import unittest

from hiremeorelse.tracker import follow_up_date, suggest_next_action


class TestTrackerHelpers(unittest.TestCase):
    def test_follow_up_is_plus_seven_days(self):
        self.assertEqual(follow_up_date("2026-12-01"), "2026-12-08")
        self.assertEqual(follow_up_date("2026-12-28"), "2027-01-04")

    def test_next_action_by_status(self):
        self.assertIn("approve", suggest_next_action("Awaiting Approval", 0).lower())
        self.assertIn("submit", suggest_next_action("Approved", 0).lower())
        self.assertIn("closed", suggest_next_action("Rejected", 0).lower())
        self.assertIn("closed", suggest_next_action("Offer", 0).lower())
        self.assertIn("interview", suggest_next_action("Interview", 0).lower())
        self.assertIn("manually", suggest_next_action("Manual Submission Required", 0).lower())

    def test_quiet_follow_up_after_seven_days(self):
        action = suggest_next_action("Submitted", 8)
        self.assertIn("follow-up", action.lower())
        self.assertIn("draft only", action.lower())

    def test_no_follow_up_before_seven_days(self):
        self.assertNotIn("follow-up", suggest_next_action("Submitted", 3).lower())

    def test_follow_up_cap_at_two_drafts(self):
        action = suggest_next_action("Submitted", 10, follow_ups_sent=2)
        self.assertIn("max 2", action)


if __name__ == "__main__":
    unittest.main()
