"""Personio adapter (Tier A, XML).

Endpoint (live-probed 200, 7 Dec 2026, deskbird):
    GET https://{company}.jobs.personio.de/xml?language=en
    (also {company}.jobs.personio.com)

Shape: XML ``<workzag-jobs><position>…``. The list carries no description,
no pay and no posted date (per measured comparisons) — postings arrive
undated, so the gate fails them closed unless a detail fetch supplies a
date. Very common in DE/AT.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from discovery.http_client import FetchError, http_get, validate_board_field
from discovery.models import JobPosting, normalise_work_mode

SOURCE = "personio"
BASE_URL = "https://{slug}.jobs.personio.de/xml?language=en"


def _text(element, tag: str) -> str:
    child = element.find(tag)
    return (child.text or "").strip() if child is not None else ""


def parse(payload: str, board: dict) -> list[JobPosting]:
    """Pure parser: Personio XML -> JobPostings (undated, no description)."""
    slug = board.get("slug", "")
    company = board.get("company", slug)
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as exc:
        raise FetchError(f"invalid XML from Personio {slug}: {exc}") from exc
    jobs = []
    for position in root.iter("position"):
        office = _text(position, "office")
        jobs.append(JobPosting(
            id=f"personio:{_text(position, 'id')}",
            title=_text(position, "name"),
            company=company,
            location=office,
            work_mode=normalise_work_mode(office),
            url=_text(position, "jobUrl"),
            posted_at=None,  # Personio list XML carries no posted date
            description=_text(position, "jobDescriptions/jobDescription"),
            source=SOURCE,
            salary_raw="",
        ))
    return jobs


def fetch(board: dict, http_get=http_get) -> list[JobPosting]:
    """Fetch one Personio board. ``board``: {"slug": ..., "company": ...}."""
    slug = board.get("slug")
    if not slug:
        raise FetchError("Personio fetch needs board['slug']")
    slug = validate_board_field(slug, 'slug')
    raw = http_get(BASE_URL.format(slug=slug))
    return parse(raw.decode("utf-8", errors="replace"), board)
