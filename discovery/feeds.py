"""Tier B feeds: RSS/Atom + Hacker News "Who is Hiring".

Sources (Plan v2.0 section 5, PRD section 5):
- RSS/Atom feeds from company blogs, niche boards, and Google Alerts.
  These are the user's own feeds / public syndication endpoints, parsed
  with stdlib ``xml.etree`` only.
- Hacker News "Who is Hiring" monthly thread, via the public Algolia
  search API (``hn.algolia.com``) — no scraping of news.ycombinator.com
  HTML. The thread is an "Ask HN" story; each top-level comment is one
  hiring post, conventionally formatted as
  ``Company | Role | Location | ...``.

Contract (matches the Tier A adapters):
    fetch_rss(url, http_get=None) -> list[JobPosting]
    parse_rss(payload, source) -> list[JobPosting]      (pure, no network)
    fetch_hn_latest(http_get=None) -> list[JobPosting]
    parse_hn_thread(payload) -> list[JobPosting]        (pure, no network)

Dates: RSS ``pubDate`` (RFC 2822) and Atom ``updated``/``published``
(ISO 8601) are parsed; a date-only value sets ``date_only=True`` so the
gate counts it as "today" under D4 (as amended). HN comments carry
``created_at_i`` (epoch seconds).
"""

from __future__ import annotations

import json
import re
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from discovery.http_client import FetchError, http_get
from discovery.models import JobPosting, normalise_work_mode, strip_html

HN_SEARCH_URL = (
    "https://hn.algolia.com/api/v1/search"
    "?query=Who%20is%20hiring&tags=story&hitsPerPage=5"
)
HN_ITEM_URL = "https://hn.algolia.com/api/v1/items/{item_id}"

# HN "Who is hiring" comments conventionally start with pipe-separated
# fields: Company | Role | Location | ... — the first field is the
# company, the second the role. Anything else is treated as free text.
_HN_PIPE_RE = re.compile(r"^\s*([^|\n]+?)\s*\|\s*([^|\n]+?)\s*(?:\||$)")


def _parse_date(raw: str | None) -> tuple[datetime | None, bool]:
    """Parse an RSS/Atom date string. Returns (posted_at, date_only)."""
    if not raw:
        return None, False
    raw = raw.strip()
    # RFC 2822 (RSS pubDate).
    try:
        parsed = parsedate_to_datetime(raw)
        if parsed is not None:
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc), False
    except (TypeError, ValueError, OverflowError):
        pass
    # ISO 8601 (Atom updated/published); date-only has no "T".
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None, False
    date_only = "T" not in raw
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc), date_only


def _find_text(element: ET.Element, tag: str) -> str:
    """Find a child by local tag name (namespace-agnostic) and return text."""
    for child in element:
        local = child.tag.rsplit("}", 1)[-1]
        if local == tag:
            return (child.text or "").strip()
    return ""


def _find_link(element: ET.Element) -> str:
    """Best link for an RSS <item> or Atom <entry>."""
    for child in element:
        local = child.tag.rsplit("}", 1)[-1]
        if local == "link":
            href = (child.get("href") or "").strip()
            if href:
                return href
            return (child.text or "").strip()
    return ""


def parse_rss(payload: str, source: str) -> list[JobPosting]:
    """Pure parser: RSS 2.0 or Atom feed XML -> JobPostings.

    ``source`` is the feed's registered name, e.g. ``"remoteok"`` or
    ``"weworkremotely"``. Items without a title are skipped; items
    without a link keep an empty URL and the gate rejects them.
    """
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as exc:
        raise FetchError(f"invalid XML feed for {source}: {exc}") from exc
    jobs: list[JobPosting] = []
    # RSS: channel/item. Atom: feed/entry. Both are direct children.
    items = list(root.iter("item")) or list(root.iter("entry"))
    # Namespace-aware fallback for Atom feeds with a default namespace.
    if not items:
        for element in root.iter():
            if element.tag.rsplit("}", 1)[-1] in ("item", "entry"):
                items.append(element)
    for item in items:
        title = _find_text(item, "title")
        if not title:
            continue
        description = (
            _find_text(item, "description")
            or _find_text(item, "summary")
            or _find_text(item, "content")
        )
        posted_at, date_only = _parse_date(
            _find_text(item, "pubDate")
            or _find_text(item, "published")
            or _find_text(item, "updated")
            or _find_text(item, "date")
        )
        link = _find_link(item)
        guid = _find_text(item, "guid") or _find_text(item, "id") or link or title
        jobs.append(JobPosting(
            id=f"{source}:{guid}",
            title=title,
            company=_find_text(item, "author") or "",
            location="",
            work_mode="unknown",
            url=link,
            posted_at=posted_at,
            description=strip_html(description),
            source=source,
            salary_raw="",
            date_only=date_only,
        ))
    return jobs


def fetch_rss(url: str, source: str, http_get=http_get) -> list[JobPosting]:
    """Fetch one RSS/Atom feed URL and parse it."""
    raw = http_get(url)
    return parse_rss(raw.decode("utf-8", errors="replace"), source)


def _hn_comment_to_posting(comment: dict, thread_id: int) -> JobPosting | None:
    """One HN thread comment -> a JobPosting, or None if unusable."""
    text_html = comment.get("text") or ""
    text = strip_html(text_html)
    if not text:
        return None
    created = comment.get("created_at_i")
    posted_at = None
    if created:
        try:
            posted_at = datetime.fromtimestamp(int(created), tz=timezone.utc)
        except (TypeError, ValueError, OverflowError):
            posted_at = None
    company = ""
    title = ""
    location = ""
    match = _HN_PIPE_RE.match(text)
    first_line = text.split("\n", 1)[0].strip()
    if match:
        company = match.group(1).strip()
        title = match.group(2).strip()
        # Third pipe field, when present, is usually the location.
        rest = text.split("|")
        if len(rest) >= 3:
            location = rest[2].split("\n", 1)[0].strip()
    else:
        # No pipe format: use the first line as the title; the company
        # stays empty and the gate rejects it for missing company context.
        title = first_line[:200]
    comment_id = comment.get("id")
    return JobPosting(
        id=f"hn:{thread_id}:{comment_id}",
        title=title,
        company=company,
        location=location,
        work_mode=normalise_work_mode(location),
        url=f"https://news.ycombinator.com/item?id={comment_id}",
        posted_at=posted_at,
        description=text,
        source="hackernews",
        salary_raw="",
    )


def parse_hn_thread(payload: dict) -> list[JobPosting]:
    """Pure parser: one Algolia "Who is hiring" item tree -> JobPostings.

    ``payload`` is the ``/api/v1/items/{id}`` response: the story plus
    its ``children`` (top-level comments). Nested replies are ignored —
    only top-level comments are hiring posts.
    """
    thread_id = payload.get("id")
    jobs: list[JobPosting] = []
    for comment in payload.get("children", []) or []:
        posting = _hn_comment_to_posting(comment, thread_id)
        if posting is not None:
            jobs.append(posting)
    return jobs


def _latest_hiring_thread_id(search_payload: dict) -> int | None:
    """Pick the newest "Who is hiring" story from an Algolia search."""
    best = None
    for hit in search_payload.get("hits", []) or []:
        title = (hit.get("title") or "").lower()
        if "who is hiring" not in title:
            continue
        created = hit.get("created_at_i") or 0
        if best is None or created > best[0]:
            best = (created, hit.get("objectID"))
    if best is None or best[1] is None:
        return None
    try:
        return int(best[1])
    except (TypeError, ValueError):
        return None


def fetch_hn_latest(http_get=http_get) -> list[JobPosting]:
    """Fetch the newest "Who is hiring" thread and parse its comments."""
    raw = http_get(HN_SEARCH_URL)
    try:
        search_payload = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise FetchError(f"invalid JSON from HN search: {exc}") from exc
    thread_id = _latest_hiring_thread_id(search_payload)
    if thread_id is None:
        raise FetchError("no 'Who is hiring' thread found on Hacker News")
    raw = http_get(HN_ITEM_URL.format(item_id=thread_id))
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise FetchError(f"invalid JSON from HN thread {thread_id}: {exc}") from exc
    return parse_hn_thread(payload)


def build_feed_url(base: str, params: dict | None = None) -> str:
    """Append query params to a feed URL (helper for keyed feeds)."""
    if not params:
        return base
    query = urllib.parse.urlencode(params)
    separator = "&" if "?" in base else "?"
    return f"{base}{separator}{query}"
