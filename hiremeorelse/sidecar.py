# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Python sidecar (FastAPI). AGPL-3.0.
"""FastAPI sidecar: the HTTP/WebSocket server the Tauri shell spawns.

Implements docs/API-CONTRACT.md: REST under ``/api/v1/`` on
127.0.0.1:8765 (loopback only, never 0.0.0.0) plus ``/ws/events``.
It mounts the real P0–P4 modules — SQLite tracker, P1 registry, P2
tailoring/verification, P3 approval queue, P4 MCP tools — behind the
endpoints the React frontend is written against.

Honest limits, by design:
- Approve marks a card approved; it does NOT submit. Submission needs
  a live browser driver (P3 SubmissionEngine), which is not configured
  in this environment — the approve response says so plainly.
- LaTeX re-verification on edit needs a compiler; with none installed
  the edit endpoint returns 409 ``latex_unavailable`` instead of
  pretending a PDF was verified.
- Master-resume upload accepts LaTeX/plain-text only. PDF/DOCX import
  is open work (P2); those uploads return 415.
- Settings L2/L3 are rejected with 409 ``autonomy_not_proven`` until
  Phase 3 Tier A proof is recorded (P3 ReliabilityFlags).
- Mock mode (``HME_MOCK=1``) serves demo/fixtures/ read-only; writes
  return 409 ``mock_mode``.

Run: ``python3 -m hiremeorelse.sidecar --host 127.0.0.1 --port 8765``
Requires the ``sidecar`` extra: ``pip install ".[sidecar]"``
(fastapi + uvicorn). Tests skip cleanly when FastAPI is absent.

Opt-in localhost token (``hiremeorelse.local_auth``): set
``HIREMEORELSE_SIDECAR_TOKEN`` (or the shared
``HIREMEORELSE_LOCAL_TOKEN``), or pass ``--token``, and every REST
call must carry ``Authorization: Bearer <token>`` — including
``/api/v1/health``, which the Tauri shell polls for readiness. The
WebSocket accepts the same header, or ``?token=<token>`` (browsers
cannot set a header on a WebSocket handshake). Without a token the
sidecar stays open, as before; a wrong or missing token is 401
(REST) or a 4401 close (WebSocket), before any handler runs.
"""

from __future__ import annotations

import csv
import io
import json
import os
import sqlite3
from datetime import date, timedelta
from pathlib import Path

try:  # FastAPI is an optional dependency (sidecar extra).
    from fastapi import (
        FastAPI,
        File,
        HTTPException,
        Request,
        UploadFile,
        WebSocket,
        WebSocketDisconnect,
    )
    from fastapi.responses import JSONResponse, Response
except ImportError:  # pragma: no cover - import-time guard for stdlib-only installs
    FastAPI = None  # type: ignore[assignment]

import hiremeorelse.db as dbmod
from hiremeorelse.config import ConfigError, Preferences
from hiremeorelse.local_auth import (
    ENV_LOCAL_TOKEN,
    ENV_SIDECAR_TOKEN,
    is_authorized,
    resolve_token,
    tokens_match,
)

TIER_A_SOURCES = [
    "greenhouse", "lever", "ashby", "workday", "smartrecruiters",
    "workable", "recruitee", "personio", "breezy",
]

DEFAULT_DATA_DIR = Path("~/.hiremeorelse").expanduser()

# Largest accepted master-resume upload (review fix, 7 Dec 2026).
# A resume is text; anything bigger is a mistake, not a resume.
MAX_MASTER_RESUME_BYTES = 1_048_576


def _today() -> date:
    return date.today()


def _iso_days_ago(days: int) -> str:
    return (_today() - timedelta(days=days)).isoformat()


# Corruption signatures: only these quarantine the database file. A
# locked, busy, read-only, or unreachable database is NOT corruption
# — renaming it would destroy a healthy database another process is
# using. Anything else re-raises and surfaces as 503, as before.
_CORRUPT_DB_MARKERS = ("not a database", "malformed", "is encrypted")


def _is_db_corruption(exc: sqlite3.DatabaseError) -> bool:
    message = str(exc).lower()
    return any(marker in message for marker in _CORRUPT_DB_MARKERS)


class SidecarState:
    """Mutable sidecar state: DB, queue, registry, settings, sockets."""

    def __init__(self, db_path: str | Path | None = None,
                 data_dir: str | Path | None = None,
                 mock: bool = False) -> None:
        from approval.approval import ApprovalQueue
        from discovery.registry import Registry

        self.mock = mock or os.environ.get("HME_MOCK") == "1"
        self.data_dir = Path(data_dir or DEFAULT_DATA_DIR).expanduser()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = Path(
            db_path or os.environ.get("HIREMEORELSE_DB")
            or (self.data_dir / "hiremeorelse.db")
        )
        self.preferences_path = self.data_dir / "preferences.json"
        # Path of the quarantined database file, when the database this
        # process opened turned out corrupt (see connect()). None when
        # no quarantine happened; the flag lasts the process lifetime
        # so /health keeps reporting the data loss.
        self.db_quarantined: str | None = None
        # Persistent queue (approval wiring, 7 Dec 2026): cards live in
        # the approval_cards table, so a restart no longer empties the
        # queue. The store uses this state's quarantine-aware connect.
        self.queue = ApprovalQueue(store=dbmod.ApprovalCardStore(self.connect))
        self.registry = Registry()
        for name in TIER_A_SOURCES:
            self.registry.register_tier_a(name)
        self._sockets: set = set()
        # P3 reliability flags: Tier A proof not recorded by default.
        from approval.submission import ReliabilityFlags, SubmitOnceLock
        self.flags = ReliabilityFlags()
        # Submit-once lock (approval wiring, 7 Dec 2026): file-backed
        # at <data_dir>/submitted.json, so a restart cannot submit the
        # same lead twice. The approve endpoint still does not submit
        # (no live browser driver is configured) — this lock is what
        # the desktop submission step builds its engine with.
        self.submit_lock = SubmitOnceLock(data_dir=self.data_dir)
        # Telegram bot token — process memory ONLY (see
        # hiremeorelse/telegram.py). It arrives either from the
        # HIREMEORELSE_TELEGRAM_BOT_TOKEN environment variable (the
        # Rust backend injects it from the OS keychain when it spawns
        # the sidecar) or from the /telegram/link endpoint, which the
        # Rust backend calls over loopback after the user links a bot
        # in Settings. It is NEVER written to a file or SQLite, and a
        # sidecar restart loses it until the Rust backend re-injects
        # it. None means "not linked".
        self.telegram_token: str | None = (
            os.environ.get("HIREMEORELSE_TELEGRAM_BOT_TOKEN") or None
        )

    # -- DB ---------------------------------------------------------------
    def connect(self) -> sqlite3.Connection:
        """Open the database, quarantining a corrupt file first.

        A corrupt database used to 503 every endpoint with no way back
        short of hand-deleting the file. Now, when the open fails with
        a corruption signature (not-a-database / malformed / encrypted),
        the file is renamed aside (never deleted — see
        ``dbmod.quarantine_corrupt_db``) and a fresh database is
        created at the original path, so the app starts and keeps
        working; /health reports ``degraded`` with the quarantine
        path. Any other database error (locked, read-only, I/O) is
        NOT quarantined and re-raises as before.
        """
        conn: sqlite3.Connection | None = None
        try:
            conn = dbmod.connect(str(self.db_path))
            dbmod.init_db(conn)
            conn.row_factory = sqlite3.Row
            conn.execute("SELECT 1").fetchone()
            return conn
        except sqlite3.DatabaseError as exc:
            if conn is not None:
                try:
                    conn.close()
                except Exception:  # noqa: BLE001 - best-effort close
                    pass
            if (self.db_path.is_file() and _is_db_corruption(exc)):
                quarantined = dbmod.quarantine_corrupt_db(self.db_path)
                self.db_quarantined = str(quarantined)
                conn = dbmod.connect(str(self.db_path))
                dbmod.init_db(conn)
                conn.row_factory = sqlite3.Row
                return conn
            raise

    def tracker_rows(self) -> list[dict]:
        conn = self.connect()
        try:
            rows = conn.execute(
                "SELECT * FROM tracker ORDER BY date_found DESC, job_id"
            ).fetchall()
        finally:
            conn.close()
        return [self._tracker_row_to_dict(r) for r in rows]

    @staticmethod
    def _tracker_row_to_dict(row: sqlite3.Row) -> dict:
        data = dict(row)
        for key in ("assessment_json", "materials_json", "contacts_json"):
            raw = data.get(key) or "{}"
            try:
                data[key] = json.loads(raw)
            except (TypeError, ValueError):
                data[key] = {}
        # SQLite stores the flag as INTEGER 0/1; the API speaks bool.
        # Rows from a v1 database (pre-migration) have no key at all.
        data["resume_via_form"] = bool(data.get("resume_via_form") or False)
        return data

    # -- events -------------------------------------------------------------
    async def broadcast(self, event_type: str, payload: dict) -> None:
        dead = set()
        for ws in list(self._sockets):
            try:
                await ws.send_json({"type": event_type, "payload": payload})
            except Exception:
                dead.add(ws)
        self._sockets -= dead

    # -- settings -------------------------------------------------------------
    def load_preferences(self) -> dict:
        if not self.preferences_path.exists():
            return {"configured": False, "preferences": None}
        try:
            data = json.loads(self.preferences_path.read_text())
        except (json.JSONDecodeError, OSError) as exc:
            # Review fix (7 Dec 2026): a corrupt preferences file used to
            # 500 every settings endpoint, and a valid update was
            # unrecoverable without hand-editing the file. Report it and
            # let PATCH overwrite it with a fresh valid file.
            return {"configured": False, "preferences": None,
                    "error": f"stored preferences file is unreadable: {exc}"}
        return {
            "configured": True,
            "preferences": data,
        }

    def save_preferences(self, data: dict) -> dict:
        prefs = Preferences.from_dict(data)  # validates; raises ConfigError
        self.preferences_path.write_text(json.dumps(prefs.to_dict(), indent=2))
        return prefs.to_dict()


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def create_app(state: SidecarState | None = None,
               token: str | None = None) -> "FastAPI":
    if FastAPI is None:  # pragma: no cover
        raise ImportError("FastAPI is required: pip install '.[sidecar]'")
    from approval.approval import ApprovalError, BatchApprovalError
    from approval.tracker_updates import STATUSES, TrackerError, transition_status

    # Opt-in localhost token: explicit argument wins, then
    # HIREMEORELSE_SIDECAR_TOKEN, then the shared
    # HIREMEORELSE_LOCAL_TOKEN. None means open, as before.
    token = resolve_token(token, env_names=(ENV_SIDECAR_TOKEN, ENV_LOCAL_TOKEN))

    app = FastAPI(title="HireMeOrElse sidecar", version="0.1.0")
    st = state or SidecarState()

    @app.middleware("http")
    async def _require_token(request: Request, call_next):  # type: ignore[no-untyped-def]
        # Runs before every REST handler, health included. The 401 body
        # uses the same {"error": {...}} shape as every other error.
        if not is_authorized(request.headers.get("authorization"), token):
            return JSONResponse(
                status_code=401,
                content={"error": {"code": "unauthorized",
                                   "message": "Bearer token required"}},
            )
        return await call_next(request)

    @app.exception_handler(HTTPException)
    async def _http_error(_, exc: HTTPException):  # type: ignore[no-untyped-def]
        detail = exc.detail
        if isinstance(detail, dict) and "code" in detail:
            return JSONResponse(status_code=exc.status_code, content={"error": detail})
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": "http_error", "message": str(detail)}},
        )

    @app.exception_handler(sqlite3.DatabaseError)
    async def _db_error(_, exc: sqlite3.DatabaseError):  # type: ignore[no-untyped-def]
        # Review fix (7 Dec 2026): a corrupt DB used to surface as an
        # unhandled 500. It is a 503 with a stable code instead.
        return JSONResponse(
            status_code=503,
            content={"error": {"code": "database_unavailable",
                               "message": f"tracker database is unreadable: {exc}"}},
        )

    def _mock_guard() -> None:
        if st.mock:
            raise _error(409, "mock_mode", "Mock mode serves demo fixtures read-only.")

    def _notification_scheduler():
        """Reminder scheduler built from stored preferences, fresh on
        every call so a Settings save takes effect immediately."""
        from notifications.notifications import (
            NotificationSettings,
            NotificationStore,
            ReminderScheduler,
        )
        loaded = st.load_preferences()["preferences"] or {}
        prefs = {
            "enabled": bool(loaded.get("notifications_enabled", False)),
            "approvals": bool(loaded.get("notify_approvals", False)),
            "digest": bool(loaded.get("notify_digest", False)),
            "submitted": bool(loaded.get("notify_submitted", False)),
            "new_roles": bool(loaded.get("notify_new_roles", False)),
            "quiet_start": str(loaded.get("notify_quiet_start", "22:00")),
            "quiet_end": str(loaded.get("notify_quiet_end", "07:00")),
        }
        settings = NotificationSettings.from_dict(prefs)
        store = NotificationStore(st.data_dir / "notifications.json")
        times = loaded.get("heartbeat_times") or ["07:00", "10:00",
                                                  "13:00", "16:00", "19:00"]
        return settings, store, ReminderScheduler(settings, store), times

    def _notification_snapshot() -> dict:
        """Live state the scheduler decides from: counts and role
        titles only — never CV text, keys, or secrets."""
        from datetime import date
        today = date.today().isoformat()
        pending = 0
        try:
            pending = len(st.queue.pending())
        except Exception:
            pending = 0
        submitted = manual = 0
        new_roles: list[dict] = []
        try:
            for row in st.tracker_rows():
                if row.get("date_applied") == today:
                    if row.get("status") == "Submitted":
                        submitted += 1
                    elif row.get("status") == "Manual Submission Required":
                        manual += 1
                if (row.get("date_found") == today
                        and row.get("status") == "Discovered"):
                    new_roles.append({
                        "title": row.get("position_title", ""),
                        "company": row.get("company", ""),
                    })
        except Exception:
            pass
        return {"pending_approvals": pending,
                "submitted_today": submitted,
                "manual_today": manual,
                "new_roles_today": new_roles[:10]}

    def _mock_fixture(name: str) -> list[dict]:
        path = Path(__file__).resolve().parent.parent / "demo" / "fixtures" / name
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text())
        except (json.JSONDecodeError, OSError) as exc:
            raise _error(503, "fixture_unavailable",
                         f"demo fixture {name!r} is unreadable: {exc}") from exc
        return data if isinstance(data, list) else data.get("rows", data)

    # -- health / dashboard ---------------------------------------------------
    @app.get("/api/v1/health")
    def health() -> dict:
        # Review fix (7 Dec 2026): /health used to say ok while the DB
        # was corrupt, because it never touched it. It now probes the DB.
        # Approval wiring (7 Dec 2026): a corrupt DB is quarantined on
        # open and a fresh one created, so health reports "degraded"
        # with the quarantine path instead of a lying 200 or a dead
        # 503 — the app works, and the data loss is visible.
        if st.mock:
            return {"status": "ok", "schema_version": dbmod.SCHEMA_VERSION}
        try:
            conn = st.connect()
            try:
                conn.execute("SELECT 1").fetchone()
            finally:
                conn.close()
        except sqlite3.DatabaseError as exc:
            raise _error(503, "database_unavailable",
                         f"tracker database is unreadable: {exc}") from exc
        if st.db_quarantined:
            return {"status": "degraded", "schema_version": dbmod.SCHEMA_VERSION,
                    "database_quarantined": st.db_quarantined}
        return {"status": "ok", "schema_version": dbmod.SCHEMA_VERSION}

    @app.get("/api/v1/dashboard/summary")
    def dashboard_summary() -> dict:
        if st.mock:
            rows = _mock_fixture("tracker.json")
            return {
                "pending_approvals": len(_mock_fixture("approvals.json")),
                "applications_this_week": sum(
                    1 for r in rows if (r.get("date_applied") or "") >= _iso_days_ago(7)
                ),
                "response_rate": 0.0,
                "fit_score_distribution": {},
                "mock": True,
            }
        rows = st.tracker_rows()
        applied = [r for r in rows if r.get("date_applied")]
        responded = [r for r in applied if r.get("status") in ("Interview", "Offer", "Rejected")]
        dist: dict[str, int] = {}
        for r in rows:
            total = (r.get("assessment_json") or {}).get("fit", {}).get("total")
            if total is None:
                continue
            band = ("excellent" if total >= 90 else "strong" if total >= 76
                    else "plausible" if total >= 60 else "weak" if total >= 40
                    else "wrong_field")
            dist[band] = dist.get(band, 0) + 1
        return {
            "pending_approvals": len(st.queue.pending()),
            "applications_this_week": sum(
                1 for r in applied if (r.get("date_applied") or "") >= _iso_days_ago(7)
            ),
            "response_rate": (len(responded) / len(applied)) if applied else 0.0,
            "fit_score_distribution": dist,
        }

    # -- tracker ----------------------------------------------------------------
    @app.get("/api/v1/tracker")
    def get_tracker(status: str | None = None, source: str | None = None,
                    from_: str | None = None, to: str | None = None) -> list[dict]:
        rows = _mock_fixture("tracker.json") if st.mock else st.tracker_rows()
        if status:
            rows = [r for r in rows if r.get("status") == status]
        if source:
            rows = [r for r in rows if r.get("source") == source]
        if from_:
            rows = [r for r in rows if (r.get("date_found") or "") >= from_]
        if to:
            rows = [r for r in rows if (r.get("date_found") or "") <= to]
        return rows

    @app.get("/api/v1/tracker/export")
    def export_tracker(format: str = "json") -> Response:
        rows = get_tracker()
        if format == "csv":
            buf = io.StringIO()
            writer = csv.DictWriter(buf, fieldnames=dbmod.TRACKER_COLUMNS)
            writer.writeheader()
            for r in rows:
                writer.writerow({
                    k: (json.dumps(v) if isinstance(v, (dict, list)) else v)
                    for k, v in r.items() if k in dbmod.TRACKER_COLUMNS
                })
            # A plain Response, not a bare str: FastAPI JSON-encodes a
            # returned str, which wrapped the whole export in quotes
            # and escaped every inner quote (the JSON export came back
            # as a JSON string, not a JSON array).
            return Response(content=buf.getvalue(), media_type="text/csv")
        if format == "json":
            return Response(content=json.dumps(rows, indent=2),
                            media_type="application/json")
        raise _error(400, "bad_format", "format must be csv or json")

    @app.patch("/api/v1/tracker/{job_id}")
    async def patch_tracker(job_id: str, patch: dict) -> dict:
        _mock_guard()
        allowed = {"status", "notes", "priority", "follow_up_date",
                   "salary_normalised", "contacts", "resume_via_form"}
        unknown = set(patch) - allowed
        if unknown:
            raise _error(400, "bad_patch", f"unknown fields: {sorted(unknown)}")
        if "resume_via_form" in patch and not isinstance(
            patch["resume_via_form"], bool
        ):
            raise _error(
                400, "bad_patch",
                "resume_via_form must be a boolean",
            )
        conn = st.connect()
        try:
            # BEGIN IMMEDIATE (review fix, 7 Dec 2026): the read + mutate +
            # write below must be one write transaction. Two concurrent
            # PATCHes previously read the same stale row and the second
            # writer silently overwrote the first's change (lost update).
            # A second writer now waits for this transaction (busy timeout
            # is the connection default) instead of overwriting it.
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM tracker WHERE job_id = ?", (job_id,)
            ).fetchone()
            if row is None:
                conn.rollback()
                raise _error(404, "not_found", f"no tracker row {job_id!r}")
            data = dict(row)
            if "status" in patch:
                if patch["status"] not in STATUSES:
                    conn.rollback()
                    raise _error(400, "bad_status", f"unknown status {patch['status']!r}")
                # transition_status takes the row dict, not the status
                # string (review fix: the old call passed data["status"]
                # and every status PATCH 500'd with AttributeError).
                # An illegal transition is a 409, not a 500.
                try:
                    data = transition_status(data, patch["status"])
                except TrackerError as exc:
                    conn.rollback()
                    raise _error(409, "illegal_transition", str(exc)) from exc
            if "notes" in patch:
                data["notes"] = patch["notes"]
            if "follow_up_date" in patch:
                data["follow_up_date"] = patch["follow_up_date"]
            if "salary_normalised" in patch:
                data["salary_normalised"] = patch["salary_normalised"]
            assessment = json.loads(data.get("assessment_json") or "{}")
            if "priority" in patch:
                assessment["priority"] = patch["priority"]
            data["assessment_json"] = json.dumps(assessment)
            if "contacts" in patch:
                data["contacts_json"] = json.dumps(patch["contacts"])
            if "resume_via_form" in patch:
                data["resume_via_form"] = 1 if patch["resume_via_form"] else 0
            data["last_update"] = _today().isoformat()
            conn.execute(
                "UPDATE tracker SET status=?, notes=?, follow_up_date=?,"
                " salary_normalised=?, assessment_json=?, contacts_json=?,"
                " resume_via_form=?, last_update=? WHERE job_id=?",
                (data["status"], data["notes"], data["follow_up_date"],
                 data["salary_normalised"], data["assessment_json"],
                 data["contacts_json"], data.get("resume_via_form", 0),
                 data["last_update"], job_id),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM tracker WHERE job_id = ?", (job_id,)
            ).fetchone()
            return st._tracker_row_to_dict(row)
        finally:
            conn.close()

    # -- approvals ---------------------------------------------------------------
    def _diff_line(item) -> str:
        """One P2 diff change as a readable line for the UI.

        P2 diff items are ``{kind, before, after, detail}`` dicts; the
        contract shape wants plain strings. ``detail`` is the human
        line when present, else before/after.
        """
        if isinstance(item, str):
            return item
        if not isinstance(item, dict):
            return str(item)
        detail = (item.get("detail") or "").strip()
        if detail:
            return detail
        before = (item.get("before") or "").strip()
        after = (item.get("after") or "").strip()
        if before and after:
            return f"{before} -> {after}"
        return after or before

    def _fit_breakdown_dict(card) -> dict | None:
        """The contract FitBreakdown, or None when the card has no fit."""
        if card.fit is None:
            return None
        dims = card.fit.dimensions or {}
        return {
            "role": dims.get("role", 0.0),
            "stack": dims.get("stack", 0.0),
            "proof": dims.get("proof", 0.0),
            "seniority": dims.get("seniority", 0.0),
            "logistics": dims.get("logistics", 0.0),
            "semantic": dims.get("semantic", 0.0),
            # Contract extension: the hard caps that fired have no
            # points value, so they ride along as names (never as a
            # fabricated 0-point penalty).
            "caps_applied": list(card.fit.caps_applied),
            "penalties": [],
        }

    def _card_dict(card, tracker_row: dict | None = None) -> dict:
        """Serialize a card in the API-contract shape (§2 ApprovalCard).

        The sidecar used to return the P3 presentation shape
        (``card_id`` / ``job_summary`` / ``fit`` / ``verification``
        with ``text``), which the React UI cannot render — it reads
        ``card.lead.title`` and ``card.diff.unchanged``, both absent,
        so the Approvals page crashed on the real adapter while the
        mock adapter worked. This returns the contract shape the
        frontend is written against, plus the P3 extras the UI ignores
        (full ``fit``, moved/modified diff, verification ``text`` /
        ``compiled``, ``rejection_reason``, ``decided_at``) so
        existing clients keep working.

        Lead details the card does not carry (industry, role family,
        date found, salary, ghost risk) come from the tracker row
        when one exists; otherwise they are honestly empty — "Low" is
        the ghost-risk default the P1 gate itself uses (gate.py), so
        it is the fallback when the tracker never recorded a risk.
        The P2 diff tracks changes only, so ``unchanged`` is always
        [] from the sidecar (the mock adapter shows sample lines).
        """
        row = tracker_row or {}
        assessment = row.get("assessment_json") or {}
        if not isinstance(assessment, dict):
            assessment = {}
        diff = card.diff or {}
        verification = card.verification
        return {
            "id": card.card_id,
            "lead": {
                "id": card.card_id,
                "title": card.title,
                "company": card.company,
                "industry": row.get("industry") or "",
                "role_family": row.get("role_family") or "",
                "location": card.location,
                "work_mode": card.work_mode or "",
                "source": card.source,
                "apply_url": card.source_url,
                "date_posted": card.date_posted,
                "date_found": row.get("date_found") or "",
                "fit_score": card.fit.total if card.fit else None,
                "fit_breakdown": _fit_breakdown_dict(card),
                "gate_passed": True if card.fit is not None else None,
                "gate_reason": assessment.get("gate_reason", ""),
                "ghost_risk": assessment.get("ghost_job_risk") or "Low",
                "salary_normalised": row.get("salary_normalised") or None,
            },
            "diff": {
                "added": [_diff_line(x) for x in diff.get("added", [])],
                "removed": [_diff_line(x) for x in diff.get("removed", [])],
                "unchanged": [],
                # P3 extras (the UI ignores them; the contract shape is
                # the added/removed/unchanged triple above).
                "moved": [_diff_line(x) for x in diff.get("moved", [])],
                "modified": [_diff_line(x) for x in diff.get("modified", [])],
                "counts": diff.get("counts") or {},
                "summary_before": diff.get("summary_before") or "",
                "summary_after": diff.get("summary_after") or "",
                "keyword_coverage_pct": diff.get("keyword_coverage_pct") or 0.0,
            },
            "cover_letter_preview": card.cover_letter_preview,
            "verification": {
                "passed": bool(verification and verification.passed),
                "reason": None if (verification and verification.passed)
                          else (verification.text if verification else
                                "no verification badge — run the P2 "
                                "verification first"),
                "text": verification.text if verification else "",
                "compiled": bool(verification and verification.compiled),
                "compile_tool": verification.compile_tool if verification else "none",
                "failed_assertions": list(verification.failed_assertions)
                                     if verification else [],
            },
            "cost_usd": card.cost_usd,
            "diff_viewed": card.diff_viewed,
            "status": card.status,
            # P3 extras.
            "fit": card.fit.to_dict() if card.fit else None,
            "rejection_reason": card.rejection_reason,
            "decided_at": card.decided_at,
        }

    def _tracker_rows_by_id() -> dict[str, dict]:
        try:
            rows = st.tracker_rows()
        except sqlite3.DatabaseError:
            return {}
        return {r.get("job_id"): r for r in rows if r.get("job_id")}

    @app.get("/api/v1/approvals")
    def get_approvals() -> list[dict]:
        if st.mock:
            return _mock_fixture("approvals.json")
        by_id = _tracker_rows_by_id()
        return [_card_dict(c, by_id.get(c.card_id)) for c in st.queue.pending()]

    @app.get("/api/v1/approvals/{card_id}")
    def get_approval(card_id: str) -> dict:
        try:
            card = st.queue.get(card_id)
        except ApprovalError as exc:
            raise _error(404, "not_found", str(exc)) from exc
        return _card_dict(card, _tracker_rows_by_id().get(card_id))

    @app.post("/api/v1/approvals/{card_id}/viewed")
    def mark_viewed(card_id: str) -> dict:
        _mock_guard()
        try:
            # Queue method: the decision is written through to the
            # SQLite store, so a restart cannot un-view the diff.
            card = st.queue.mark_diff_viewed(card_id)
        except ApprovalError as exc:
            raise _error(404, "not_found", str(exc)) from exc
        return _card_dict(card)

    @app.post("/api/v1/approvals/{card_id}/approve")
    async def approve_card(card_id: str) -> dict:
        _mock_guard()
        try:
            st.queue.approve(card_id)
            card = st.queue.get(card_id)
        except ApprovalError as exc:
            raise _error(409, "cannot_approve", str(exc)) from exc
        await st.broadcast("application.awaiting_approval", {
            "card_id": card_id, "decision": "approved",
        })
        result = _card_dict(card)
        # Honest limit: approve != submit. No live browser driver is
        # configured here, so nothing is submitted by this call; the
        # desktop submission step (or handoff) sends it.
        result["submitted"] = False
        result["submission_note"] = (
            "Approved only. No live browser driver is configured in this "
            "environment, so nothing was submitted by this call."
        )
        return result

    @app.post("/api/v1/approvals/{card_id}/reject")
    async def reject_card(card_id: str, body: dict) -> dict:
        _mock_guard()
        try:
            st.queue.reject(card_id, body.get("reason", ""))
            card = st.queue.get(card_id)
        except ApprovalError as exc:
            raise _error(409, "cannot_reject", str(exc)) from exc
        await st.broadcast("application.awaiting_approval", {
            "card_id": card_id, "decision": "rejected",
        })
        return _card_dict(card)

    @app.post("/api/v1/approvals/{card_id}/edit")
    def edit_card(card_id: str, body: dict) -> dict:
        _mock_guard()
        from tailoring.compile_verify import assert_text_layer, available_tools, compile_latex

        latex = body.get("latex", "")
        if not latex.strip():
            raise _error(400, "bad_edit", "latex must be a non-empty string")
        try:
            card = st.queue.get(card_id)
            card.edit()
        except ApprovalError as exc:
            raise _error(409, "cannot_edit", str(exc)) from exc
        tools = available_tools()
        if not tools.get("latex"):
            raise _error(409, "latex_unavailable",
                         "No LaTeX compiler is installed, so the edited "
                         "document cannot be re-verified.")
        result = compile_latex(latex, basename="resume")
        if not result.pdf_path:
            raise _error(409, "compile_failed", result.log or "LaTeX compile failed")
        text = ""
        from tailoring.compile_verify import extract_text_from_pdf
        text = extract_text_from_pdf(result.pdf_path)
        # The text-layer assertions need the candidate's identity from the
        # stored master profile — the card id is not a name (a previous
        # version passed it positionally, which raised before any check ran).
        conn = st.connect()
        try:
            row = conn.execute(
                "SELECT full_name, email, phone, linkedin_url FROM profiles"
                " ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
        finally:
            conn.close()
        if not row or not row[0]:
            raise _error(409, "no_master_resume",
                         "No master resume is stored, so the edited document"
                         " cannot be verified against your name. Upload a"
                         " master resume first.")
        assertions = assert_text_layer(
            text, name=row[0], email=row[1] or "", phone=row[2] or "",
            linkedin_url=row[3] or "",
        )
        if not all(a.passed for a in assertions):
            failed = [a.name for a in assertions if not a.passed]
            raise _error(409, "verification_failed",
                         f"ATS text-layer assertions failed: {', '.join(failed)}")
        # The badge must attest the NEW document, not the pre-edit one:
        # build it from these assertions and attach it, and reset the
        # diff-viewed flag (the old diff no longer matches the new resume).
        from approval.approval import VerificationBadge

        badge = VerificationBadge(
            passed=True,
            text="PDF verified for ATS text extraction",
            failed_assertions=[],
            compiled=True,
            compile_tool=result.tool,
        )
        # Queue method: persists the new materials, and passing the
        # (unchanged) diff resets diff_viewed — the new resume must be
        # re-reviewed before a batch approval can include this card.
        st.queue.update_card(card_id, resume_latex=latex,
                             verification=badge, diff=card.diff)
        return _card_dict(st.queue.get(card_id))

    @app.post("/api/v1/approvals/batch-approve")
    async def batch_approve(body: dict) -> dict:
        _mock_guard()
        ids = body.get("ids", [])
        if not isinstance(ids, list) or not ids:
            raise _error(400, "bad_batch", "ids must be a non-empty list")
        try:
            decisions = st.queue.approve_batch(ids)
        except BatchApprovalError as exc:
            raise _error(409, "diff_not_reviewed", str(exc)) from exc
        await st.broadcast("application.awaiting_approval", {
            "card_ids": ids, "decision": "approved",
        })
        return {"approved": [d.card_id for d in decisions], "blocked": {}}

    @app.post("/api/v1/approvals/enqueue")
    async def enqueue_approval(body: dict) -> dict:
        """Pipeline -> queue: turn a ready_for_approval P2 package
        into an approval card (approval wiring, 7 Dec 2026).

        Body: ``{"lead": {...}, "package": {...},
        "cost_records": [...]}`` — see
        ``approval.enqueue.card_from_payload``. A package that is not
        ``ready_for_approval`` is refused (409 ``not_ready``); a card
        id already in the queue is a duplicate (409). On success the
        tracker row (when it exists) walks forward to "Awaiting
        Approval" through the pipeline stages the run completed; a row
        in a terminal state leaves the tracker untouched and the
        response says so — the card, not the tracker, is the queue.
        """
        _mock_guard()
        from approval.enqueue import EnqueueRefused, card_from_payload
        from approval.tracker_updates import (
            TrackerError, mark_awaiting_approval,
        )

        try:
            card = card_from_payload(body)
        except EnqueueRefused as exc:
            raise _error(400, "bad_enqueue", str(exc)) from exc
        try:
            st.queue.get(card.card_id)
        except ApprovalError:
            pass
        else:
            raise _error(409, "duplicate_card",
                         f"card {card.card_id} is already in the queue")
        try:
            st.queue.add(card)
        except ApprovalError as exc:
            raise _error(409, "cannot_enqueue", str(exc)) from exc
        tracker_updated = False
        tracker_note = "no tracker row for this card"
        conn = st.connect()
        try:
            row = conn.execute(
                "SELECT * FROM tracker WHERE job_id = ?", (card.card_id,)
            ).fetchone()
            if row is not None:
                data = dict(row)
                try:
                    # Walk forward through the pipeline stages the run
                    # completed — never backwards. A row already at (or
                    # past) Awaiting Approval stays put; a row in a
                    # terminal state cannot move and is left alone.
                    order = ("Discovered", "Gate Passed", "Ranked",
                             "Tailoring", "Awaiting Approval")
                    current = data["status"]
                    if current in order:
                        for stage in order[order.index(current) + 1:]:
                            data = transition_status(data, stage)
                    # The fit breakdown rides on the tracker row so the
                    # MCP get_pending_approvals tool sees it too.
                    if card.fit is not None:
                        data = mark_awaiting_approval(
                            data, fit_breakdown=card.fit.to_dict())
                    if data["status"] != "Awaiting Approval":
                        raise TrackerError(
                            f"tracker row is {data['status']!r}, not "
                            "'Awaiting Approval'"
                        )
                    conn.execute(
                        "UPDATE tracker SET status=?, assessment_json=?,"
                        " last_update=? WHERE job_id=?",
                        (data["status"], data["assessment_json"],
                         data["last_update"], card.card_id),
                    )
                    conn.commit()
                    tracker_updated = True
                    tracker_note = "tracker row is Awaiting Approval"
                except TrackerError as exc:
                    conn.rollback()
                    tracker_note = f"tracker left unchanged: {exc}"
        finally:
            conn.close()
        await st.broadcast("application.awaiting_approval", {
            "card_id": card.card_id, "decision": "pending",
        })
        result = _card_dict(card)
        result["tracker_updated"] = tracker_updated
        result["tracker_note"] = tracker_note
        return result

    # -- sources / settings / MCP ---------------------------------------------------
    @app.get("/api/v1/sources")
    def get_sources() -> list[dict]:
        return st.registry.health_report()

    @app.patch("/api/v1/sources/{name}")
    def patch_source(name: str, body: dict) -> dict:
        _mock_guard()
        entry = st.registry.get(name)
        if entry is None:
            raise _error(404, "not_found", f"no adapter {name!r}")
        entry.enabled = bool(body.get("enabled", True))
        return {"source": name, "enabled": entry.enabled,
                "status": entry.status}

    @app.get("/api/v1/settings")
    def get_settings() -> dict:
        # Review fix (7 Dec 2026): the stored file is validated on load
        # and only known preference fields are returned — a stray key
        # (e.g. an api_key copied in from an example config) is never
        # echoed back to a localhost caller.
        from hiremeorelse.config import ConfigError, Preferences

        loaded = st.load_preferences()
        settings: dict
        if loaded.get("error"):
            # Corrupt file: report it, never echo its contents.
            settings = {"error": loaded["error"]}
        elif loaded["preferences"] is None:
            settings = {}
        else:
            try:
                settings = Preferences.from_dict(
                    loaded["preferences"]).to_dict()
            except ConfigError:
                settings = {"error": "stored preferences file is invalid; "
                                     "re-save settings to repair it"}
        settings["configured"] = loaded["configured"]
        settings["llm_key_present"] = bool(
            os.environ.get("HIREMEORELSE_LLM_API_KEY")
        )
        # Heartbeat times: heartbeat.json is the scheduler's source of
        # truth when it exists (the Settings writer keeps it in sync);
        # otherwise the preferences value, which shares the default.
        # The count is derived from the times list — the two can never
        # drift apart in what this endpoint reports.
        hb_path = st.data_dir / "heartbeat.json"
        if hb_path.exists():
            try:
                raw = json.loads(hb_path.read_text())
                times = raw.get("times_per_day") if isinstance(raw, dict) else None
                if isinstance(times, list) and times:
                    settings["heartbeat_times"] = list(times)
                    settings["heartbeat_per_day"] = len(times)
            except (OSError, ValueError):
                # Gstack informational (7 Dec 2026): a corrupt
                # heartbeat.json used to be swallowed silently, while
                # the same endpoint surfaces a corrupt preferences
                # file as an error field — and the scheduler treats
                # heartbeat.json as source of truth, so the corruption
                # surfaced later with no hint here. Keep the
                # preferences value for the times, but say so.
                settings["heartbeat_error"] = (
                    "heartbeat.json is corrupt; using the preferences "
                    "times — re-save settings to repair it")
        return settings

    @app.patch("/api/v1/settings")
    def patch_settings(body: dict) -> dict:
        _mock_guard()
        if body.get("autonomy_level") in ("L2", "L3") and not st.flags.tier_a_proven:
            raise _error(409, "autonomy_not_proven",
                         "L2/L3 unlock only after Phase 3 Tier A proof is recorded.")
        current = st.load_preferences()["preferences"] or {}
        merged = {**current, **body}
        # The times list IS the schedule (D11): the count follows it,
        # so the two cannot drift apart.
        if isinstance(body.get("heartbeat_times"), list):
            merged["heartbeat_per_day"] = len(body["heartbeat_times"])
        try:
            saved = st.save_preferences(merged)
        except ConfigError as exc:
            raise _error(400, "bad_settings", str(exc)) from exc
        # Write the times through to heartbeat.json, the file the
        # scheduler actually reads — preferences.json alone never
        # changed the send times.
        if "heartbeat_times" in body:
            from heartbeat.heartbeat import HeartbeatConfig, HeartbeatError

            try:
                hb = HeartbeatConfig.from_env_and_file(st.data_dir)
                hb.times_per_day = list(saved["heartbeat_times"])
                hb.save()
            except HeartbeatError as exc:
                raise _error(400, "bad_settings", str(exc)) from exc
        saved["configured"] = True
        return saved

    # -- WhatsApp channel ---------------------------------------------------
    # Official Cloud API only (channels.whatsapp). The token is never
    # returned by any endpoint — only token_present true/false. The
    # channel is an independent opt-in; it never touches email,
    # notifications, or Telegram settings.
    @app.get("/api/v1/channels/whatsapp")
    def get_whatsapp() -> dict:
        from channels.whatsapp import WhatsAppConfig

        return WhatsAppConfig.from_env_and_file(st.data_dir).to_dict()

    @app.patch("/api/v1/channels/whatsapp")
    def patch_whatsapp(body: dict) -> dict:
        from channels.whatsapp import WhatsAppConfig, WhatsAppError

        _mock_guard()
        cfg = WhatsAppConfig.from_env_and_file(st.data_dir)
        for field_name in ("enabled", "phone_number_id", "recipient",
                           "template_name", "test_template_name",
                           "notify_digest", "notify_approvals",
                           "notify_submission", "notify_new_role"):
            if field_name in body:
                setattr(cfg, field_name, body[field_name])
        try:
            cfg.save()
        except WhatsAppError as exc:
            raise _error(400, "bad_settings", str(exc)) from exc
        return cfg.to_dict()

    @app.post("/api/v1/channels/whatsapp/test")
    def test_whatsapp(body: dict) -> dict:
        from channels.whatsapp import (
            WhatsAppConfig,
            WhatsAppError,
            WhatsAppNotConfigured,
            send_test_message,
        )

        _mock_guard()
        cfg = WhatsAppConfig.from_env_and_file(st.data_dir)
        try:
            return send_test_message(cfg)
        except WhatsAppNotConfigured as exc:
            raise _error(409, "whatsapp_not_configured", str(exc)) from exc
        except WhatsAppError as exc:
            raise _error(502, "whatsapp_send_failed", str(exc)) from exc

    @app.post("/api/v1/channels/whatsapp/send-digest")
    def send_whatsapp_digest(body: dict) -> dict:
        from channels.whatsapp import (
            WhatsAppConfig,
            WhatsAppError,
            WhatsAppNotConfigured,
            send_digest_via_whatsapp,
        )
        from heartbeat.heartbeat import build_digest

        _mock_guard()
        cfg = WhatsAppConfig.from_env_and_file(st.data_dir)
        digest = build_digest(st.tracker_rows())
        try:
            result = send_digest_via_whatsapp(digest, cfg)
        except WhatsAppNotConfigured as exc:
            raise _error(409, "whatsapp_not_configured", str(exc)) from exc
        except WhatsAppError as exc:
            raise _error(502, "whatsapp_send_failed", str(exc)) from exc
        result["digest"] = digest.to_dict()
        return result
    # -- telegram ---------------------------------------------------------------
    # Opt-in Telegram channel (independent of email + notifications).
    # The bot token is NEVER accepted here except by /telegram/link,
    # which the Rust backend calls over loopback after storing the
    # token in the OS keychain; the token is held in process memory
    # only (st.telegram_token) and never written anywhere. PATCH
    # accepts toggles + chat_id only and refuses any token key.
    def _telegram_config() -> "TelegramConfig":
        from hiremeorelse.telegram import TelegramConfig

        return TelegramConfig.from_file(st.data_dir)

    def _telegram_status() -> dict:
        cfg = _telegram_config()
        return {
            **cfg.to_dict(),
            "linked": bool(st.telegram_token) and bool(cfg.chat_id),
            "token_present": bool(st.telegram_token),
        }

    @app.get("/api/v1/telegram/settings")
    def get_telegram_settings() -> dict:
        return _telegram_status()

    @app.patch("/api/v1/telegram/settings")
    def patch_telegram_settings(body: dict) -> dict:
        _mock_guard()
        if any(k in body for k in ("token", "bot_token", "botToken")):
            raise _error(400, "bad_settings",
                         "the bot token is stored in the OS keychain only; "
                         "link it from Settings, never here")
        cfg = _telegram_config()
        for key in ("enabled", "send_digest", "send_approvals",
                    "send_submissions", "send_new_roles"):
            if key in body:
                setattr(cfg, key, bool(body[key]))
        if "chat_id" in body:
            cfg.chat_id = str(body["chat_id"])
            try:
                cfg.validate_chat_id()
            except Exception as exc:
                raise _error(400, "bad_settings", str(exc)) from exc
        cfg.save(st.data_dir)
        return _telegram_status()

    @app.post("/api/v1/telegram/link")
    def link_telegram(body: dict) -> dict:
        """Link the user's bot. Called by the Rust backend over
        loopback (telegram_handshake) after it stored the token in
        the OS keychain — never called by the frontend directly, so
        the raw token never crosses the UI. Verifies the token with
        getMe and proves delivery with a test message before saving
        anything."""
        _mock_guard()
        from hiremeorelse.telegram import TelegramClient, TelegramConfig, TelegramError

        token = str(body.get("token") or "")
        chat_id = str(body.get("chat_id") or "")
        cfg = TelegramConfig(chat_id=chat_id)
        try:
            cfg.validate_token_shape(token)
            cfg.validate_chat_id()
        except TelegramError as exc:
            raise _error(400, "bad_settings", str(exc)) from exc
        client = TelegramClient()
        try:
            me = client.get_me(token)
            st.telegram_token = token  # memory only — never persisted
            client.send_message(
                token, chat_id,
                "HireMeOrElse linked — this is a test message. "
                "Digests and reminders will arrive here when you turn them on.")
        except TelegramError as exc:
            st.telegram_token = None
            raise _error(502, "telegram_link_failed", str(exc)) from exc
        cfg.enabled = True
        cfg.save(st.data_dir)
        return {"linked": True, "bot_username": me.get("username"),
                "chat_id": chat_id}

    @app.post("/api/v1/telegram/unlink")
    def unlink_telegram() -> dict:
        _mock_guard()
        st.telegram_token = None  # memory only — the keychain entry is
        # deleted by the Rust backend (keychain_delete) from Settings.
        cfg = _telegram_config()
        cfg.enabled = False
        cfg.chat_id = ""
        cfg.save(st.data_dir)
        return {"linked": False}

    @app.get("/api/v1/telegram/chats")
    def list_telegram_chats() -> list[dict]:
        """Chats the linked bot has seen (from getUpdates). The setup
        guide's "find your chat ID" step: the user messages the bot
        once, then picks their chat from this list instead of typing a
        number by hand. Needs a linked bot."""
        from hiremeorelse.telegram import TelegramClient, TelegramError, parse_chat_ids

        if not st.telegram_token:
            raise _error(400, "telegram_not_linked",
                         "Telegram is not linked: add your bot in Settings first")
        try:
            updates = TelegramClient().get_updates(st.telegram_token)
        except TelegramError as exc:
            raise _error(502, "telegram_send_failed", str(exc)) from exc
        return parse_chat_ids(updates)

    @app.post("/api/v1/telegram/test")
    def test_telegram() -> dict:
        _mock_guard()
        from hiremeorelse.telegram import TelegramClient, TelegramError

        cfg = _telegram_config()
        try:
            if not st.telegram_token:
                raise TelegramError(
                    "Telegram is not linked: add your bot in Settings first")
            cfg.validate_chat_id()
            TelegramClient().send_message(
                st.telegram_token, cfg.chat_id,
                "HireMeOrElse test message — your Telegram link works.")
        except TelegramError as exc:
            raise _error(502, "telegram_send_failed", str(exc)) from exc
        return {"sent": True, "chat_id": cfg.chat_id}

    @app.post("/api/v1/telegram/send-digest")
    def send_telegram_digest() -> dict:
        """Build the digest from the tracker and send it to Telegram.
        Fail-closed: a send failure is a 502 and never touches the
        approval queue or the tracker."""
        _mock_guard()
        from heartbeat.heartbeat import build_digest
        from hiremeorelse.telegram import TelegramError, send_digest_via_telegram

        cfg = _telegram_config()
        digest = build_digest(st.tracker_rows())
        try:
            result = send_digest_via_telegram(
                digest, cfg, st.telegram_token)
        except TelegramError as exc:
            raise _error(502, "telegram_send_failed", str(exc)) from exc
        return {**digest.to_dict(), **result}

    # -- native desktop notifications --------------------------------------
    # The sidecar decides what is due; the React frontend delivers each
    # due event through the Tauri notification plugin. The frontend
    # polls /due (every 60s) while the app is open. Opt-in only.
    @app.get("/api/v1/notifications/due")
    def get_notifications_due() -> dict:
        if st.mock:
            return {"enabled": False, "events": []}
        settings, _store, scheduler, times = _notification_scheduler()
        from datetime import datetime
        now = datetime.now()
        scheduler.check(now, _notification_snapshot(), times)
        return {"enabled": settings.enabled,
                "events": [e.to_dict() for e in scheduler.due(now)]}

    @app.post("/api/v1/notifications/test")
    def post_notification_test() -> dict:
        _mock_guard()
        _settings, _store, scheduler, _times = _notification_scheduler()
        from datetime import datetime
        event = scheduler.test_event(datetime.now())
        return {"event": event.to_dict()}

    @app.post("/api/v1/notifications/due/{event_id}/ack")
    def ack_notification(event_id: str) -> dict:
        _mock_guard()
        _settings, _store, scheduler, _times = _notification_scheduler()
        if not scheduler.ack(event_id):
            raise _error(404, "not_found", f"no pending notification {event_id!r}")
        return {"acked": event_id}

    # -- inbox sync (forwarded-email status proposals, PRD §10) --------
    # The app never reads the inbox: the user forwards only the job
    # emails they choose and ingests the saved text. Ingest only
    # stores proposals — nothing changes until the user approves the
    # batch (approve endpoint below). See heartbeat.inbox_sync.
    def _inbox_store():  # type: ignore[no-untyped-def]
        from heartbeat.inbox_sync import InboxProposalStore

        return InboxProposalStore(st.data_dir / "inbox_proposals.json")

    @app.post("/api/v1/inbox/ingest")
    def ingest_inbox(body: dict) -> dict:
        _mock_guard()
        from heartbeat.inbox_sync import parse_forwarded_email, propose_updates

        raw = body.get("raw", "")
        if not isinstance(raw, str) or not raw.strip():
            raise _error(400, "bad_ingest",
                         "raw must be the non-empty text of a saved email")
        email = parse_forwarded_email(raw)
        proposals, skipped = propose_updates(email, st.tracker_rows())
        _inbox_store().add_many(proposals)
        return {"proposals": [p.to_dict() for p in proposals],
                "skipped": skipped}

    @app.get("/api/v1/inbox/proposals")
    def list_inbox_proposals() -> list[dict]:
        return _inbox_store().pending()

    @app.post("/api/v1/inbox/proposals/{proposal_id}/approve")
    def approve_inbox_proposal(proposal_id: str) -> dict:
        _mock_guard()
        from heartbeat.inbox_sync import InboxSyncError, apply_proposal

        store = _inbox_store()
        proposal = store.get(proposal_id)
        if proposal is None:
            raise _error(404, "not_found", f"no proposal {proposal_id!r}")
        if proposal.get("status") != "pending":
            raise _error(409, "proposal_decided",
                         f"proposal {proposal_id} is already "
                         f"{proposal.get('status')}")
        if proposal.get("blocked"):
            raise _error(409, "proposal_blocked", proposal["blocked"])
        conn = st.connect()
        try:
            try:
                result = apply_proposal(conn, proposal)
            except InboxSyncError as exc:
                raise _error(409, "cannot_apply", str(exc)) from exc
        finally:
            conn.close()
        store.decide(proposal_id, "approved")
        return result

    @app.post("/api/v1/inbox/proposals/{proposal_id}/reject")
    def reject_inbox_proposal(proposal_id: str) -> dict:
        _mock_guard()
        from heartbeat.inbox_sync import InboxSyncError

        store = _inbox_store()
        if store.get(proposal_id) is None:
            raise _error(404, "not_found", f"no proposal {proposal_id!r}")
        try:
            store.decide(proposal_id, "rejected")
        except InboxSyncError as exc:
            raise _error(409, "proposal_decided", str(exc)) from exc
        return {"rejected": proposal_id}

    @app.get("/api/v1/inbox/silence")
    def inbox_silence() -> list[dict]:
        from heartbeat.inbox_sync import silence_spotted

        return silence_spotted(st.tracker_rows())

    # -- notion sync (one-way tracker -> Notion, PRD §10/R8) ------------
    # Metadata only, local store authoritative, dry-run first. The
    # token lives in the environment only — PATCH refuses any token
    # key. See hiremeorelse.notion_sync.
    def _notion_config():  # type: ignore[no-untyped-def]
        from hiremeorelse.notion_sync import NotionConfig

        return NotionConfig.from_env_and_file(st.data_dir)

    @app.get("/api/v1/notion")
    def get_notion() -> dict:
        return _notion_config().to_dict()

    @app.patch("/api/v1/notion")
    def patch_notion(body: dict) -> dict:
        _mock_guard()
        if any(k in body for k in ("token", "notion_token", "api_key")):
            raise _error(400, "bad_settings",
                         "the Notion token lives in the environment only "
                         "(OS keychain in the desktop app); never send it here")
        cfg = _notion_config()
        if "enabled" in body:
            cfg.enabled = bool(body["enabled"])
        if "database_id" in body:
            cfg.database_id = str(body["database_id"])
        cfg.save()
        return cfg.to_dict()

    @app.post("/api/v1/notion/dry-run")
    def notion_dry_run() -> dict:
        _mock_guard()
        from hiremeorelse.notion_sync import (
            NotionError,
            NotionNotConfigured,
            publish,
        )

        try:
            return publish(_notion_config(), st.tracker_rows(), dry_run=True)
        except NotionNotConfigured as exc:
            raise _error(409, "notion_not_configured", str(exc)) from exc
        except NotionError as exc:
            raise _error(409, "notion_schema", str(exc)) from exc

    @app.post("/api/v1/notion/publish")
    def notion_publish() -> dict:
        _mock_guard()
        from hiremeorelse.notion_sync import (
            NotionError,
            NotionNotConfigured,
            publish,
        )

        try:
            return publish(_notion_config(), st.tracker_rows(), dry_run=False)
        except NotionNotConfigured as exc:
            raise _error(409, "notion_not_configured", str(exc)) from exc
        except NotionError as exc:
            raise _error(409, "notion_schema", str(exc)) from exc

    @app.post("/api/v1/settings/master-resume")
    async def upload_master_resume(file: UploadFile = File(...)) -> dict:
        _mock_guard()
        name = (file.filename or "").lower()
        if not (name.endswith(".tex") or name.endswith(".txt")
                or name.endswith(".md") or name.endswith(".pdf")
                or name.endswith(".docx")):
            raise _error(415, "unsupported_media",
                         "Master-resume upload accepts LaTeX (.tex), plain "
                         "text (.txt/.md), PDF (.pdf) or Word (.docx).")
        # Review fixes (7 Dec 2026): cap the upload (a resume is text, not
        # a disk filler) and turn a non-UTF-8 file into a 400, not a 500.
        raw_bytes = await file.read(MAX_MASTER_RESUME_BYTES + 1)
        if len(raw_bytes) > MAX_MASTER_RESUME_BYTES:
            raise _error(413, "file_too_large",
                         f"Master resume must be under "
                         f"{MAX_MASTER_RESUME_BYTES} bytes")
        from tailoring.master import master_from_latex_source
        from tailoring.resume_import import import_master_resume

        # ``stored_text`` is what lands in profiles.master_resume_text:
        # the LaTeX source for .tex, the raw text for .txt/.md, and the
        # full extracted text for .pdf/.docx.
        master = None
        stored_text = ""
        try:
            if name.endswith(".tex"):
                stored_text = raw_bytes.decode("utf-8", errors="strict")
                master = master_from_latex_source(stored_text)
            elif name.endswith((".txt", ".md")):
                stored_text = raw_bytes.decode("utf-8", errors="strict")
            else:  # .pdf / .docx — parsed by tailoring.resume_import
                master = import_master_resume(raw_bytes, name)
                stored_text = master.all_text()
        except UnicodeDecodeError as exc:
            raise _error(400, "bad_encoding",
                         f"Master resume must be UTF-8 text: {exc}") from exc
        except Exception as exc:  # noqa: BLE001 - surface as a 400, not a 500
            raise _error(400, "bad_master_resume", str(exc)) from exc
        conn = st.connect()
        try:
            # One profile row: a re-upload UPDATES the stored master
            # resume instead of appending a row nobody ever reads
            # (review fix — the old code always INSERTed and the first
            # upload won forever).
            existing = conn.execute(
                "SELECT id FROM profiles ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if master is not None:
                values = (master.profile.full_name, master.profile.email,
                          master.profile.phone, master.profile.linkedin_url,
                          stored_text, master.profile.voice_sample)
                if existing is not None:
                    conn.execute(
                        "UPDATE profiles SET full_name=?, email=?, phone=?,"
                        " linkedin_url=?, master_resume_text=?, voice_sample=?"
                        " WHERE id=?",
                        (*values, existing[0]),
                    )
                else:
                    conn.execute(
                        "INSERT INTO profiles (full_name, email, phone, linkedin_url,"
                        " master_resume_text, voice_sample) VALUES (?,?,?,?,?,?)",
                        values,
                    )
                conn.commit()
                return {"stored": True, "full_name": master.profile.full_name,
                        "email": master.profile.email}
            if existing is not None:
                conn.execute(
                    "UPDATE profiles SET full_name='', email='',"
                    " master_resume_text=? WHERE id=?",
                    (stored_text, existing[0]),
                )
            else:
                conn.execute(
                    "INSERT INTO profiles (full_name, email, master_resume_text)"
                    " VALUES (?,?,?)",
                    ("", "", stored_text),
                )
            conn.commit()
            return {"stored": True, "note": "Plain text stored as master resume text; "
                    "structured parsing needs LaTeX or a built master resume."}
        finally:
            conn.close()

    @app.get("/api/v1/mcp/tools")
    def mcp_tools() -> list[dict]:
        from mcp_server.tools import list_tools
        return list_tools()

    # -- events -----------------------------------------------------------------------
    @app.websocket("/ws/events")
    async def events_socket(websocket: WebSocket) -> None:
        # Middleware does not run for WebSockets, so auth is checked
        # here, before accept(). Browsers cannot set an Authorization
        # header on a WebSocket handshake, so the token is accepted
        # either as the header or as a ?token= query parameter
        # (loopback only). Anything else is refused with close code
        # 4401 (application-level "unauthorized").
        authorised = is_authorized(
            websocket.headers.get("authorization"), token)
        if not authorised and token:
            authorised = tokens_match(
                websocket.query_params.get("token"), token)
        if not authorised:
            await websocket.close(code=4401)
            return
        await websocket.accept()
        st._sockets.add(websocket)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            st._sockets.discard(websocket)

    return app


def main(argv: list[str] | None = None) -> None:
    """CLI entrypoint: ``python -m hiremeorelse.sidecar``."""
    import argparse

    parser = argparse.ArgumentParser(description="HireMeOrElse sidecar server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", default=None, help="SQLite DB path")
    parser.add_argument("--mock", action="store_true", help="Serve demo fixtures")
    parser.add_argument("--token", default=None,
                        help="Opt-in Bearer token (or set "
                             "HIREMEORELSE_SIDECAR_TOKEN / "
                             "HIREMEORELSE_LOCAL_TOKEN)")
    args = parser.parse_args(argv)
    if args.host != "127.0.0.1":
        raise SystemExit("Sidecar binds 127.0.0.1 only.")
    import uvicorn

    state = SidecarState(db_path=args.db, mock=args.mock)
    # Gstack informational (7 Dec 2026): uvicorn's access log records
    # the request line, and the WebSocket handshake accepts the token
    # as ?token= — so with access logging on, the token lands in
    # sidecar stdout logs, contradicting "never logged". The sidecar
    # is a loopback desktop process; submission attempts are logged
    # by the engine, not by the HTTP access log, so access logging
    # stays off here rather than dropping the ?token= path browsers
    # need for the WebSocket handshake.
    uvicorn.run(create_app(state, token=args.token),
                host=args.host, port=args.port, log_level="info",
                access_log=False)


if __name__ == "__main__":
    main()
