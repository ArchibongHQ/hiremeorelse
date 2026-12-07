"""Ashby adapter (Tier A).

Endpoint (live-probed 200, 7 Dec 2026, OpenAI board — 14.6 MB, ~12 s):
    GET https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true

Gotchas (all live-probed):
- Send a real User-Agent: the default Python-urllib UA gets 403.
- No pagination: the whole board comes back in one response (OpenAI:
  814 jobs). Fetch the list first; fetch details sparingly.
- Unknown slug -> 404 plain-text "Not Found".
- Slug is case-insensitive.
- ``publishedAt`` is ISO but date-only (no updated date); the date-only
  flag is set so the gate treats it as "today" when it is today's date.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from discovery.http_client import (
    FetchError,
    NotFound,
    http_get,
    validate_board_field,
)
from discovery.models import JobPosting, normalise_work_mode

SOURCE = "ashby"
BASE_URL = "https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true"


def _parse_date(raw: str | None) -> tuple[datetime | None, bool]:
    """Return (posted_at, date_only). Ashby gives a date, not a datetime."""
    if not raw:
        return None, False
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None, False
    date_only = "T" not in raw
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed, date_only


def _salary(compensation: dict | None) -> str:
    if not compensation:
        return ""
    parts = []
    for key in ("salaryRange", "compensationTierSummary"):
        if compensation.get(key):
            parts.append(str(compensation[key]))
    summary = compensation.get("summary")
    if summary:
        parts.append(str(summary))
    return "; ".join(parts)


def parse(payload: dict, board: dict) -> list[JobPosting]:
    """Pure parser: Ashby job-board payload -> JobPostings."""
    slug = board.get("slug", "")
    jobs = []
    if not isinstance(payload, dict):
        raise FetchError("unexpected Ashby payload: not an object")
    items = payload.get("jobs", [])
    if not isinstance(items, list):
        raise FetchError("unexpected Ashby payload: 'jobs' is not a list")
    for item in items:
        if not isinstance(item, dict):
            continue
        posted_at, date_only = _parse_date(item.get("publishedAt"))
        location = item.get("location", "") or ""
        workplace = item.get("workplaceType", "") or ""
        jobs.append(JobPosting(
            id=f"ashby:{item.get('id')}",
            title=item.get("title", ""),
            company=item.get("companyName", "") or board.get("company", slug),
            location=location,
            work_mode=normalise_work_mode(workplace or location),
            url=item.get("jobUrl", ""),
            posted_at=posted_at,
            description=item.get("descriptionPlain", "") or item.get("descriptionHtml", ""),
            source=SOURCE,
            salary_raw=_salary(item.get("compensation")),
            date_only=date_only,
        ))
    return jobs


def fetch(board: dict, http_get=http_get) -> list[JobPosting]:
    """Fetch one Ashby board. ``board``: {"slug": ..., "company": ...}."""
    slug = board.get("slug")
    if not slug:
        raise FetchError("Ashby fetch needs board['slug']")
    # Ashby slugs are path segments (api.ashbyhq.com/.../job-board/{slug}),
    # not hostnames, so dots are allowed here — a real slug can be a dotted
    # name (kraken.com, mistral.ai). Dots stay rejected in subdomain-position
    # fields; see validate_board_field(allow_dot=True).
    slug = validate_board_field(slug, 'slug', allow_dot=True)
    url = BASE_URL.format(slug=slug)
    try:
        raw = http_get(url)
    except NotFound as exc:
        raise FetchError(f"Ashby board not found: {slug}") from exc
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise FetchError(f"invalid JSON from Ashby board {slug}: {exc}") from exc
    return parse(payload, board)
