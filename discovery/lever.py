"""Lever adapter (Tier A).

Endpoint (live-probed 200, 7 Dec 2026, Spotify board):
    GET https://api.lever.co/v0/postings/{slug}?mode=json
    EU host: api.eu.lever.co
    Optional: ?skip=N&limit=M for paging.

Shape: a bare JSON array (not an object). ``createdAt`` is epoch
milliseconds. ``descriptionPlain`` is included free. The payload carries
no company name, no updated date and no req id — the board slug / config
supplies the company name.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from discovery.http_client import FetchError, http_get, validate_board_field
from discovery.models import JobPosting, normalise_work_mode

SOURCE = "lever"
BASE_URL = "https://api.lever.co/v0/postings/{slug}?mode=json"
EU_BASE_URL = "https://api.eu.lever.co/v0/postings/{slug}?mode=json"


def _parse_date(epoch_ms) -> datetime | None:
    if not epoch_ms:
        return None
    try:
        return datetime.fromtimestamp(int(epoch_ms) / 1000, tz=timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def parse(payload: list, board: dict) -> list[JobPosting]:
    """Pure parser: Lever postings array -> JobPostings."""
    slug = board.get("slug", "")
    company = board.get("company", slug)
    jobs = []
    for item in payload or []:
        categories = item.get("categories") or {}
        location = categories.get("location", "") or ""
        commitment = categories.get("commitment", "") or ""
        workplace = item.get("workplaceType", "") or ""
        raw_mode = "remote" if "remote" in workplace.lower() else location
        jobs.append(JobPosting(
            id=f"lever:{item.get('id')}",
            title=item.get("text", ""),
            company=company,
            location=location,
            work_mode=normalise_work_mode(raw_mode),
            url=item.get("hostedUrl", "") or item.get("applyUrl", ""),
            posted_at=_parse_date(item.get("createdAt")),
            description=item.get("descriptionPlain", "") or item.get("description", ""),
            source=SOURCE,
            salary_raw=item.get("salaryDescription", "") or "",
        ))
    return jobs


def fetch(board: dict, http_get=http_get, limit: int | None = None) -> list[JobPosting]:
    """Fetch one Lever board. ``board``: {"slug": ..., "company": ...}."""
    slug = board.get("slug")
    if not slug:
        raise FetchError("Lever fetch needs board['slug']")
    slug = validate_board_field(slug, 'slug')
    base = EU_BASE_URL if board.get("region") == "eu" else BASE_URL
    url = base.format(slug=slug)
    if limit:
        url += f"&limit={int(limit)}"
    raw = http_get(url)
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise FetchError(f"invalid JSON from Lever board {slug}: {exc}") from exc
    if not isinstance(payload, list):
        raise FetchError(f"unexpected Lever payload for board {slug}: not a list")
    return parse(payload, board)
