"""Recruitee adapter (Tier A).

Endpoint (live-probed 200, 7 Dec 2026, bunq):
    GET https://{company}.recruitee.com/api/offers/

Shape: {"offers": [...]}; salary fields are present on many offers.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from discovery.http_client import FetchError, http_get, validate_board_field
from discovery.models import JobPosting, normalise_work_mode

SOURCE = "recruitee"
BASE_URL = "https://{slug}.recruitee.com/api/offers/"


def _parse_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def _salary(item: dict) -> str:
    salary = item.get("salary") or {}
    if isinstance(salary, dict):
        parts = [str(salary.get(k)) for k in ("min", "max", "currency")
                 if salary.get(k) is not None]
        return " - ".join(parts)
    return str(salary)


def parse(payload: dict, board: dict) -> list[JobPosting]:
    """Pure parser: Recruitee offers payload -> JobPostings."""
    slug = board.get("slug", "")
    company = board.get("company", slug)
    jobs = []
    if not isinstance(payload, dict):
        raise FetchError("unexpected Recruitee payload: not an object")
    items = payload.get("offers", [])
    if not isinstance(items, list):
        raise FetchError("unexpected Recruitee payload: 'offers' is not a list")
    for item in items:
        if not isinstance(item, dict):
            continue
        jobs.append(JobPosting(
            id=f"recruitee:{item.get('id')}",
            title=item.get("title", ""),
            company=company,
            location=item.get("location", "") or "",
            work_mode=normalise_work_mode(item.get("remote", "") or item.get("location", "")),
            url=item.get("careers_url", "") or item.get("url", ""),
            posted_at=_parse_date(item.get("created_at") or item.get("published_at")),
            description=item.get("description", "") or "",
            source=SOURCE,
            salary_raw=_salary(item),
        ))
    return jobs


def fetch(board: dict, http_get=http_get) -> list[JobPosting]:
    """Fetch one Recruitee board. ``board``: {"slug": ..., "company": ...}."""
    slug = board.get("slug")
    if not slug:
        raise FetchError("Recruitee fetch needs board['slug']")
    slug = validate_board_field(slug, 'slug')
    raw = http_get(BASE_URL.format(slug=slug))
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise FetchError(f"invalid JSON from Recruitee {slug}: {exc}") from exc
    return parse(payload, board)
