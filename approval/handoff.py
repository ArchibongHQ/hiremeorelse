# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 3 Approval Interface + Submission Engine. AGPL-3.0.
"""Graceful handoff (PRD §9, Tier C / Tier B-gate-closed / CAPTCHA).

When automation is not safe, HireMeOrElse hands off cleanly instead
of failing or bypassing anything:

- mark the application "Manual Submission Required",
- open the apply URL in the user's default browser (stdlib
  :mod:`webbrowser` — the user's own browser, with their session),
- pre-download the tailored PDF so it is ready to attach
  (the path is recorded on the handoff record),
- let the user submit, and record the handoff in the tracker.

The browser opener is injectable so tests never open a real browser.
"""

from __future__ import annotations

import shutil
import webbrowser
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .submission import is_allowed_apply_url
from .tracker_updates import mark_manual_submission_required


@dataclass
class HandoffRecord:
    """One recorded handoff."""

    lead_id: str
    apply_url: str
    pdf_path: str  # pre-downloaded tailored PDF, ready to attach
    reason: str
    opened_at: str = ""
    browser_opened: bool = False

    def __post_init__(self) -> None:
        if not self.opened_at:
            self.opened_at = datetime.now(timezone.utc).isoformat()


def pre_download_pdf(pdf_path: str, dest_dir: str | Path) -> str:
    """Copy the tailored PDF to the downloads folder so it is ready
    to attach in the browser. Returns the destination path as a string.

    Raises FileNotFoundError when the source PDF does not exist — a
    handoff without its PDF is recorded as such by the caller, never
    silently pretended.
    """
    source = Path(pdf_path)
    if not source.exists():
        raise FileNotFoundError(f"tailored PDF not found: {pdf_path}")
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / source.name
    shutil.copy2(source, dest)
    return str(dest)


def perform_handoff(
    *,
    lead_id: str,
    apply_url: str,
    reason: str,
    pdf_path: str = "",
    download_dir: str | Path | None = None,
    tracker_row: dict | None = None,
    opener=None,
    today: str | None = None,
) -> HandoffRecord:
    """Perform a graceful handoff for one application.

    - If ``pdf_path`` is given (and ``download_dir`` set), the PDF is
      pre-downloaded and the destination path is recorded.
    - The apply URL is opened in the user's default browser via
      ``opener`` (defaults to :func:`webbrowser.open`; tests pass a
      fake that records the URL).
    - If ``tracker_row`` is given, it is updated to "Manual Submission
      Required" (see :mod:`approval.tracker_updates`).

    Returns the :class:`HandoffRecord`. ``browser_opened`` is False
    when the browser call itself failed — the handoff is still
    recorded, with the URL on it, so the user can open it manually.
    """
    recorded_pdf = pdf_path
    if pdf_path and download_dir is not None:
        recorded_pdf = pre_download_pdf(pdf_path, download_dir)
    # SSRF guard (review fix, 7 Dec 2026): the apply URL comes from a
    # posting, so it is checked with the same ATS allowlist as submission
    # before any browser is asked to open it. A refused URL is still
    # recorded (so the user can open it manually) but never auto-opened.
    allowed, _reason = is_allowed_apply_url(apply_url)
    open_fn = opener or webbrowser.open
    try:
        browser_opened = bool(open_fn(apply_url)) if allowed else False
    except Exception:
        browser_opened = False
    record = HandoffRecord(
        lead_id=lead_id,
        apply_url=apply_url,
        pdf_path=recorded_pdf,
        reason=reason,
        browser_opened=browser_opened,
    )
    if tracker_row is not None:
        mark_manual_submission_required(
            tracker_row, reason=reason, today=today
        )
    return record
