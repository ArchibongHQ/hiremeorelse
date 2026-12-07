"""SmartRecruiters adapter (Tier A).

Endpoint (live-probed 200, 7 Dec 2026, BoschGroup — totalFound 5,128):
    GET https://api.smartrecruiters.com/v1/companies/{company}/postings?limit=100&offset=0

Shape: {"totalFound": N, "content": [...]}. An unknown company returns
200 with an empty list (no clean 404) — validate ``totalFound`` / empty
content rather than relying on status. No description or pay in the list;
fetch the posting detail (``ref`` URL) only for matched roles.
"""

from __future__ import annotations

import json

from discovery.http_client import FetchError, http_get, validate_board_field
from discovery.models import JobPosting, normalise_work_mode

SOURCE = "smartrecruiters"
BASE_URL = "https://api.smartrecruiters.com/v1/companies/{company}/postings"
PAGE_LIMIT = 100


def _location(item: dict) -> str:
    loc = item.get("location") or {}
    if isinstance(loc, dict):
        parts = [loc.get("city", ""), loc.get("region", ""), loc.get("country", "")]
        return ", ".join(p for p in parts if p)
    return str(loc)


def parse(payload: dict, board: dict) -> list[JobPosting]:
    """Pure parser: SmartRecruiters list payload -> JobPostings."""
    company = board.get("company", board.get("slug", ""))
    jobs = []
    if not isinstance(payload, dict):
        raise FetchError("unexpected SmartRecruiters payload: not an object")
    items = payload.get("content", [])
    if not isinstance(items, list):
        raise FetchError("unexpected SmartRecruiters payload: 'content' is not a list")
    for item in items:
        if not isinstance(item, dict):
            continue
        jobs.append(JobPosting(
            id=f"smartrecruiters:{item.get('id')}",
            title=item.get("name", ""),
            company=item.get("company", {}).get("name", company) if isinstance(item.get("company"), dict) else company,
            location=_location(item),
            work_mode=normalise_work_mode(str(item.get("location") or "")),
            url=item.get("ref", ""),
            posted_at=None,  # list carries no posted date; detail fetch fills it
            description="",
            source=SOURCE,
            salary_raw="",
        ))
    return jobs


def fetch(board: dict, http_get=http_get, max_results: int = 500) -> list[JobPosting]:
    """Fetch one SmartRecruiters company, paging 100 at a time."""
    company = board.get("slug") or board.get("company")
    if not company:
        raise FetchError("SmartRecruiters fetch needs board['slug']")
    company = validate_board_field(company, "company")
    jobs: list[JobPosting] = []
    offset = 0
    while len(jobs) < max_results:
        url = f"{BASE_URL.format(company=company)}?limit={PAGE_LIMIT}&offset={offset}"
        raw = http_get(url)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise FetchError(f"invalid JSON from SmartRecruiters {company}: {exc}") from exc
        page = parse(payload, board)
        if not page:
            break
        jobs.extend(page)
        offset += PAGE_LIMIT
        if offset >= payload.get("totalFound", 0):
            break
    return jobs[:max_results]
