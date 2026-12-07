"""Shared data model for discovered job postings.

Every adapter normalises into :class:`JobPosting`, whatever the source
shape (JSON list, JSON object, XML, RSS). Fields match the contract in
Plan v2.0 section 5 / section 10 ("one adapter per source, documented
contract").
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

# Work modes normalised to these values; anything unrecognised stays "unknown".
WORK_MODES = ("remote", "hybrid", "onsite", "unknown")


def utcnow() -> datetime:
    """Timezone-aware "now" in UTC (all posted_at values are UTC)."""
    return datetime.now(timezone.utc)


def as_utc(value: datetime | None) -> datetime | None:
    """Coerce a datetime to aware UTC; naive values are assumed UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def normalise_work_mode(raw: str | None) -> str:
    """Map a source's free-text work-mode value onto remote/hybrid/onsite.

    Tolerates non-string input: a bool means "is this remote?" (True ->
    remote, False -> unknown) and anything else non-string is unknown —
    feed values are not always strings (Recruitee's ``remote`` is a
    bool), and this must never raise on a real payload.
    """
    if isinstance(raw, bool):
        return "remote" if raw else "unknown"
    if not raw or not isinstance(raw, str):
        return "unknown"
    text = raw.strip().lower()
    if "remote" in text or "work from home" in text or "wfh" in text:
        return "remote"
    if "hybrid" in text:
        return "hybrid"
    if any(word in text for word in ("on-site", "onsite", "on site", "in-office",
                                     "in office", "office")):
        return "onsite"
    return "unknown"


def strip_html(text: str | None) -> str:
    """Best-effort HTML -> plain text (stdlib only, no parser dependency)."""
    if not text:
        return ""
    text = re.sub(r"(?i)<(br|p|div|li|tr|h[1-6])[^>]*>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("&nbsp;", " ").replace("&amp;", "&")
    text = text.replace("&lt;", "<").replace("&gt;", ">")
    text = text.replace("&quot;", '"').replace("&#39;", "'").replace("&apos;", "'")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def word_count(text: str | None) -> int:
    """Word count of a (possibly HTML) description, for the thin-content rule."""
    if not text:
        return 0
    return len(strip_html(text).split())


@dataclass
class JobPosting:
    """One normalised job posting, from any source."""

    id: str                      # source-local id (board + source id)
    title: str
    company: str
    location: str = ""
    work_mode: str = "unknown"   # remote | hybrid | onsite | unknown
    url: str = ""                # apply / posting URL (gate rejects if empty)
    posted_at: datetime | None = None  # None = undated (gate fails closed)
    description: str = ""
    source: str = ""             # e.g. "greenhouse", "lever", "remoteok"
    salary_raw: str = ""         # raw salary string as the source gave it

    # True when the source only gave a calendar date, not a time of day.
    # Per D4 (as amended): date-only feeds count as "today" -> ring 0.
    date_only: bool = False

    def __post_init__(self) -> None:
        self.posted_at = as_utc(self.posted_at)
        if self.work_mode not in WORK_MODES:
            self.work_mode = normalise_work_mode(self.work_mode)

    @property
    def words(self) -> int:
        """Description word count (thin-content rule uses this)."""
        return word_count(self.description)

    @property
    def chars(self) -> int:
        """Description character count (thin-content <140 chars rule)."""
        return len(strip_html(self.description))


# Seniority levels, ordered junior -> senior. Used by the gate
# (seniority mismatch) and the ranking rubric (seniority dimension).
SENIORITY_ORDER = ("intern", "entry", "junior", "mid", "senior", "lead", "principal")

SENIOR_LEVELS = frozenset({"senior", "lead", "principal", "staff", "director"})
JUNIOR_LEVELS = frozenset({"intern", "entry", "junior", "graduate", "associate"})


@dataclass
class UserProfile:
    """The user's job-search profile: the single source of fit.

    Shared by the gate (seniority mismatch) and the ranking rubric.
    All matching is case-insensitive; skills are matched as whole words
    or phrases against the posting text.
    """

    skills: list[str] = field(default_factory=list)
    role_keywords: list[str] = field(default_factory=list)
    seniority: str = "mid"            # intern | entry | junior | mid | senior | lead
    allow_seniority_mismatch: bool = False  # user override for the gate
    locations: list[str] = field(default_factory=list)   # e.g. ["Lagos", "Remote"]
    work_modes: list[str] = field(default_factory=list)  # subset of WORK_MODES
    salary_min: float | None = None   # annual, in salary_currency
    salary_max: float | None = None
    salary_currency: str = "USD"
    # Free-text evidence terms (tools, domains, achievements) that feed
    # the ranking "proof" dimension; defaults to skills + role keywords.
    evidence_terms: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.seniority = self.seniority.strip().lower()
        if self.seniority not in SENIORITY_ORDER:
            self.seniority = "mid"
        self.skills = [s.strip().lower() for s in self.skills if s.strip()]
        self.role_keywords = [k.strip().lower() for k in self.role_keywords if k.strip()]
        self.locations = [loc.strip().lower() for loc in self.locations if loc.strip()]
        self.work_modes = [normalise_work_mode(m) for m in self.work_modes]
        if not self.evidence_terms:
            self.evidence_terms = list(dict.fromkeys(self.skills + self.role_keywords))
