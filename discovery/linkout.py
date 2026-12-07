"""Tier D guard + manual link-outs (PRD section 5, Plan v2.0 section 5).

Tier D sources are NEVER crawled, scraped, or fetched by any adapter:
LinkedIn, Indeed, Glassdoor, ZipRecruiter, Monster, Dice, Otta,
iCIMS/Taleo. LinkedIn's User Agreement section 8.2 (eff. 3 Nov 2025)
bans scraping/bots; the Indeed Publisher API is closed to new partners
since 2024. The only lawful coverage is a manual deep link the user
opens in their own browser, or JSearch (see :mod:`discovery.jsearch`).

The same treatment applies to the Nigerian boards, per
``NIGERIA-PROBE.md`` (probe 7 Dec 2026, needs live re-verification
before any build decision changes):
- Jobberman — do NOT crawl (ToS Apr 2025 cl. 22 bans scraping).
- HotNigerianJobs — Tier D for direct crawl (ToS cl. 24 bans scraping).
- MyJobMag — link-out + JSearch now; NO scraping pilot (no explicit
  risk acceptance on file).
- HiringCafe — manual link-out only (Terms 27 Oct 2026: personal use
  only, no republishing; robots.txt disallows ``?searchState=`` and
  ``?page=``; homepage + jobs page both 403 Cloudflare from this VM).

Any attempt to register a Tier D (or Nigeria-board) adapter with the
registry raises :class:`TierDGuardError`.
"""

from __future__ import annotations

import urllib.parse
from dataclasses import dataclass

# Sources that must never be crawled. The value is the human-readable
# reason shown to the user when a crawl is attempted.
TIER_D_SOURCES: dict[str, str] = {
    "linkedin": "LinkedIn User Agreement §8.2 bans scraping/bots — link-out only.",
    "indeed": "Indeed Publisher API closed to new partners since 2024 — link-out only.",
    "glassdoor": "No public job API; scraping is ToS-prohibited — link-out only.",
    "ziprecruiter": "ZipSearch API deprecated 31 Mar 2025 — link-out only.",
    "monster": "No public job API — link-out only.",
    "dice": "No public job API — link-out only.",
    "otta": "No public job API — link-out only.",
    "icims": "iCIMS/Taleo: customer-gated ATS, no public feed — link-out only.",
    "taleo": "iCIMS/Taleo: customer-gated ATS, no public feed — link-out only.",
    "jobberman": "Jobberman ToS (Apr 2025) cl. 22 bans scraping — link-out only.",
    "hotnigerianjobs": "HotNigerianJobs ToS cl. 24 bans scraping — link-out only.",
    "myjobmag": "MyJobMag: no seeker API/RSS; no scraping pilot accepted — link-out only.",
    "hiringcafe": "HiringCafe Terms (27 Oct 2026): personal use only, no republishing — link-out only.",
}

# Deep-link search templates. ``{q}`` is the URL-encoded query,
# ``{loc}`` the URL-encoded location. LinkedIn's ``f_TPR=r86400``
# (past 24h) is a real parameter — deep-link only, never a crawl
# parameter (PRD section 5).
_LINK_TEMPLATES: dict[str, str] = {
    "linkedin": "https://www.linkedin.com/jobs/search/?keywords={q}&location={loc}&f_TPR=r86400",
    "indeed": "https://www.indeed.com/jobs?q={q}&l={loc}&fromage=1",
    "glassdoor": "https://www.glassdoor.com/Job/jobs.htm?sc.keyword={q}&locT=C&locId=&jobType=&fromAge=1",
    "ziprecruiter": "https://www.ziprecruiter.com/jobs-search?search={q}&location={loc}",
    "monster": "https://www.monster.com/jobs/search?q={q}&where={loc}",
    "dice": "https://www.dice.com/jobs?q={q}&location={loc}&filters.postedDate=ONE",
    "otta": "https://app.otta.com/jobs?search={q}",
    "icims": "https://www.icims.com/jobs?search={q}",
    "taleo": "https://www.oracle.com/human-capital-management/talent-acquisition/",
    "jobberman": "https://www.jobberman.com/jobs?query={q}",
    "hotnigerianjobs": "https://www.hotnigerianjobs.com/?s={q}",
    "myjobmag": "https://www.myjobmag.com/jobs?field={q}",
    "hiringcafe": "https://hiring.cafe/jobs?search={q}",
}

# Nigerian boards: link-out + JSearch coverage only. The ``jsearch``
# flag records that JSearch (which indexes these boards via Google for
# Jobs) is the lawful coverage route; ``crawl`` is always False.
NIGERIA_BOARDS: dict[str, dict] = {
    "jobberman": {
        "label": "Jobberman",
        "home": "https://www.jobberman.com",
        "crawl": False,
        "jsearch": True,
        "note": "ToS Apr 2025 cl. 22 bans scraping; Cloudflare in front.",
    },
    "hotnigerianjobs": {
        "label": "Hot Nigerian Jobs",
        "home": "https://www.hotnigerianjobs.com",
        "crawl": False,
        "jsearch": True,
        "note": "ToS cl. 24 bans scraping; Techmap RapidAPI feed is the paid route.",
    },
    "myjobmag": {
        "label": "MyJobMag",
        "home": "https://www.myjobmag.com",
        "crawl": False,
        "jsearch": True,
        "note": "Least hostile of the three, but no scraping pilot without explicit risk acceptance.",
    },
}


class TierDGuardError(Exception):
    """Raised when code tries to crawl a Tier D / link-out-only source."""


@dataclass(frozen=True)
class LinkOut:
    """A manual deep link: the user opens it in their own browser.

    No fetch is ever performed against this URL by HireMeOrElse.
    """

    source: str          # e.g. "linkedin"
    url: str             # deep link with the user's query pre-filled
    label: str           # human-readable, e.g. "LinkedIn — past 24h"
    kind: str = "manual" # always "manual" for Tier D
    note: str = ""       # why this is a link-out, not a crawl


def is_tier_d(source: str) -> bool:
    """True when ``source`` must never be crawled."""
    return source.strip().lower() in TIER_D_SOURCES


def guard(source: str) -> None:
    """Raise :class:`TierDGuardError` for any Tier D source.

    Call this at the top of any fetch path that takes a source name.
    """
    key = source.strip().lower()
    if key in TIER_D_SOURCES:
        raise TierDGuardError(
            f"{source}: {TIER_D_SOURCES[key]} "
            "Use linkout() for a manual deep link or jsearch for coverage."
        )


def linkout(source: str, query: str = "", location: str = "") -> LinkOut:
    """Build a manual deep link for a Tier D / link-out-only source.

    ``query`` and ``location`` are the user's own search terms, already
    URL-encoded here — no request is made.
    """
    key = source.strip().lower()
    if key not in _LINK_TEMPLATES:
        raise ValueError(f"no link-out template for source {source!r}")
    url = _LINK_TEMPLATES[key].format(
        q=urllib.parse.quote_plus(query),
        loc=urllib.parse.quote_plus(location),
    )
    labels = {
        "linkedin": "LinkedIn — past 24h (deep link, manual only)",
        "indeed": "Indeed — past 24h (deep link, manual only)",
        "glassdoor": "Glassdoor — past 24h (deep link, manual only)",
    }
    note = TIER_D_SOURCES.get(key, "")
    if key in NIGERIA_BOARDS:
        note = NIGERIA_BOARDS[key]["note"] + " Coverage via JSearch."
    return LinkOut(
        source=key,
        url=url,
        label=labels.get(key, f"{key.title()} (deep link, manual only)"),
        note=note,
    )


def nigeria_linkouts(query: str = "") -> list[LinkOut]:
    """Manual deep links for all three Nigerian boards (link-out only)."""
    return [linkout(name, query=query) for name in NIGERIA_BOARDS]
