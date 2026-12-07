# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — approval queue persistence tests. AGPL-3.0.
"""The approval queue survives a restart (Phase 3 approval wiring,
7 Dec 2026). Before this, ApprovalQueue was a RAM-only dict: every
pending card vanished when the sidecar restarted. Cards — diff,
verification badge, fit breakdown, cost, LaTeX sources, diff-viewed
flag — now live in the ``approval_cards`` SQLite table and reload on
construction.

Stdlib only; no FastAPI, no live network.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers_p3 import make_card, verified_badge  # noqa: E402
from approval.approval import ApprovalCard, ApprovalQueue  # noqa: E402
from hiremeorelse.db import ApprovalCardStore, connect, init_db  # noqa: E402


def _store(tmp: Path) -> ApprovalCardStore:
    db_path = tmp / "queue.db"

    def _connect() -> sqlite3.Connection:
        conn = connect(str(db_path))
        init_db(conn)
        conn.row_factory = sqlite3.Row
        return conn

    return ApprovalCardStore(_connect)


class TestQueuePersistence(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_card_survives_restart_with_full_materials(self) -> None:
        store = _store(self.tmp)
        queue = ApprovalQueue(store=store)
        card = make_card("lead-100")
        card.resume_latex = "\\documentclass{article} RESUME"
        card.cover_letter_latex = "\\documentclass{article} LETTER"
        card.mark_diff_viewed()
        queue.add(card)
        # Simulate a sidecar restart: a new queue over the same store.
        reloaded = ApprovalQueue(store=_store(self.tmp))
        self.assertEqual(len(reloaded), 1)
        again = reloaded.get("lead-100")
        self.assertEqual(again.status, "pending")
        self.assertTrue(again.diff_viewed)
        self.assertEqual(again.resume_latex, "\\documentclass{article} RESUME")
        self.assertEqual(again.cover_letter_latex, "\\documentclass{article} LETTER")
        self.assertEqual(again.cost_usd, card.cost_usd)
        self.assertTrue(again.verification is not None and again.verification.passed)
        self.assertEqual(again.fit.total, card.fit.total)
        self.assertEqual(again.diff, card.diff)
        self.assertEqual(again.cover_letter_preview, card.cover_letter_preview)

    def test_approve_persists_status_across_restart(self) -> None:
        store = _store(self.tmp)
        queue = ApprovalQueue(store=store)
        queue.add(make_card("lead-101"))
        queue.mark_diff_viewed("lead-101")
        queue.approve("lead-101")
        reloaded = ApprovalQueue(store=_store(self.tmp))
        self.assertEqual(reloaded.get("lead-101").status, "approved")
        self.assertEqual(reloaded.pending(), [])

    def test_reject_persists_reason_across_restart(self) -> None:
        queue = ApprovalQueue(store=_store(self.tmp))
        queue.add(make_card("lead-102"))
        queue.reject("lead-102", "wrong field")
        reloaded = ApprovalQueue(store=_store(self.tmp))
        card = reloaded.get("lead-102")
        self.assertEqual(card.status, "rejected")
        self.assertEqual(card.rejection_reason, "wrong field")

    def test_batch_approve_persists(self) -> None:
        queue = ApprovalQueue(store=_store(self.tmp))
        for cid in ("lead-103", "lead-104"):
            queue.add(make_card(cid))
            queue.mark_diff_viewed(cid)
        queue.approve_batch(["lead-103", "lead-104"])
        reloaded = ApprovalQueue(store=_store(self.tmp))
        self.assertEqual(
            {c.card_id for c in reloaded.decided()}, {"lead-103", "lead-104"})

    def test_update_card_persists_and_resets_diff_viewed(self) -> None:
        queue = ApprovalQueue(store=_store(self.tmp))
        card = make_card("lead-105")
        queue.add(card)
        queue.mark_diff_viewed("lead-105")
        # A new diff (from the P2 re-run after an edit) resets the flag:
        # the user must review the new diff before batch approval.
        queue.update_card("lead-105", resume_latex="NEW LATEX",
                          diff={"added": ["new bullet"]},
                          verification=verified_badge())
        reloaded = ApprovalQueue(store=_store(self.tmp))
        again = reloaded.get("lead-105")
        self.assertEqual(again.resume_latex, "NEW LATEX")
        self.assertEqual(again.diff["added"], ["new bullet"])
        self.assertFalse(again.diff_viewed)

    def test_duplicate_add_still_refused_with_store(self) -> None:
        queue = ApprovalQueue(store=_store(self.tmp))
        queue.add(make_card("lead-106"))
        with self.assertRaises(ValueError):
            queue.add(make_card("lead-106"))

    def test_ram_only_queue_still_works_without_store(self) -> None:
        queue = ApprovalQueue()
        queue.add(make_card("lead-107"))
        self.assertEqual(len(queue.pending()), 1)

    def test_corrupt_stored_row_is_skipped_not_fatal(self) -> None:
        store = _store(self.tmp)
        queue = ApprovalQueue(store=store)
        queue.add(make_card("lead-108"))
        # Corrupt one row's payload by hand, and one card's status.
        db_path = self.tmp / "queue.db"
        conn = connect(str(db_path))
        conn.execute(
            "UPDATE approval_cards SET payload=? WHERE card_id=?",
            ("{not json!!", "lead-108"),
        )
        conn.commit()
        conn.close()
        reloaded = ApprovalQueue(store=_store(self.tmp))
        self.assertEqual(len(reloaded), 0)
        self.assertTrue(any("lead-108" in e for e in reloaded.load_errors))

    def test_storage_round_trip_is_lossless(self) -> None:
        card = make_card("lead-109")
        card.resume_latex = "R"
        card.cover_letter_latex = "C"
        card.mark_diff_viewed()
        rebuilt = ApprovalCard.from_storage_dict(card.to_storage_dict())
        self.assertEqual(rebuilt.to_storage_dict(), card.to_storage_dict())

    def test_remove_deletes_from_store(self) -> None:
        queue = ApprovalQueue(store=_store(self.tmp))
        queue.add(make_card("lead-110"))
        queue.remove("lead-110")
        self.assertEqual(len(ApprovalQueue(store=_store(self.tmp))), 0)


if __name__ == "__main__":
    unittest.main()
