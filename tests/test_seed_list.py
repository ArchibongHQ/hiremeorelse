"""Tests for the real employer seed list (data/seed_employers.json).

The seed list is content, not code: every board in it was validated live
against its ATS feed on 7 Dec 2026 (see docs/seed-list-validation.md).
These tests run offline — they check the file's shape, not the network.
"""

import json
import unittest
from pathlib import Path

from discovery import registry

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "data" / "seed_employers.json"
CANDIDATES = ROOT / "data" / "seed_candidates.json"

# Every seed entry must name a Tier A adapter the repo can actually fetch.
TIER_A = registry.TIER_A_MODULES
# Board fields each source's adapter requires (see discovery/<source>.py).
REQUIRED_BOARD_FIELDS = {
    "workday": ("company", "tenant", "shard", "site"),
}
DEFAULT_REQUIRED_BOARD_FIELDS = ("company", "slug")


class TestSeedList(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = registry.load_seed_list(SEED)

    def test_seed_list_is_real_scale(self):
        # ~500 boards (plan: ~500 employers ≈ 100–300k roles).
        self.assertGreaterEqual(len(self.entries), 400)
        self.assertLessEqual(len(self.entries), 700)

    def test_exactly_fifty_top50(self):
        top50 = [e for e in self.entries if e["top50"]]
        self.assertEqual(len(top50), 50)

    def test_all_sources_are_tier_a(self):
        for entry in self.entries:
            with self.subTest(entry=entry):
                self.assertIn(entry["source"], TIER_A)

    def test_no_duplicate_boards(self):
        seen = set()
        for entry in self.entries:
            board = entry["board"]
            key = (entry["source"], board.get("slug") or board.get("tenant"))
            self.assertNotIn(key, seen, f"duplicate board: {key}")
            seen.add(key)

    def test_every_board_has_required_fields(self):
        for entry in self.entries:
            required = REQUIRED_BOARD_FIELDS.get(
                entry["source"], DEFAULT_REQUIRED_BOARD_FIELDS)
            with self.subTest(entry=entry):
                for field in required:
                    self.assertIn(field, entry["board"])
                    self.assertTrue(str(entry["board"][field]).strip())

    def test_every_shippable_source_has_boards(self):
        sources = {e["source"] for e in self.entries}
        # Seven of the nine Tier A adapters are represented. Recruitee and
        # Breezy are absent on purpose: their feeds are live but the repo
        # adapters crash on real payloads (see docs/seed-list-validation.md
        # "Blockers"), so no board of theirs can ship until the adapters
        # are fixed. The seed list must not contain boards the scheduler
        # cannot fetch.
        self.assertEqual(sources, set(TIER_A) - {"recruitee", "breezy"})
        self.assertNotIn("recruitee", sources)
        self.assertNotIn("breezy", sources)

    def test_register_seed_list_registers_all_adapters(self):
        reg = registry.Registry()
        added = reg.register_seed_list(SEED)
        self.assertEqual(added, len(self.entries))
        self.assertEqual(len(reg.all_boards()), len(self.entries))
        # Only the sources present in the seed list register an adapter
        # (Recruitee/Breezy have no boards — see above).
        for name in {e["source"] for e in self.entries}:
            self.assertIsNotNone(reg.get(name))
            self.assertEqual(reg.get(name).tier, "A")

    def test_candidates_file_covers_seed_list(self):
        """Every seed board must trace to a probed candidate (provenance)."""
        candidates = json.loads(CANDIDATES.read_text())
        cand_keys = {
            (c["source"], c["board"].get("slug") or c["board"].get("tenant"))
            for c in candidates
        }
        for entry in self.entries:
            key = (entry["source"],
                   entry["board"].get("slug") or entry["board"].get("tenant"))
            with self.subTest(entry=entry):
                self.assertIn(key, cand_keys)


if __name__ == "__main__":
    unittest.main()
