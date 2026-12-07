"""Tests for the Design Taste gate waivers file.

The waivers file (docs/design-gate-waivers.json) is the machine-readable
record of the waivers that close the gate. These tests pin its shape:
every entry must name a rule and give a written reason, locations must
be real substrings (never empty), and no waiver may target a rule that
can only ever be a real FAIL — the waivers cover CANNOT-CHECK groups
only. The gate itself (gate.mjs --waivers) is the proof the waivers
cover the findings; this test only guards the file against typos and
silent scope creep.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
WAIVERS_FILE = REPO_ROOT / "docs" / "design-gate-waivers.json"

# Rules that may only ever be reported as CANNOT-CHECK by the gate
# (tool limitations), never as a real FAIL. A waiver naming any other
# rule would be waiving a design defect, not a tool limitation.
WAIVABLE_RULES = {"C-NOPAIRS", "T-EXOTIC", "MO-NODUMP"}


def load_waivers():
    with open(WAIVERS_FILE, encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, dict):
        return data["waivers"]
    return data


class TestDesignGateWaivers(unittest.TestCase):
    def test_waivers_file_is_valid_json_list(self):
        waivers = load_waivers()
        self.assertIsInstance(waivers, list)
        self.assertGreater(len(waivers), 0)

    def test_every_waiver_has_rule_and_written_reason(self):
        for waiver in load_waivers():
            self.assertIsInstance(waiver.get("rule"), str)
            self.assertTrue(waiver["rule"].strip())
            self.assertIsInstance(waiver.get("reason"), str)
            self.assertTrue(waiver["reason"].strip())

    def test_location_is_null_or_non_empty_substring(self):
        for waiver in load_waivers():
            location = waiver.get("location", None)
            self.assertTrue(
                location is None
                or (isinstance(location, str) and location.strip()),
                f"waiver {waiver.get('rule')} has an empty location, "
                "which would silently match nothing or everything",
            )

    def test_no_waiver_targets_a_real_fail_rule(self):
        for waiver in load_waivers():
            self.assertIn(
                waiver["rule"],
                WAIVABLE_RULES,
                f"waiver {waiver['rule']} targets a rule that can be a "
                "real FAIL — waivers cover CANNOT-CHECK groups only",
            )

    def test_all_cannot_check_groups_are_covered(self):
        covered = {
            (w["rule"], w.get("location")) for w in load_waivers()
        }
        expected = {
            ("C-NOPAIRS", "assets/index-"),
            ("T-EXOTIC", "assets/index-"),
            ("C-NOPAIRS", "landing-extracted.css"),
            ("C-NOPAIRS", "landing.html"),
            ("MO-NODUMP", None),
        }
        self.assertEqual(covered, expected)


if __name__ == "__main__":
    unittest.main()
