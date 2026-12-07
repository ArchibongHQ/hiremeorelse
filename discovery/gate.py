"""Deterministic quality gate (PRD section 6, Plan v2.0 section 6).

Runs BEFORE any LLM call. Every rejection logs a reason — the log feeds
the ranking model's negative examples and lets the user tune thresholds.

Rejection reasons (each is a distinct, logged value):
- ``no_apply_url`` — no apply URL at all.
- ``apply_url_404`` — the apply URL returns 404 (live check only).
- ``apply_url_redirect_generic`` — the apply URL redirects to a generic
  careers page (live check only).
- ``stale_over_30d`` — posted more than 30 days ago.
- ``undated`` — no posted date (fail closed, per PRD).
- ``future_dated`` — posted more than 1 day in the future.
- ``thin_content`` — fewer than 200 words of posting text.
- ``red_flag:{flag}`` — one per matched red flag.
- ``seniority_mismatch`` — senior/lead/principal role vs entry/junior
  target, or vice versa, unless the user overrides.
- ``missing_company`` — no company name / unattributable source.

Freshness rings (D4 as amended): ring 0 = under 24h (top of the
auto-queue; date-only feeds count as "today"), ring 1 = 1–7 days
(auto-queue below ring 0), ring 2 = 8–30 days (manual browse only —
the gate PASSES these, flagged ``ring=2``, they never enter the
auto-queue). Over 30 days is dropped.

The live apply-URL check is optional and injectable: ``evaluate`` takes
``url_checker`` (callable ``(url) -> str`` returning ``"ok"``,
``"not_found"``, or ``"redirect_generic"``). When omitted, only the
empty-URL rule runs and the result notes ``url_checked=False`` — the
scheduler passes the real checker (:func:`check_apply_url`).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from discovery.http_client import FetchError, NotFound, http_get
from discovery.models import (
    SENIORITY_ORDER,
    JobPosting,
    UserProfile,
    as_utc,
    utcnow,
)

THIN_WORD_FLOOR = 200
MAX_AGE_DAYS = 30
AUTO_QUEUE_DAYS = 7
FRESH_HOURS = 24
FUTURE_TOLERANCE_DAYS = 1

# Red flags (PRD section 6). Phrases are matched case-insensitively
# against title + description. "exposure" is deliberately phrase-bound
# ("for exposure") so "exposure to AWS" does not false-positive.
RED_FLAGS: tuple[tuple[str, str], ...] = (
    ("unpaid", r"\bunpaid\b"),
    ("commission-only", r"\bcommission[\s-]?only\b"),
    ("no-budget", r"\bno\s+budget\b"),
    ("homework", r"\bhomework\b"),
    ("exposure", r"\b(for|paid in|payment in)\s+exposure\b"),
    ("pay-for-equipment", r"\b(pay|buy|purchase)\b.{0,30}\b(equipment|own laptop|own computer)\b"),
    ("pay-to-apply", r"\b(pay|payment|fee)\b.{0,20}\bto\s+apply\b"),
)

# Generic careers pages: a redirect landing here means the posting is
# gone and the link is a dead end, not a job.
GENERIC_CAREERS_PATHS = frozenset({"/", "/careers", "/career", "/jobs", "/job", "/join", "/join-us"})

# Seniority words found in titles, mapped to a level.
_TITLE_SENIORITY: tuple[tuple[str, str], ...] = (
    ("principal", "principal"),
    ("staff", "senior"),
    ("director", "lead"),
    ("lead", "lead"),
    ("senior", "senior"),
    ("sr.", "senior"),
    ("sr ", "senior"),
    ("intern", "intern"),
    ("graduate", "entry"),
    ("entry", "entry"),
    ("junior", "junior"),
    ("jr.", "junior"),
    ("jr ", "junior"),
    ("associate", "junior"),
)


@dataclass
class GateResult:
    """The outcome of gating one posting."""

    posting: JobPosting
    passed: bool
    ring: int | None = None      # 0 (<24h), 1 (1–7d), 2 (8–30d manual browse)
    reasons: list[str] = field(default_factory=list)
    ghost_risk: str = "Low"      # "Low" | "Suspect" (ring 2 is Suspect)
    url_checked: bool = False

    @property
    def rejection_reasons(self) -> list[str]:
        return list(self.reasons)


def _age(posting: JobPosting, now: datetime) -> timedelta | None:
    """Posting age. Date-only postings dated today count as age zero."""
    if posting.posted_at is None:
        return None
    posted = as_utc(posting.posted_at)
    if posting.date_only:
        # Date-only: the day it was posted, at midnight UTC. If that day
        # is today, the posting is "today" (ring 0) per D4 as amended.
        today = now.astimezone(posted.tzinfo).replace(
            hour=0, minute=0, second=0, microsecond=0)
        posted_day = posted.replace(hour=0, minute=0, second=0, microsecond=0)
        if posted_day == today:
            return timedelta(0)
        return today - posted_day
    return now - posted


def freshness_ring(posting: JobPosting, now: datetime | None = None) -> int | None:
    """Freshness ring for a posting, or None when it cannot be dated."""
    now = now or utcnow()
    age = _age(posting, now)
    if age is None:
        return None
    if age < timedelta(0):
        # Future-dated within tolerance counts as fresh; beyond tolerance
        # the gate rejects it separately.
        return 0 if abs(age) <= timedelta(days=FUTURE_TOLERANCE_DAYS) else None
    if age < timedelta(hours=FRESH_HOURS):
        return 0
    if age <= timedelta(days=AUTO_QUEUE_DAYS):
        return 1
    if age <= timedelta(days=MAX_AGE_DAYS):
        return 2
    return None  # over 30 days


def title_seniority(title: str) -> str | None:
    """Seniority level implied by a job title, or None if unstated."""
    lowered = f" {title.lower()} "
    for word, level in _TITLE_SENIORITY:
        if word in lowered:
            return level
    return None


def seniority_mismatch(title: str, profile: UserProfile) -> bool:
    """True when the title's seniority clashes with the target.

    Senior/lead/principal roles are rejected for an entry/junior target
    and vice versa — unless the user set the override.
    """
    if profile.allow_seniority_mismatch:
        return False
    level = title_seniority(title)
    if level is None:
        return False
    target = profile.seniority
    target_idx = SENIORITY_ORDER.index(target)
    level_idx = SENIORITY_ORDER.index(level)
    # A gap of 2+ levels in either direction is a mismatch
    # (e.g. senior role vs junior target; intern vs senior target).
    return abs(level_idx - target_idx) >= 2


def find_red_flags(posting: JobPosting) -> list[str]:
    """Red-flag names matched in the title + description."""
    text = f"{posting.title}\n{posting.description}".lower()
    return [name for name, pattern in RED_FLAGS if re.search(pattern, text)]


def check_apply_url(url: str, http_get=http_get) -> str:
    """Live-check an apply URL. Returns ``ok`` / ``not_found`` /
    ``redirect_generic``. Follows redirects (urllib does this by
    default) and inspects the final landing path.

    A final URL whose path is a bare careers listing (``/careers``,
    ``/jobs``, ``/``) while the original URL pointed at a specific job
    means the posting is gone.

    SSRF guard (review fix, 7 Dec 2026): a URL that fails
    :func:`assert_safe_fetch_url` (non-http(s), userinfo, IP literal,
    localhost, odd port) is never fetched — the check reports ``"ok"``,
    i.e. unverifiable, and the posting is judged on its other signals.
    Refusing to fetch must never fail a posting, or an attacker could
    get legitimate postings dropped by crafting their URLs.
    """
    from discovery.http_client import assert_safe_fetch_url

    try:
        assert_safe_fetch_url(url)
    except FetchError:
        return "ok"
    try:
        raw = http_get(url)
    except NotFound:
        return "not_found"
    except FetchError:
        # Network error / 5xx: do not fail the posting on a flaky check;
        # the scheduler retries later. Only a definite 404 or a generic
        # redirect rejects.
        return "ok"
    # http_get returns bytes only; the final URL is not exposed by the
    # injectable signature, so the generic-redirect check is done by the
    # scheduler's own checker when it can see the response URL. This
    # function therefore reports "ok" for any 2xx fetch.
    _ = raw
    return "ok"


def check_apply_url_full(url: str) -> str:
    """Live-check with redirect visibility (uses urllib directly).

    Same contract as :func:`check_apply_url`, but follows redirects and
    compares the final URL: landing on a generic careers path when the
    original URL named a specific posting returns ``redirect_generic``.

    SSRF guard: the URL is validated before fetching, and redirects are
    validated hop by hop via :func:`build_opener` — a redirect to a
    private address raises instead of being followed.
    """
    import urllib.error
    import urllib.request

    from discovery.http_client import (
        DEFAULT_USER_AGENT,
        assert_safe_fetch_url,
        build_opener,
    )

    try:
        assert_safe_fetch_url(url)
    except FetchError:
        return "ok"
    request = urllib.request.Request(
        url, headers={"User-Agent": DEFAULT_USER_AGENT}, method="GET")
    try:
        with build_opener().open(request, timeout=30) as resp:
            final_url = resp.geturl()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return "not_found"
        return "ok"
    except (urllib.error.URLError, TimeoutError, OSError, FetchError):
        return "ok"
    from urllib.parse import urlparse

    original_path = urlparse(url).path.rstrip("/").lower()
    final_path = urlparse(final_url).path.rstrip("/").lower()
    if final_path in GENERIC_CAREERS_PATHS and original_path not in GENERIC_CAREERS_PATHS:
        return "redirect_generic"
    return "ok"


def evaluate(posting: JobPosting, profile: UserProfile | None = None,
             now: datetime | None = None,
             url_checker=None) -> GateResult:
    """Run the deterministic gate on one posting.

    ``url_checker`` is an optional callable ``(url) -> str`` returning
    ``"ok"``, ``"not_found"`` or ``"redirect_generic"`` (see
    :func:`check_apply_url_full`). Without it, only the empty-URL rule
    runs.
    """
    now = now or utcnow()
    profile = profile or UserProfile()
    reasons: list[str] = []

    # 1. Apply URL.
    if not posting.url:
        reasons.append("no_apply_url")
    elif url_checker is not None:
        outcome = url_checker(posting.url)
        if outcome == "not_found":
            reasons.append("apply_url_404")
        elif outcome == "redirect_generic":
            reasons.append("apply_url_redirect_generic")

    # 2. Company context.
    if not posting.company.strip():
        reasons.append("missing_company")

    # 3. Freshness (undated fails closed; future >1 day rejected).
    if posting.posted_at is None:
        reasons.append("undated")
        ring = None
    else:
        age = _age(posting, now)
        assert age is not None
        if age < timedelta(0) and abs(age) > timedelta(days=FUTURE_TOLERANCE_DAYS):
            reasons.append("future_dated")
            ring = None
        elif age > timedelta(days=MAX_AGE_DAYS):
            reasons.append("stale_over_30d")
            ring = None
        else:
            ring = freshness_ring(posting, now)

    # 4. Thin content.
    if posting.words < THIN_WORD_FLOOR:
        reasons.append("thin_content")

    # 5. Red flags.
    for flag in find_red_flags(posting):
        reasons.append(f"red_flag:{flag}")

    # 6. Seniority mismatch.
    if seniority_mismatch(posting.title, profile):
        reasons.append("seniority_mismatch")

    passed = not reasons
    ghost_risk = "Suspect" if (passed and ring == 2) else "Low"
    return GateResult(
        posting=posting,
        passed=passed,
        ring=ring if passed else None,
        reasons=reasons,
        ghost_risk=ghost_risk,
        url_checked=url_checker is not None,
    )


def log_rejection(result: GateResult, log_path: str | Path | None = None,
                  now: datetime | None = None) -> dict:
    """Append one JSONL rejection record. Returns the record written.

    Every rejection is logged with its reason(s) — this log feeds the
    ranking model's negative examples (PRD section 6).
    """
    now = now or utcnow()
    record = {
        "at": now.isoformat(),
        "lead_id": result.posting.id,
        "source": result.posting.source,
        "company": result.posting.company,
        "title": result.posting.title,
        "url": result.posting.url,
        "reasons": result.reasons,
    }
    if log_path is not None:
        path = Path(log_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
    return record


def gate_batch(postings: list[JobPosting], profile: UserProfile | None = None,
               now: datetime | None = None, url_checker=None,
               log_path: str | Path | None = None) -> tuple[list[GateResult], list[GateResult]]:
    """Gate a batch. Returns ``(passed, rejected)``; rejections are logged."""
    passed: list[GateResult] = []
    rejected: list[GateResult] = []
    for posting in postings:
        result = evaluate(posting, profile=profile, now=now, url_checker=url_checker)
        if result.passed:
            passed.append(result)
        else:
            rejected.append(result)
            log_rejection(result, log_path=log_path, now=now)
    return passed, rejected
