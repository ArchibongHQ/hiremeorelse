"""Breezy HR adapter (Tier A).

Endpoint (live-probed 200, 7 Dec 2026, demo board):
    GET https://{company}.breezy.hr/json

Shape: a JSON array; ``published_date`` and free-text compensation.
Small ATS. Note the probe hit the demo board ("Employee #12" test jobs)
— validate against a real customer board before shipping as a core feed.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from discovery.http_client import FetchError, http_get, validate_board_field
from discovery.models import JobPosting, normalise_work_mode

SOURCE = "breezy"
BASE_URL = "https://{slug}.breezy.hr/json"


def _parse_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def parse(payload: list, board: dict) -> list[JobPosting]:
    """Pure parser: Breezy JSON array -> JobPostings."""
    slug = board.get("slug", "")
    company = board.get("company", slug)
    jobs = []
    for item in payload or []:
        jobs.append(JobPosting(
            id=f"breezy:{item.get('id') or item.get('position_id')}",
            title=item.get("position", "") or item.get("title", ""),
            company=item.get("company", company),
            location=item.get("location", "") or "",
            work_mode=normalise_work_mode(item.get("location", "")),
            url=item.get("url", ""),
            posted_at=_parse_date(item.get("published_date")),
            description=item.get("description", "") or "",
            source=SOURCE,
            salary_raw=item.get("compensation", "") or "",
        ))
    return jobs


def fetch(board: dict, http_get=http_get) -> list[JobPosting]:
    """Fetch one Breezy board. ``board``: {"slug": ..., "company": ...}."""
    slug = board.get("slug")
    if not slug:
        raise FetchError("Breezy fetch needs board['slug']")
    slug = validate_board_field(slug, 'slug')
    raw = http_get(BASE_URL.format(slug=slug))
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise FetchError(f"invalid JSON from Breezy {slug}: {exc}") from exc
    if not isinstance(payload, list):
        raise FetchError(f"unexpected Breezy payload for {slug}: not a list")
    return parse(payload, board)
