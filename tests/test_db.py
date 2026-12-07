"""SQLite schema tests (Plan §8 tracker, §10 storage). Stdlib unittest only."""

import json
import unittest

from hiremeorelse.db import (
    EXPECTED_TABLES,
    TRACKER_COLUMNS,
    connect,
    init_db,
    quarantine_corrupt_db,
    table_columns,
    total_cost_usd,
    tracker_columns,
)
from hiremeorelse.models import TrackerRow


class TestSchema(unittest.TestCase):
    def setUp(self):
        self.conn = connect(":memory:")
        init_db(self.conn)

    def tearDown(self):
        self.conn.close()

    def test_all_tables_exist(self):
        tables = {
            row[0]
            for row in self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        self.assertTrue(EXPECTED_TABLES <= tables, EXPECTED_TABLES - tables)

    def test_schema_version_recorded(self):
        row = self.conn.execute(
            "SELECT value FROM meta WHERE key='schema_version'"
        ).fetchone()
        self.assertEqual(row[0], "1")

    def test_tracker_has_exactly_19_columns(self):
        cols = tracker_columns(self.conn)
        self.assertEqual(len(cols), 19, cols)
        self.assertEqual(cols, TRACKER_COLUMNS)

    def test_tracker_columns_cover_plan_items(self):
        cols = set(tracker_columns(self.conn))
        for required in (
            "job_id", "position_title", "company", "source", "apply_url",
            "date_posted", "date_found", "date_applied", "follow_up_date",
            "last_update", "salary_normalised", "status", "notes",
        ):
            self.assertIn(required, cols)

    def test_tracker_row_dataclass_matches_schema(self):
        row = TrackerRow(job_id="abc123", position_title="Engineer", company="Acme")
        self.assertEqual(len(TRACKER_COLUMNS), len(row.__dataclass_fields__))
        self.assertEqual(list(row.__dataclass_fields__), TRACKER_COLUMNS)

    def test_tracker_insert_and_read(self):
        self.conn.execute(
            "INSERT INTO leads(id, title, company, source, apply_url) "
            "VALUES ('abc123', 'Engineer', 'Acme', 'Greenhouse', 'https://example.com/j/1')"
        )
        assessment = json.dumps({"fit_score": 82, "ghost_risk": "Low", "priority": "High"})
        self.conn.execute(
            "INSERT INTO tracker(job_id, position_title, company, status, assessment_json) "
            "VALUES ('abc123', 'Engineer', 'Acme', 'Discovered', ?)",
            (assessment,),
        )
        self.conn.commit()
        found = self.conn.execute(
            "SELECT assessment_json FROM tracker WHERE job_id='abc123'"
        ).fetchone()
        self.assertEqual(json.loads(found[0])["fit_score"], 82)

    def test_foreign_key_enforced(self):
        with self.assertRaises(Exception):
            self.conn.execute(
                "INSERT INTO tracker(job_id) VALUES ('no-such-lead')"
            )

    def test_cost_totals(self):
        self.conn.execute(
            "INSERT INTO costs(created_at, provider, model, cost_usd, purpose) "
            "VALUES ('2026-12-07', 'openai', 'model-x', 0.05, 'tailoring')"
        )
        self.conn.execute(
            "INSERT INTO costs(created_at, provider, model, cost_usd, purpose) "
            "VALUES ('2026-12-06', 'openai', 'model-x', 0.03, 'tailoring')"
        )
        self.conn.commit()
        self.assertAlmostEqual(total_cost_usd(self.conn), 0.08)
        self.assertAlmostEqual(total_cost_usd(self.conn, since="2026-12-07"), 0.05)

    def test_init_is_idempotent(self):
        init_db(self.conn)  # second run must not raise or duplicate
        self.assertEqual(len(tracker_columns(self.conn)), 19)

    def test_all_tables_have_expected_columns(self):
        self.assertIn("master_resume_text", table_columns(self.conn, "profiles"))
        self.assertIn("gate_reason", table_columns(self.conn, "leads"))
        self.assertIn("decision", table_columns(self.conn, "approvals"))
        self.assertIn("quiet_follow_ups", table_columns(self.conn, "heartbeat_log"))
        self.assertIn("cost_usd", table_columns(self.conn, "costs"))

    def test_table_columns_rejects_unknown_table(self):
        # Review fix (7 Dec 2026): PRAGMA identifiers cannot be
        # parameterised, so the table name is allowlisted.
        with self.assertRaises(ValueError):
            table_columns(self.conn, "tracker; DROP TABLE tracker; --")
        with self.assertRaises(ValueError):
            table_columns(self.conn, "sqlite_master")

    def test_approval_cards_table_exists(self):
        # Approval wiring (7 Dec 2026): the queue's SQLite store.
        self.assertIn("payload", table_columns(self.conn, "approval_cards"))
        self.assertIn("status", table_columns(self.conn, "approval_cards"))


class TestQuarantine(unittest.TestCase):
    def test_quarantine_renames_and_preserves_bytes(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hiremeorelse.db"
            path.write_bytes(b"garbage, not sqlite")
            target = quarantine_corrupt_db(path)
            self.assertFalse(path.exists())
            self.assertTrue(target.exists())
            self.assertEqual(target.read_bytes(), b"garbage, not sqlite")
            self.assertTrue(target.name.startswith("hiremeorelse.db.corrupt-"))

    def test_quarantine_missing_file_raises(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                quarantine_corrupt_db(Path(tmp) / "nope.db")


if __name__ == "__main__":
    unittest.main()
