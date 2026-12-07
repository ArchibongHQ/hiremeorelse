"""Breezy HR adapter (Tier A).

Endpoint (live-probed 200, 7 Dec 2026, real customer boards):
    GET https://{company}.breezy.hr/json

Shape: a JSON array. Real items carry the title in ``name`` (not
``position``), ``location`` and ``company`` as dicts (location has a
display ``name`` like "Nairobi, KE" plus ``city`` / ``country`` /
``is_remote``), and no ``description`` or ``compensation`` in the list
— the list endpoint carries no description or pay.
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


def _location(item: dict) -> str:
    """Location text. Live feed (7 Dec 2026, real customer boards): a dict
    with a display ``name`` ("Nairobi, KE"), ``city``, a ``country``
    dict and ``is_remote`` — never a plain string. Older demo payloads
    used a string; both shapes are accepted."""
    loc = item.get("location") or {}
    if isinstance(loc, dict):
        if loc.get("name"):
            return str(loc["name"])
        country = loc.get("country")
        country_name = (country.get("name", "") if isinstance(country, dict)
                        else str(country or ""))
        parts = [loc.get("city", ""), country_name]
        return ", ".join(p for p in parts if p)
    return str(loc)


def _company(item: dict, board: dict) -> str:
    """Company name. Live feed: a dict (``{"name": "Busha", ...}``)."""
    company = item.get("company")
    if isinstance(company, dict):
        return company.get("name", "") or board.get("company", board.get("slug", ""))
    if company:
        return str(company)
    return board.get("company", board.get("slug", ""))


def _work_mode(item: dict) -> str:
    """Remote when the location dict flags ``is_remote``; else the
    free-text location."""
    loc = item.get("location") or {}
    if isinstance(loc, dict) and loc.get("is_remote") is True:
        return "remote"
    return normalise_work_mode(_location(item))


def parse(payload: list, board: dict) -> list[JobPosting]:
    """Pure parser: Breezy JSON array -> JobPostings."""
    slug = board.get("slug", "")
    jobs = []
    for item in payload or []:
        salary = item.get("compensation") or item.get("salary") or ""
        jobs.append(JobPosting(
            id=f"breezy:{item.get('id') or item.get('position_id')}",
            title=item.get("name", "") or item.get("position", "") or item.get("title", ""),
            company=_company(item, board),
            location=_location(item),
            work_mode=_work_mode(item),
            url=item.get("url", ""),
            posted_at=_parse_date(item.get("published_date")),
            description=item.get("description", "") or "",
            source=SOURCE,
            salary_raw=salary if isinstance(salary, str) else str(salary),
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
