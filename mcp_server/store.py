# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 4 MCP Server + Heartbeat. AGPL-3.0.
"""Data access for the MCP tools — read-only imports of the P0/P1/P2/P3
packages, plus SQLite reads of the P0 tracker database.

Assumptions (recorded, because no earlier phase defines them):

- The tracker database lives at ``~/.hiremeorelse/hiremeorelse.db``
  by default (the P1 data dir is ``~/.hiremeorelse``; P0 defines the
  schema but no default path). Override with the
  ``HIREMEORELSE_DB`` env var or the ``db_path`` argument.
- When the database file does not exist (fresh install, no discovery
  run yet), every read returns an honest empty result — the tools
  never invent data.
- Phase packages are located by env vars (``HIREMEORELSE_P0_ROOT``,
  ``HIREMEORELSE_P1_ROOT``, ``HIREMEORELSE_P2_ROOT``,
  ``HIREMEORELSE_P3_ROOT``) or the staging defaults below. A phase
  package that cannot be imported makes the tools that need it return
  a JSON-RPC error saying so, instead of a fabricated answer.
- The P3 approval queue is in-memory only (``ApprovalQueue`` holds
  no database), so ``get_pending_approvals`` reads the P0 tables:
  ``applications`` rows with status ``Awaiting Approval`` joined to
  ``leads`` and the ``tracker`` row. Diff / verification metadata
  come from the tracker JSON columns *only when present* — the P3
  pipeline stores them there when it runs; otherwise they are
  reported as unavailable, never invented.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

# --- phase package locations (read-only) --------------------------------
DEFAULT_PHASE_ROOTS = {
    "p0": Path("~/workspace/scratch/hiremeorelse-build/p0-foundation").expanduser(),
    "p1": Path("~/workspace/scratch/hiremeorelse-build/p1-discovery").expanduser(),
    "p2": Path("~/workspace/scratch/hiremeorelse-build/p2-tailoring").expanduser(),
    "p3": Path("~/workspace/scratch/hiremeorelse-build/p3-approval").expanduser(),
}

ENV_PHASE_ROOTS = {
    "p0": "HIREMEORELSE_P0_ROOT",
    "p1": "HIREMEORELSE_P1_ROOT",
    "p2": "HIREMEORELSE_P2_ROOT",
    "p3": "HIREMEORELSE_P3_ROOT",
}

DEFAULT_DATA_DIR = Path("~/.hiremeorelse").expanduser()
DEFAULT_DB_PATH = DEFAULT_DATA_DIR / "hiremeorelse.db"

# Statuses that count as "a response arrived" for the response rate
# (PRD §11: get_tracker_summary returns a response rate). A row counts
# as responded when it reached Interview / Offer / Rejected *after*
# having been applied (date_applied set); the denominator is every
# row with date_applied set.
RESPONSE_STATUSES = ("Interview", "Offer", "Rejected")


class PhaseUnavailableError(RuntimeError):
    """A phase package the tool needs could not be imported."""


# Package each phase root holds, for the integrated-tree check below.
_PHASE_PACKAGES = {"p0": "hiremeorelse", "p1": "discovery", "p2": "tailoring", "p3": "approval"}


def phase_root(phase: str) -> Path:
    """Root dir holding one phase package (env override wins).

    In the integrated repo tree all phase packages live in the repo
    root (the parent of this file's package), so prefer that when the
    package is there; otherwise fall back to the staging defaults.
    """
    env_var = ENV_PHASE_ROOTS[phase]
    if os.environ.get(env_var):
        return Path(os.environ[env_var]).expanduser()
    repo_root = Path(__file__).resolve().parent.parent
    if (repo_root / _PHASE_PACKAGES[phase]).is_dir():
        return repo_root
    return DEFAULT_PHASE_ROOTS[phase]


def ensure_phase_on_path(phase: str) -> Path:
    """Add a phase root to ``sys.path`` (idempotent). Returns the root."""
    root = phase_root(phase)
    text = str(root)
    if text not in sys.path:
        sys.path.insert(0, text)
    return root


def import_phase_module(phase: str, module: str):
    """Import ``module`` from a phase package, or raise PhaseUnavailableError."""
    ensure_phase_on_path(phase)
    try:
        import importlib

        return importlib.import_module(module)
    except ImportError as exc:
        raise PhaseUnavailableError(
            f"phase {phase} package ({module}) is not available at "
            f"{phase_root(phase)}: {exc}"
        ) from exc


def db_path_from_env() -> Path:
    """Database path: ``HIREMEORELSE_DB`` env var, else the default."""
    if os.environ.get("HIREMEORELSE_DB"):
        return Path(os.environ["HIREMEORELSE_DB"]).expanduser()
    return DEFAULT_DB_PATH


# --- SQLite reads ---------------------------------------------------------

def _connect(db_path: str | Path | None) -> sqlite3.Connection | None:
    """Open a read connection, or None when the DB file does not exist.

    A missing database is not an error here — it means nothing has
    been discovered/tracked yet, so reads return empty results.
    """
    path = Path(db_path) if db_path else db_path_from_env()
    if not path.exists():
        return None
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn


def _json_or_empty(text: str | None) -> dict:
    if not text:
        return {}
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def _rows(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict]:
    return [dict(row) for row in conn.execute(sql, params)]


@dataclass
class Store:
    """Read access to the P0 tracker database (plus heartbeat log writes)."""

    db_path: str | Path | None = None

    def path(self) -> Path:
        return Path(self.db_path) if self.db_path else db_path_from_env()

    def exists(self) -> bool:
        return self.path().exists()

    # -- profiles ---------------------------------------------------------
    def load_profile(self) -> dict:
        """Latest profile row (master resume + contact), or {} when none.

        Latest wins: a re-uploaded master resume replaces the previous
        one (review fix, 7 Dec 2026 — the old ORDER BY id LIMIT 1
        returned the FIRST upload forever).
        """
        conn = _connect(self.db_path)
        if conn is None:
            return {}
        try:
            rows = _rows(conn, "SELECT * FROM profiles ORDER BY id DESC LIMIT 1")
        except sqlite3.Error:
            return {}
        finally:
            conn.close()
        return rows[0] if rows else {}

    # -- tracker ----------------------------------------------------------
    def tracker_rows(self) -> list[dict]:
        """All tracker rows (19 columns), [] when the DB is absent."""
        conn = _connect(self.db_path)
        if conn is None:
            return []
        try:
            return _rows(conn, "SELECT * FROM tracker ORDER BY date_found DESC, job_id")
        except sqlite3.Error:
            return []
        finally:
            conn.close()

    def pending_approvals(self) -> list[dict]:
        """Applications awaiting approval, with lead + tracker detail.

        One row per application with status ``Awaiting Approval``.
        ``fit`` comes from ``tracker.assessment_json`` when present;
        ``diff`` / ``verification`` come from ``tracker.materials_json``
        / ``assessment_json`` only when the P2/P3 pipeline stored them
        there — otherwise ``None`` (unavailable, never invented).
        """
        conn = _connect(self.db_path)
        if conn is None:
            return []
        try:
            rows = _rows(
                conn,
                """
                SELECT a.id AS application_id, a.lead_id, a.status,
                       a.tailored_resume_path, a.tailored_resume_latex_path,
                       a.cover_letter_path, a.cost_usd, a.date_applied,
                       l.title, l.company, l.location, l.work_mode,
                       l.source, l.apply_url, l.date_posted, l.date_found,
                       l.fit_score,
                       t.assessment_json, t.materials_json, t.last_update
                FROM applications a
                JOIN leads l ON l.id = a.lead_id
                LEFT JOIN tracker t ON t.job_id = a.lead_id
                WHERE a.status = 'Awaiting Approval'
                ORDER BY l.date_found DESC, a.id
                """,
            )
        except sqlite3.Error:
            return []
        finally:
            conn.close()
        out = []
        for row in rows:
            assessment = _json_or_empty(row.get("assessment_json"))
            materials = _json_or_empty(row.get("materials_json"))
            fit = assessment.get("fit") or assessment.get("fit_breakdown")
            if fit is None and row.get("fit_score") is not None:
                fit = {"total": row["fit_score"]}
            out.append(
                {
                    "application_id": row["application_id"],
                    "lead_id": row["lead_id"],
                    "card_id": row["lead_id"],
                    "company": row["company"] or "",
                    "title": row["title"] or "",
                    "location": row["location"] or "",
                    "work_mode": row["work_mode"] or "",
                    "source": row["source"] or "",
                    "source_url": row["apply_url"] or "",
                    "date_posted": row["date_posted"] or "",
                    "date_found": row["date_found"] or "",
                    "last_update": row["last_update"] or "",
                    "fit": fit,
                    "diff": materials.get("diff"),
                    "diff_available": isinstance(materials.get("diff"), dict),
                    "verification": assessment.get("verification"),
                    "verification_available": isinstance(
                        assessment.get("verification"), dict
                    ),
                    "cover_letter_preview": materials.get("cover_letter_preview"),
                    "tailored_resume_path": row["tailored_resume_path"] or "",
                    "tailored_resume_latex_path": row["tailored_resume_latex_path"] or "",
                    "cover_letter_path": row["cover_letter_path"] or "",
                    "cost_usd": float(row["cost_usd"] or 0.0),
                    "status": row["status"],
                }
            )
        return out

    # -- heartbeat log ------------------------------------------------------
    def log_heartbeat(self, counts: dict, sent_at: str | None = None) -> int | None:
        """Append one heartbeat_log row. Returns the row id, or None
        when the DB does not exist (a digest can still be sent — the
        log is bookkeeping, not a precondition)."""
        conn = _connect(self.db_path)
        if conn is None:
            return None
        sent_at = sent_at or datetime.now(timezone.utc).isoformat()
        try:
            cursor = conn.execute(
                "INSERT INTO heartbeat_log "
                "(sent_at, kind, new_high_fit_roles, pending_approvals, "
                " quiet_follow_ups) VALUES (?, 'digest', ?, ?, ?)",
                (
                    sent_at,
                    int(counts.get("new_high_fit_roles", 0)),
                    int(counts.get("pending_approvals", 0)),
                    int(counts.get("quiet_follow_ups", 0)),
                ),
            )
            conn.commit()
            return int(cursor.lastrowid)
        except sqlite3.Error:
            return None
        finally:
            conn.close()

    def last_heartbeat(self) -> dict | None:
        """Most recent heartbeat_log row, or None."""
        conn = _connect(self.db_path)
        if conn is None:
            return None
        try:
            rows = _rows(
                conn,
                "SELECT * FROM heartbeat_log ORDER BY id DESC LIMIT 1",
            )
        except sqlite3.Error:
            return None
        finally:
            conn.close()
        return rows[0] if rows else None


# --- date helpers ---------------------------------------------------------

def days_since(iso_date: str, now: date | None = None) -> int | None:
    """Whole days between an ISO date/datetime and ``now`` (None when unparseable)."""
    if not iso_date:
        return None
    try:
        parsed = datetime.fromisoformat(iso_date)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    today = now or date.today()
    return (today - parsed.date()).days


def today_iso() -> str:
    return date.today().isoformat()
