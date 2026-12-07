"""Workday adapter (Tier A, with caveat: undocumented).

Endpoint (live-probed 200, 7 Dec 2026, NVIDIA — total 2000):
    POST https://{tenant}.{shard}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs
    body: {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": ""}
    Detail: GET .../wday/cxs/{tenant}/{site}{externalPath}

This is the undocumented internal ``cxs`` candidate-experience API the
careers page itself calls — stable for years but not published for third
parties. Rules from the probe:
- ``limit`` is capped at 20 per page.
- ``total`` is capped at 2,000 (NVIDIA reports 2,000 but actually has
  2,692) — split capped sites by facet (pass ``facets`` to fetch, e.g.
  a location or job-family facet, and run once per facet value).
- ``postedOn`` in the list is fuzzy text ("Posted Today", "Posted
  Yesterday"); the exact ISO date is only on the detail page
  (``jobPostingInfo``). The list parser keeps the fuzzy value as a
  best-effort date (today/yesterday/N days ago); fetch with
  ``fetch_details=True`` for exact dates on matched roles only.
- Send a browser UA: the first probe attempt without one failed; the
  retry with a Mozilla UA succeeded. ~120 ms delay between hosts; do not
  fire many concurrent POSTs (429).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

from discovery.http_client import FetchError, http_get, validate_board_field
from discovery.models import JobPosting, normalise_work_mode

SOURCE = "workday"
PAGE_LIMIT = 20
TOTAL_CAP = 2000
URL_TEMPLATE = "https://{tenant}.{shard}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"

_FUZZY_RE = re.compile(
    r"(?i)posted\s+(today|yesterday|(\d+)\s+days?\s+ago|(\d+)\s+weeks?\s+ago)"
)


def parse_fuzzy_posted_on(raw: str | None, now: datetime | None = None) -> datetime | None:
    """Parse Workday's fuzzy list date ("Posted Today") into a date.

    Returns midnight UTC of that day; the result is date-only, so callers
    should set date_only=True (D4: date-only counts as "today").
    """
    if not raw:
        return None
    now = now or datetime.now(timezone.utc)
    match = _FUZZY_RE.search(raw)
    if not match:
        return None
    today = now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    token = match.group(1).lower()
    if token == "today":
        return today
    if token == "yesterday":
        return today - timedelta(days=1)
    if match.group(2):
        return today - timedelta(days=int(match.group(2)))
    if match.group(3):
        return today - timedelta(weeks=int(match.group(3)))
    return None


def _parse_iso(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def parse(payload: dict, board: dict, now: datetime | None = None) -> list[JobPosting]:
    """Pure parser: Workday list payload -> JobPostings (fuzzy dates)."""
    tenant = board.get("tenant", "")
    shard = board.get("shard", "")
    site = board.get("site", "")
    company = board.get("company", tenant)
    base = f"https://{tenant}.{shard}.myworkdayjobs.com"
    jobs = []
    if not isinstance(payload, dict):
        raise FetchError("unexpected Workday payload: not an object")
    items = payload.get("jobPostings", [])
    if not isinstance(items, list):
        raise FetchError("unexpected Workday payload: 'jobPostings' is not a list")
    for item in items:
        if not isinstance(item, dict):
            continue
        posted_at = parse_fuzzy_posted_on(item.get("postedOn"), now=now)
        external_path = item.get("externalPath", "")
        req_id = external_path.rstrip("/").split("/")[-1] if external_path else item.get("title", "")
        jobs.append(JobPosting(
            id=f"workday:{req_id}",
            title=item.get("title", ""),
            company=company,
            location=item.get("locationsText", "") or "",
            work_mode=normalise_work_mode(item.get("locationsText", "")),
            url=f"{base}{external_path}" if external_path else "",
            posted_at=posted_at,
            description="",
            source=SOURCE,
            salary_raw="",
            date_only=True,
        ))
    return jobs


def parse_detail(payload: dict, board: dict, url: str = "") -> JobPosting | None:
    """Pure parser: one Workday detail payload -> JobPosting (exact date)."""
    if not isinstance(payload, dict):
        raise FetchError("unexpected Workday detail payload: not an object")
    info = payload.get("jobPostingInfo") or {}
    if not info:
        return None
    posted_at = _parse_iso(info.get("postedOn") or info.get("startDate"))
    return JobPosting(
        id=f"workday:{info.get('jobReqId', '')}",
        title=info.get("jobTitle", ""),
        company=board.get("company", board.get("tenant", "")),
        location=info.get("location", "") or "",
        work_mode=normalise_work_mode(info.get("location", "")),
        url=url,
        posted_at=posted_at,
        description=info.get("jobDescription", "") or "",
        source=SOURCE,
        salary_raw=info.get("payRange", "") or "",
        date_only=posted_at is not None and "T" not in str(info.get("postedOn", "")),
    )


def fetch(board: dict, http_get=http_get, facets: dict | None = None,
          search_text: str = "", max_pages: int | None = None) -> list[JobPosting]:
    """Fetch one Workday board, paging 20 at a time up to the 2,000 cap.

    ``board``: {"tenant": ..., "shard": "wd5", "site": ..., "company": ...}.
    ``facets``: appliedFacets dict to split a capped (>2,000) site.
    """
    tenant = board.get("tenant")
    shard = board.get("shard")
    site = board.get("site")
    if not (tenant and shard and site):
        raise FetchError("Workday fetch needs board['tenant'], ['shard'], ['site']")
    tenant = validate_board_field(tenant, "tenant")
    shard = validate_board_field(shard, "shard")
    site = validate_board_field(site, "site")
    url = URL_TEMPLATE.format(tenant=tenant, shard=shard, site=site)
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    jobs: list[JobPosting] = []
    offset = 0
    pages = 0
    while True:
        body = json.dumps({
            "appliedFacets": facets or {},
            "limit": PAGE_LIMIT,
            "offset": offset,
            "searchText": search_text,
        }).encode("utf-8")
        raw = http_get(url, headers=headers, data=body, method="POST")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise FetchError(f"invalid JSON from Workday {tenant}/{site}: {exc}") from exc
        total = payload.get("total", 0)
        jobs.extend(parse(payload, board))
        pages += 1
        offset += PAGE_LIMIT
        if max_pages is not None and pages >= max_pages:
            break
        if offset >= min(total, TOTAL_CAP) or not payload.get("jobPostings"):
            break
    return jobs
