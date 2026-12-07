"""JSearch via RapidAPI — the ONLY route to LinkedIn/Indeed/Glassdoor
listings (PRD section 5, Plan v2.0 section 5, D5).

JSearch wraps Google for Jobs, so the listings it returns are labelled
by publisher (``job_publisher``) — LinkedIn, Indeed, Glassdoor and the
rest are identified, never scraped. This module never touches those
sites directly; that is what :mod:`discovery.linkout` guards.

Key handling (standing rule: no secrets in files, chat, or code):
- The RapidAPI key comes from the environment only:
  ``JSEARCH_API_KEY`` (preferred) or ``RAPIDAPI_KEY`` (fallback).
- It is passed in the request header at call time and never written to
  disk, logs, or the response cache. Cache files contain only the
  (public) job payloads.
- No key -> :class:`MissingApiKey` before any request is made.

Free tier: 200 requests/month. This module enforces that budget
locally (a per-month counter file in the state directory) and caches
responses on disk (default TTL 6h, matching the discovery cadence), so
a repeated query inside the TTL costs zero requests.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from discovery.http_client import FetchError, http_get
from discovery.models import JobPosting, normalise_work_mode, utcnow
from hiremeorelse.atomic import atomic_write_json

BASE_URL = "https://jsearch.p.rapidapi.com/search"
HOST = "jsearch.p.rapidapi.com"
ENV_VARS = ("JSEARCH_API_KEY", "RAPIDAPI_KEY")
FREE_MONTHLY_REQUESTS = 200
DEFAULT_CACHE_TTL_SECONDS = 6 * 3600  # discovery cadence

# RapidAPI error shape: {"message": "..."} on 403/429.
MONTH = "%Y-%m"


class MissingApiKey(Exception):
    """No JSearch/RapidAPI key in the environment."""


class JSearchBudgetExhausted(Exception):
    """The local free-tier budget (200 requests/month) is used up."""


class JSearchError(FetchError):
    """JSearch returned an error payload or an unexpected shape."""


def _read_api_key() -> str:
    for name in ENV_VARS:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    raise MissingApiKey(
        "JSearch needs a RapidAPI key in the environment: set JSEARCH_API_KEY "
        "(or RAPIDAPI_KEY). The key is never stored by HireMeOrElse."
    )


def _parse_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def _publisher_source(publisher: str | None) -> str:
    """Label the listing by its publisher: ``jsearch:linkedin`` etc."""
    name = (publisher or "unknown").strip().lower().replace(" ", "")
    return f"jsearch:{name}"


def parse(payload: dict) -> list[JobPosting]:
    """Pure parser: JSearch ``{"data": [...]}`` -> JobPostings.

    Each posting is labelled by publisher in ``source`` (e.g.
    ``jsearch:linkedin``). ``job_posted_at_datetime_utc`` is the post
    date; JSearch also returns ``job_posted_at_timestamp``.
    """
    jobs: list[JobPosting] = []
    if not isinstance(payload, dict):
        raise FetchError("unexpected JSearch payload: not an object")
    items = payload.get("data", []) or []
    if not isinstance(items, list):
        raise FetchError("unexpected JSearch payload: 'data' is not a list")
    for item in items:
        if not isinstance(item, dict):
            continue
        posted_at = _parse_date(item.get("job_posted_at_datetime_utc"))
        if posted_at is None and item.get("job_posted_at_timestamp"):
            try:
                posted_at = datetime.fromtimestamp(
                    int(item["job_posted_at_timestamp"]), tz=timezone.utc
                )
            except (TypeError, ValueError, OverflowError):
                posted_at = None
        description = item.get("job_description", "") or ""
        salary_parts = []
        for key in ("job_min_salary", "job_max_salary"):
            if item.get(key) is not None:
                salary_parts.append(str(item[key]))
        salary = " - ".join(salary_parts)
        if item.get("job_salary_currency"):
            salary = f"{salary} {item['job_salary_currency']}".strip()
        jobs.append(JobPosting(
            id=f"jsearch:{item.get('job_id', '')}",
            title=item.get("job_title", ""),
            company=item.get("employer_name", ""),
            location=item.get("job_location", "") or "",
            work_mode=normalise_work_mode(
                (item.get("job_is_remote") and "remote")
                or item.get("job_location", "")
            ),
            url=item.get("job_apply_link", "") or "",
            posted_at=posted_at,
            description=description,
            source=_publisher_source(item.get("job_publisher")),
            salary_raw=salary,
        ))
    return jobs


class JSearchClient:
    """Rate-limited, cached JSearch client. Key from env only."""

    def __init__(self, api_key: str | None = None, http_get=http_get,
                 state_dir: str | Path | None = None,
                 monthly_budget: int = FREE_MONTHLY_REQUESTS,
                 cache_ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
                 now: datetime | None = None):
        self._api_key = api_key  # only ever from the caller/env, never persisted
        self._http_get = http_get
        self._budget = monthly_budget
        self._ttl = cache_ttl_seconds
        self._now = now
        root = Path(state_dir) if state_dir else (
            Path(os.environ.get("HIREMEORELSE_DATA_DIR", "~/.hiremeorelse")).expanduser()
        )
        self._cache_dir = root / "jsearch_cache"
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._usage_path = root / "jsearch_usage.json"

    # -- key / budget -------------------------------------------------
    @property
    def api_key(self) -> str:
        """Resolve the key at call time (env first, constructor second)."""
        if self._api_key:
            return self._api_key
        return _read_api_key()

    def _month_key(self) -> str:
        now = self._now or utcnow()
        return now.strftime(MONTH)

    def _usage(self) -> dict:
        try:
            data = json.loads(self._usage_path.read_text())
        except (OSError, json.JSONDecodeError):
            data = {}
        return data if isinstance(data, dict) else {}

    def requests_used_this_month(self) -> int:
        """Requests already spent in the current calendar month."""
        return int(self._usage().get(self._month_key(), 0))

    def requests_remaining(self) -> int:
        return max(0, self._budget - self.requests_used_this_month())

    def _record_request(self) -> None:
        usage = self._usage()
        key = self._month_key()
        usage[key] = int(usage.get(key, 0)) + 1
        # Keep only the current month's counter; old months are history.
        usage = {key: usage[key]}
        atomic_write_json(self._usage_path, usage)

    # -- cache ----------------------------------------------------------
    def _cache_path(self, params: dict) -> Path:
        digest = hashlib.md5(
            json.dumps(params, sort_keys=True).encode("utf-8")
        ).hexdigest()
        return self._cache_dir / f"{digest}.json"

    def _cache_read(self, params: dict) -> dict | None:
        path = self._cache_path(params)
        try:
            payload = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            return None
        cached_at = payload.get("_cached_at", 0)
        if time.time() - cached_at > self._ttl:
            return None
        return payload.get("data")

    def _cache_write(self, params: dict, data: dict) -> None:
        path = self._cache_path(params)
        # The cache holds only public job payloads — never the API key.
        atomic_write_json(path, {"_cached_at": time.time(), "data": data})

    # -- search ---------------------------------------------------------
    def search(self, query: str, location: str | None = None,
               page: int = 1, num_pages: int = 1,
               date_posted: str = "all",
               employment_types: str | None = None) -> list[JobPosting]:
        """Search JSearch. ``date_posted``: all|today|3days|week|month.

        Results are cached (6h TTL) and the monthly free-tier budget is
        enforced before any live request.
        """
        params: dict = {
            "query": query,
            "page": str(page),
            "num_pages": str(num_pages),
            "date_posted": date_posted,
        }
        if location:
            params["location"] = location
        if employment_types:
            params["employment_types"] = employment_types
        cached = self._cache_read(params)
        if cached is not None:
            return parse(cached)
        if self.requests_remaining() <= 0:
            raise JSearchBudgetExhausted(
                f"JSearch free-tier budget ({self._budget}/month) is used up; "
                "wait for the next month or raise the budget with a paid plan."
            )
        key = self.api_key  # raises MissingApiKey before any request
        query_string = "&".join(
            f"{k}={_urlencode(v)}" for k, v in sorted(params.items())
        )
        url = f"{BASE_URL}?{query_string}"
        headers = {
            "X-RapidAPI-Key": key,
            "X-RapidAPI-Host": HOST,
        }
        raw = self._http_get(url, headers=headers)
        self._record_request()
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise JSearchError(f"invalid JSON from JSearch: {exc}") from exc
        if not isinstance(payload, dict):
            raise JSearchError("unexpected JSearch payload: not an object")
        if payload.get("status") not in ("OK", None):
            raise JSearchError(f"JSearch error: {payload.get('message', payload)}")
        self._cache_write(params, payload)
        return parse(payload)

    def search_nigeria(self, query: str, **kwargs) -> list[JobPosting]:
        """Nigeria coverage: JSearch indexes Jobberman / HotNigerianJobs /
        MyJobMag via Google for Jobs, so this is the lawful route to
        their listings (see linkout.NIGERIA_BOARDS)."""
        return self.search(query, location="Nigeria", **kwargs)


def _urlencode(value: str) -> str:
    import urllib.parse
    return urllib.parse.quote_plus(value)
