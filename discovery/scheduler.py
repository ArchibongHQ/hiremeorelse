"""Discovery scheduler + deduplication (PRD section 5, R14).

Cadence (PRD section 5): discovery runs every 6 hours per source;
top-50 employers run 2–4x/day. This module resolves the overlap as:
top-50 boards every 6h (4x/day) and every other board every 12h
(2x/day) — both inside the PRD's stated ranges. The scheduler is a
plain function, not a daemon: the host's cron/launchd (desktop) or
cron + watch-hook (Space) calls :func:`run` on that cadence.

Deduplication (PRD section 5): canonical URL (strip tracking params,
sort the remainder) -> MD5, first 16 hex chars, as the lead ID; plus a
company/title fingerprint so the same role found under two URLs (or
re-posted) is recognised as the same lead.

State (JSON, under the data dir — never in the repo):
- ``scheduler_state.json``: last-run time per (source, board).
- ``seen_leads.json``: lead IDs + fingerprints already delivered.
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from discovery import gate as gate_module
from discovery import ranking as ranking_module
from discovery.models import JobPosting, UserProfile, utcnow
from discovery.registry import Registry
from hiremeorelse.atomic import atomic_write_json

# Query params that identify the click, not the job — stripped before
# the canonical URL is hashed.
TRACKING_PARAMS = frozenset({
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "utm_id", "gclid", "fbclid", "msclkid", "mc_cid", "mc_eid", "ref",
    "referrer", "source", "trk", "trkInfo", "_ga", "_gac", "vero_id",
    "vero_conv", "yclid", "dclid", "gbraid", "wbraid",
})

TOP50_INTERVAL = timedelta(hours=6)    # top-50 employers: 4x/day
DEFAULT_INTERVAL = timedelta(hours=12)  # other boards: 2x/day


def canonical_url(url: str) -> str:
    """Canonical form of a job URL: lowercased scheme/host, tracking
    params stripped, remaining query params sorted, fragment dropped,
    trailing slash on the path removed (except the root)."""
    if not url:
        return ""
    parsed = urllib.parse.urlsplit(url.strip())
    scheme = (parsed.scheme or "https").lower()
    host = parsed.netloc.lower()
    path = parsed.path.rstrip("/") or "/"
    query = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    kept = sorted((k, v) for k, v in query if k.lower() not in TRACKING_PARAMS)
    query_string = urllib.parse.urlencode(kept)
    rebuilt = urllib.parse.urlunsplit((scheme, host, path, query_string, ""))
    return rebuilt


def lead_id(url: str) -> str:
    """Lead ID: MD5 of the canonical URL, first 16 hex chars."""
    digest = hashlib.md5(canonical_url(url).encode("utf-8")).hexdigest()
    return digest[:16]


def fingerprint(company: str, title: str) -> str:
    """Company/title fingerprint: normalised text -> MD5 first 16 hex.

    Catches the same role re-posted under a different URL, and the same
    URL re-used for a different role (fingerprint changes, URL does not).
    """
    normalised = re.sub(
        r"\s+", " ",
        f"{company.strip().lower()}|{title.strip().lower()}",
    )
    return hashlib.md5(normalised.encode("utf-8")).hexdigest()[:16]


def dedup_key(posting: JobPosting) -> tuple[str, str]:
    """(lead_id, fingerprint) for a posting."""
    return lead_id(posting.url), fingerprint(posting.company, posting.title)


class SeenStore:
    """Persistent set of seen lead IDs + fingerprints (JSON file)."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._ids: set[str] = set()
        self._fingerprints: set[str] = set()
        self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text())
        except (OSError, json.JSONDecodeError):
            return
        if isinstance(data, dict):
            self._ids = set(data.get("lead_ids", []))
            self._fingerprints = set(data.get("fingerprints", []))

    def save(self) -> None:
        # Atomic write (review fix, 7 Dec 2026): a torn file used to be
        # read back as empty, re-delivering seen leads as "new".
        atomic_write_json(self.path, {
            "lead_ids": sorted(self._ids),
            "fingerprints": sorted(self._fingerprints),
        })

    def is_seen(self, posting: JobPosting) -> bool:
        """Seen by URL (lead ID) or by company/title fingerprint."""
        lid, fp = dedup_key(posting)
        return lid in self._ids or fp in self._fingerprints

    def mark_seen(self, posting: JobPosting) -> None:
        lid, fp = dedup_key(posting)
        self._ids.add(lid)
        self._fingerprints.add(fp)


@dataclass
class Scheduler:
    """Runs discovery on cadence, dedups, gates, and ranks.

    ``run`` returns a summary dict (counts per source, per ring, and
    rejections by reason) and persists last-run times + seen leads.
    It never raises for a single board failure — the registry records
    the health event and the run continues.
    """

    registry: Registry
    profile: UserProfile = field(default_factory=UserProfile)
    data_dir: str | Path = "~/.hiremeorelse"
    resume_text: str = ""
    feedback_store: ranking_module.FeedbackStore | None = None
    url_checker: object = None  # callable(url) -> "ok"|"not_found"|"redirect_generic"

    def __post_init__(self) -> None:
        self.data_dir = Path(self.data_dir).expanduser()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._state_path = self.data_dir / "scheduler_state.json"
        self._seen = SeenStore(self.data_dir / "seen_leads.json")
        self._state = self._load_state()

    # -- state ----------------------------------------------------------
    def _load_state(self) -> dict:
        try:
            data = json.loads(self._state_path.read_text())
        except (OSError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save_state(self) -> None:
        atomic_write_json(self._state_path, self._state)

    @staticmethod
    def _state_key(source: str, board: dict) -> str:
        board_id = board.get("slug") or board.get("tenant") or board.get("company") or "default"
        return f"{source}:{board_id}"

    def _interval(self, board: dict) -> timedelta:
        return TOP50_INTERVAL if board.get("_top50") else DEFAULT_INTERVAL

    def due_boards(self, now: datetime | None = None) -> list[tuple[str, dict]]:
        """Boards whose last run is older than their interval (or never)."""
        now = now or utcnow()
        due = []
        for source, board in self.registry.all_boards():
            key = self._state_key(source, board)
            last = self._state.get(key)
            if last is None:
                due.append((source, board))
                continue
            try:
                last_dt = datetime.fromisoformat(last)
            except ValueError:
                due.append((source, board))
                continue
            if now - last_dt >= self._interval(board):
                due.append((source, board))
        return due

    # -- one run --------------------------------------------------------
    def run(self, now: datetime | None = None) -> dict:
        """Run discovery for every due board. Returns a summary dict."""
        now = now or utcnow()
        summary: dict = {
            "at": now.isoformat(),
            "boards_run": 0,
            "boards_failed": 0,
            "fetched": 0,
            "new": 0,
            "duplicates": 0,
            "gate_passed": 0,
            "gate_rejected": 0,
            "rings": {"0": 0, "1": 0, "2": 0},
            "rejections_by_reason": {},
            "ranked": 0,
            "tailor_ready": 0,
            "errors": [],
        }
        for source, board in self.due_boards(now):
            key = self._state_key(source, board)
            try:
                postings = self.registry.fetch_board(source, board)
            except Exception as exc:  # noqa: BLE001 — one board must not kill the run
                summary["boards_failed"] += 1
                summary["errors"].append({"source": source, "error": str(exc)})
                continue
            self._state[key] = now.isoformat()
            summary["boards_run"] += 1
            summary["fetched"] += len(postings)
            fresh: list[JobPosting] = []
            for posting in postings:
                if self._seen.is_seen(posting):
                    summary["duplicates"] += 1
                    continue
                self._seen.mark_seen(posting)
                fresh.append(posting)
                summary["new"] += 1
            passed, rejected = gate_module.gate_batch(
                fresh, profile=self.profile, now=now,
                url_checker=self.url_checker,
                log_path=self.data_dir / "rejections.jsonl",
            )
            summary["gate_passed"] += len(passed)
            summary["gate_rejected"] += len(rejected)
            for result in rejected:
                for reason in result.reasons:
                    summary["rejections_by_reason"][reason] = (
                        summary["rejections_by_reason"].get(reason, 0) + 1)
            for result in passed:
                summary["rings"][str(result.ring)] += 1
                feedback_delta = 0.0
                if self.feedback_store is not None:
                    feedback_delta = self.feedback_store.delta_for(result.posting.id)
                scored = ranking_module.score(
                    result.posting, self.profile, resume_text=self.resume_text,
                    feedback_delta=feedback_delta, now=now)
                summary["ranked"] += 1
                if scored.tailor:
                    summary["tailor_ready"] += 1
        self._save_state()
        self._seen.save()
        return summary
