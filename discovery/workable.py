"""Workable adapter (Tier A).

Endpoint (live-probed 200, 7 Dec 2026, Hugging Face account payload):
    GET https://apply.workable.com/api/v1/widget/accounts/{company}?details=true

The identity key is ``shortcode``, not ``id``. The 7 Dec probe confirmed
the account payload but did not fully inspect the jobs-array shape, so
this parser accepts the two shapes web sources confirm (``jobs`` list on
the account payload, and a bare ``{"jobs": [...]}`` payload) and must be
re-verified against a live board before shipping as a core feed.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from discovery.http_client import FetchError, http_get, validate_board_field
from discovery.models import JobPosting, normalise_work_mode

SOURCE = "workable"
BASE_URL = "https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true"


def _parse_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def parse(payload: dict, board: dict) -> list[JobPosting]:
    """Pure parser: Workable account/jobs payload -> JobPostings."""
    slug = board.get("slug", "")
    if not isinstance(payload, dict):
        raise FetchError("unexpected Workable payload: not an object")
    company = board.get("company", payload.get("name", slug))
    items = payload.get("jobs", []) or []
    if not isinstance(items, list):
        raise FetchError("unexpected Workable payload: 'jobs' is not a list")
    jobs = []
    for item in items:
        if not isinstance(item, dict):
            continue
        loc = item.get("location") or {}
        location = loc.get("city", "") if isinstance(loc, dict) else str(loc)
        if isinstance(loc, dict) and loc.get("country"):
            location = f"{location}, {loc['country']}".strip(", ")
        jobs.append(JobPosting(
            id=f"workable:{item.get('shortcode') or item.get('id')}",
            title=item.get("title", ""),
            company=company,
            location=location,
            work_mode=normalise_work_mode(item.get("workplace", "") or location),
            url=item.get("url", ""),
            posted_at=_parse_date(item.get("published") or item.get("created_at")),
            description=item.get("description", "") or "",
            source=SOURCE,
            salary_raw=item.get("salary", "") or "",
        ))
    return jobs


def fetch(board: dict, http_get=http_get) -> list[JobPosting]:
    """Fetch one Workable account. ``board``: {"slug": ..., "company": ...}."""
    slug = board.get("slug")
    if not slug:
        raise FetchError("Workable fetch needs board['slug']")
    slug = validate_board_field(slug, 'slug')
    raw = http_get(BASE_URL.format(slug=slug))
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise FetchError(f"invalid JSON from Workable {slug}: {exc}") from exc
    return parse(payload, board)
