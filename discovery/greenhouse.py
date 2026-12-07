"""Greenhouse adapter (Tier A).

Endpoint (live-probed 200, 7 Dec 2026, Stripe board):
    GET https://boards-api.greenhouse.io/v1/boards/{slug}/jobs
    Optional: ?content=true for the full HTML description + department/office
    (can be ~10 MB on big boards — fetch the list first, details sparingly,
    only for matched roles).
    EU host: boards-api.eu.greenhouse.io.

Date rule: use ``first_published``, NOT ``updated_at`` — updated_at bumps
on edits and is not a post date.

POST-apply needs a per-company Job Board API key we cannot have, so this
adapter is read-only by design (auto-apply cannot use this API).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from discovery.http_client import FetchError, http_get, validate_board_field
from discovery.models import JobPosting, normalise_work_mode

SOURCE = "greenhouse"
BASE_URL = "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
EU_BASE_URL = "https://boards-api.eu.greenhouse.io/v1/boards/{slug}/jobs"


def _parse_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        # Greenhouse dates are ISO 8601, e.g. "2026-12-01T10:00:00-05:00".
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def parse(payload: dict, board: dict) -> list[JobPosting]:
    """Pure parser: Greenhouse list payload -> JobPostings.

    ``board`` needs ``slug`` (and optionally ``company`` to fill in when the
    payload carries no company name — the list payload does not).
    """
    slug = board.get("slug", "")
    company = board.get("company", slug)
    jobs = []
    if not isinstance(payload, dict):
        raise FetchError("unexpected Greenhouse payload: not an object")
    items = payload.get("jobs", [])
    if not isinstance(items, list):
        raise FetchError("unexpected Greenhouse payload: 'jobs' is not a list")
    for item in items:
        if not isinstance(item, dict):
            continue
        location = item.get("location") or {}
        jobs.append(JobPosting(
            id=f"greenhouse:{item.get('id')}",
            title=item.get("title", ""),
            company=company,
            location=location.get("name", "") if isinstance(location, dict) else str(location),
            work_mode=normalise_work_mode(location.get("name", "") if isinstance(location, dict) else ""),
            url=item.get("absolute_url", ""),
            posted_at=_parse_date(item.get("first_published")),
            description=item.get("content", "") or "",
            source=SOURCE,
            salary_raw="",
        ))
    return jobs


def fetch(board: dict, http_get=http_get) -> list[JobPosting]:
    """Fetch one Greenhouse board. ``board``: {"slug": ..., "company": ...}."""
    slug = board.get("slug")
    if not slug:
        raise FetchError("Greenhouse fetch needs board['slug']")
    slug = validate_board_field(slug, 'slug')
    base = EU_BASE_URL if board.get("region") == "eu" else BASE_URL
    url = base.format(slug=slug)
    raw = http_get(url)
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise FetchError(f"invalid JSON from Greenhouse board {slug}: {exc}") from exc
    return parse(payload, board)
