# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 4 MCP Server + Heartbeat. AGPL-3.0.
"""Shared test helpers: seeded P0 database, fake SMTP, fake ATS HTTP.

No live network and no live SMTP anywhere in the tests.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

# Tests run from the p4-mcp dir; make the packages importable regardless
# of how unittest discovery sets sys.path.
P4_ROOT = Path(__file__).resolve().parent.parent
if str(P4_ROOT) not in sys.path:
    sys.path.insert(0, str(P4_ROOT))

from mcp_server.store import Store, ensure_phase_on_path  # noqa: E402

ensure_phase_on_path("p0")
import hiremeorelse.db as dbmod  # noqa: E402


def today() -> date:
    return date.today()


def iso(days_ago: int) -> str:
    return (date.today() - timedelta(days=days_ago)).isoformat()


def make_db(tmp_path: Path) -> Path:
    """Create an empty, initialised P0 database. Returns its path."""
    path = Path(tmp_path) / "hiremeorelse.db"
    conn = dbmod.connect(str(path))
    dbmod.init_db(conn)
    conn.close()
    return path


def seed_profile(conn, full_name="Test User", master_resume_text="Python developer."):
    conn.execute(
        "INSERT INTO profiles (full_name, email, master_resume_text) "
        "VALUES (?, ?, ?)",
        (full_name, "test@example.com", master_resume_text),
    )


def seed_lead(conn, lead_id, title, company, *, source="greenhouse",
              apply_url="https://example.com/jobs/1", date_posted=None,
              date_found=None, fit_score=None):
    conn.execute(
        "INSERT INTO leads (id, title, company, location, work_mode, source,"
        " apply_url, date_posted, date_found, fit_score) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (lead_id, title, company, "Remote", "remote", source, apply_url,
         date_posted or iso(0), date_found or iso(0), fit_score),
    )


def seed_tracker(conn, job_id, title, company, *, status="Discovered",
                 date_posted=None, date_found=None, date_applied="",
                 last_update=None, fit_total=None, source="greenhouse"):
    # tracker.job_id references leads(id): make sure the lead exists.
    conn.execute(
        "INSERT OR IGNORE INTO leads (id, title, company, source, apply_url)"
        " VALUES (?, ?, ?, ?, ?)",
        (job_id, title, company, source, f"https://example.com/jobs/{job_id}"),
    )
    assessment = json.dumps({"fit": {"total": fit_total}} if fit_total is not None else {})
    conn.execute(
        "INSERT INTO tracker (job_id, position_title, company, status,"
        " source, apply_url, date_posted, date_found, date_applied,"
        " follow_up_date, last_update, assessment_json) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (job_id, title, company, status, source,
         f"https://example.com/jobs/{job_id}", date_posted or iso(0),
         date_found or iso(0), date_applied,
         iso(0), last_update if last_update is not None else iso(0),
         assessment),
    )


def seed_application(conn, lead_id, *, status="Awaiting Approval",
                     cost_usd=0.0, date_applied=""):
    cursor = conn.execute(
        "INSERT INTO applications (lead_id, status, cost_usd, date_applied)"
        " VALUES (?, ?, ?, ?)",
        (lead_id, status, cost_usd, date_applied),
    )
    return cursor.lastrowid


def make_store(tmp_path: Path, seed=None) -> Store:
    """Build a seeded Store. ``seed`` is an optional callable(conn)."""
    db_path = make_db(tmp_path)
    if seed is not None:
        conn = dbmod.connect(str(db_path))
        seed(conn)
        conn.commit()
        conn.close()
    return Store(db_path=db_path)


class FakeSMTP:
    """Fake smtplib.SMTP: records messages, never touches the network.

    Class-level ``sent`` list so the test can inspect what was sent
    even though the production code constructs the instance.
    """

    sent: list = []
    logins: list = []

    def __init__(self, host, port, timeout=None):
        self.host = host
        self.port = port

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self):
        return None

    def login(self, user, password):
        FakeSMTP.logins.append((user, password))

    def send_message(self, message):
        FakeSMTP.sent.append(message)

    @classmethod
    def reset(cls):
        cls.sent = []
        cls.logins = []


def fake_greenhouse_http_get(payload: dict):
    """Return a fake http_get(url, ...) -> bytes serving one payload."""
    body = json.dumps(payload).encode("utf-8")
    calls = []

    def _fake(url, headers=None, data=None, method="GET"):
        calls.append(url)
        return body

    _fake.calls = calls
    return _fake


GREENHOUSE_PAYLOAD = {
    "jobs": [
        {
            "id": 101,
            "title": "Python Developer",
            "location": {"name": "Remote"},
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/101",
            "first_published": "2026-12-07T09:00:00Z",
            "content": "<p>We need a Python developer with SQL experience.</p>",
        },
        {
            "id": 102,
            "title": "Junior Python Developer",
            "location": {"name": "Lagos, Nigeria"},
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/102",
            "first_published": "2026-12-06T09:00:00Z",
            "content": "<p>Entry level Python role.</p>",
        },
    ]
}

LONG_DESCRIPTION = " ".join(["Python developer with SQL and API experience."] * 40)
