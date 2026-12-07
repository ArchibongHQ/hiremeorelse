"""SQLite schema (Plan v2.0 §8, §10).

Tables: profiles, leads, applications, tracker, approvals,
heartbeat_log, costs. Stdlib sqlite3 only; foreign keys enforced.
Database file lives under the user's data directory, never in the repo.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_VERSION = 2

# The 20 tracker columns (Plan §8 superset). Order is the spreadsheet
# column order. See models.TrackerRow for how §8 items map onto them:
# assessment_json holds fit score + breakdown, gate/rejection reason,
# ghost-job risk and priority/flag; materials_json holds the tailored
# resume (PDF + LaTeX links) and cover-letter link; contacts_json holds
# connections, contact 1 and referral. resume_via_form records whether
# the application went in through an online form rather than a résumé
# upload (the Notion template's "Résumé Form?" column, added 7 Dec 2026)
# — distinct from materials_json, which says what was attached, not how
# it was submitted. Next action is auto-suggested (tracker.py), not a
# stored column.
TRACKER_COLUMNS = [
    "job_id",
    "position_title",
    "company",
    "industry",
    "role_family",
    "location_work_mode",
    "source",
    "apply_url",
    "date_posted",
    "date_found",
    "date_applied",
    "follow_up_date",
    "last_update",
    "assessment_json",
    "salary_normalised",
    "materials_json",
    "contacts_json",
    "status",
    "resume_via_form",
    "notes",
]

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    linkedin_url TEXT NOT NULL DEFAULT '',
    master_resume_text TEXT NOT NULL DEFAULT '',
    voice_sample TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS leads (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    company TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    work_mode TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL,
    apply_url TEXT NOT NULL UNIQUE,
    date_posted TEXT NOT NULL DEFAULT '',
    date_found TEXT NOT NULL DEFAULT '',
    fit_score REAL,
    gate_passed INTEGER,
    gate_reason TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id TEXT NOT NULL REFERENCES leads(id),
    status TEXT NOT NULL DEFAULT 'Discovered',
    tailored_resume_path TEXT NOT NULL DEFAULT '',
    tailored_resume_latex_path TEXT NOT NULL DEFAULT '',
    cover_letter_path TEXT NOT NULL DEFAULT '',
    cost_usd REAL NOT NULL DEFAULT 0.0,
    date_applied TEXT NOT NULL DEFAULT '',
    follow_up_date TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS tracker (
    job_id TEXT PRIMARY KEY REFERENCES leads(id),
    position_title TEXT NOT NULL DEFAULT '',
    company TEXT NOT NULL DEFAULT '',
    industry TEXT NOT NULL DEFAULT '',
    role_family TEXT NOT NULL DEFAULT '',
    location_work_mode TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    apply_url TEXT NOT NULL DEFAULT '',
    date_posted TEXT NOT NULL DEFAULT '',
    date_found TEXT NOT NULL DEFAULT '',
    date_applied TEXT NOT NULL DEFAULT '',
    follow_up_date TEXT NOT NULL DEFAULT '',
    last_update TEXT NOT NULL DEFAULT '',
    assessment_json TEXT NOT NULL DEFAULT '{}',
    salary_normalised TEXT NOT NULL DEFAULT '',
    materials_json TEXT NOT NULL DEFAULT '{}',
    contacts_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'Discovered',
    resume_via_form INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER NOT NULL REFERENCES applications(id),
    decision TEXT NOT NULL DEFAULT 'pending',
    reason TEXT NOT NULL DEFAULT '',
    decided_at TEXT NOT NULL DEFAULT ''
);

-- Approval queue cards (Phase 3 approval wiring, 7 Dec 2026): the full
-- card payload, so the queue survives a sidecar restart. The RAM-only
-- queue lost every pending card on restart; this table is the queue's
-- store. ``payload`` is the ApprovalCard storage dict (see
-- approval.approval.ApprovalCard.to_storage_dict): job fields, fit
-- breakdown, diff, cover-letter preview, LaTeX sources, verification
-- badge, cost, status, diff-viewed flag and decision fields.
CREATE TABLE IF NOT EXISTS approval_cards (
    card_id TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'pending',
    payload TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS heartbeat_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sent_at TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'digest',
    new_high_fit_roles INTEGER NOT NULL DEFAULT 0,
    pending_approvals INTEGER NOT NULL DEFAULT 0,
    quiet_follow_ups INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS costs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0.0,
    purpose TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_leads_company ON leads(company);
CREATE INDEX IF NOT EXISTS idx_applications_lead ON applications(lead_id);
CREATE INDEX IF NOT EXISTS idx_applications_status ON applications(status);
CREATE INDEX IF NOT EXISTS idx_tracker_status ON tracker(status);
CREATE INDEX IF NOT EXISTS idx_costs_created ON costs(created_at);
CREATE INDEX IF NOT EXISTS idx_approval_cards_status ON approval_cards(status);
"""

EXPECTED_TABLES = {
    "meta",
    "profiles",
    "leads",
    "applications",
    "tracker",
    "approvals",
    "approval_cards",
    "heartbeat_log",
    "costs",
}


def connect(path: str) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys on. Use ':memory:' for tests."""
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """Create all tables. Safe to call on an existing database."""
    conn.executescript(SCHEMA_SQL)
    # Migration (7 Dec 2026, schema v2): databases created by v1 have no
    # resume_via_form column. CREATE TABLE IF NOT EXISTS leaves them
    # untouched, so add the column in place instead — existing rows keep
    # their data and default to 0 (not submitted via a form). No user
    # data is rewritten or dropped.
    cols = [row[1] for row in conn.execute("PRAGMA table_info(tracker)")]
    if "resume_via_form" not in cols:
        conn.execute(
            "ALTER TABLE tracker ADD COLUMN"
            " resume_via_form INTEGER NOT NULL DEFAULT 0"
        )
    conn.execute(
        "INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)",
        (str(SCHEMA_VERSION),),
    )
    conn.commit()


def table_columns(conn: sqlite3.Connection, table: str) -> list[str]:
    # PRAGMA identifiers cannot be parameterised, so the table name is
    # allowlisted (review fix, 7 Dec 2026) — never interpolated unchecked.
    if table not in EXPECTED_TABLES:
        raise ValueError(f"unknown table {table!r}")
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]


def tracker_columns(conn: sqlite3.Connection) -> list[str]:
    return table_columns(conn, "tracker")


def total_cost_usd(conn: sqlite3.Connection, since: str | None = None) -> float:
    """Total recorded LLM cost; optionally only rows on/after an ISO date."""
    if since is None:
        row = conn.execute("SELECT COALESCE(SUM(cost_usd), 0.0) FROM costs").fetchone()
    else:
        row = conn.execute(
            "SELECT COALESCE(SUM(cost_usd), 0.0) FROM costs WHERE created_at >= ?",
            (since,),
        ).fetchone()
    return float(row[0])


def quarantine_corrupt_db(path: str | Path) -> Path:
    """Rename a corrupt database file aside — never delete it.

    The corrupt file is kept at ``<name>.corrupt-<UTC timestamp>`` so
    nothing is lost: the damage can be inspected or recovered by hand,
    and a fresh database takes the original path. Returns the new
    path. Raises :class:`FileNotFoundError` when there is no file to
    quarantine.
    """
    import os
    from datetime import datetime, timezone

    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"no database file to quarantine: {path}")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = path.with_name(f"{path.name}.corrupt-{stamp}")
    counter = 1
    while target.exists():
        counter += 1
        target = path.with_name(f"{path.name}.corrupt-{stamp}-{counter}")
    os.replace(path, target)
    return target


# ---------------------------------------------------------------------------
# Approval queue persistence (Phase 3 approval wiring, 7 Dec 2026)
# ---------------------------------------------------------------------------
class ApprovalCardStore:
    """SQLite store behind :class:`approval.approval.ApprovalQueue`.

    The queue takes a duck-typed store (``load_all`` / ``save`` /
    ``delete``) so the approval package stays self-contained and never
    imports this module; this class is the production implementation.
    ``connect_fn`` must return an initialised connection (schema
    created) — the sidecar passes its quarantine-aware
    ``SidecarState.connect`` so a corrupt DB is quarantined before
    the queue loads, instead of failing startup.
    """

    def __init__(self, connect_fn) -> None:
        self._connect_fn = connect_fn
        # Payload rows that could not be parsed as JSON (torn writes).
        # They are skipped by the queue, never invented or repaired;
        # see ApprovalQueue.load_errors.
        self.load_errors: list[str] = []

    def load_all(self) -> list[dict]:
        """All stored card payloads, oldest first.

        Rows whose payload is not a JSON object are skipped and
        recorded in :attr:`load_errors` (with their card id) instead
        of failing the whole queue load.
        """
        import json

        self.load_errors = []
        conn = self._connect_fn()
        try:
            rows = conn.execute(
                "SELECT card_id, payload FROM approval_cards"
                " ORDER BY created_at, card_id"
            ).fetchall()
        finally:
            conn.close()
        cards: list[dict] = []
        for card_id, raw in rows:
            try:
                data = json.loads(raw)
            except (TypeError, ValueError) as exc:
                self.load_errors.append(
                    f"stored card {card_id!r} has an unreadable payload: {exc}"
                )
                continue
            if not isinstance(data, dict):
                self.load_errors.append(
                    f"stored card {card_id!r} payload is not an object"
                )
                continue
            cards.append(data)
        return cards

    def save(self, card: dict) -> None:
        """Upsert one card's storage dict (see ``to_storage_dict``)."""
        import json
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc).isoformat()
        conn = self._connect_fn()
        try:
            conn.execute(
                "INSERT INTO approval_cards"
                " (card_id, status, payload, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?)"
                " ON CONFLICT(card_id) DO UPDATE SET"
                " status=excluded.status, payload=excluded.payload,"
                " updated_at=excluded.updated_at",
                (card["card_id"], card.get("status", "pending"),
                 json.dumps(card), now, now),
            )
            conn.commit()
        finally:
            conn.close()

    def delete(self, card_id: str) -> None:
        conn = self._connect_fn()
        try:
            conn.execute(
                "DELETE FROM approval_cards WHERE card_id = ?", (card_id,)
            )
            conn.commit()
        finally:
            conn.close()
