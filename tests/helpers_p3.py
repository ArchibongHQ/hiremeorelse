# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 3. AGPL-3.0.
"""Shared test helpers: fake clock, card/request factories, fake SMTP.

No live browser, no live network, no live SMTP anywhere in this suite.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# The staging dir (parent of tests/) holds the ``approval`` package.
STAGING = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STAGING))
# Sibling phases live in the repo root in the integrated tree.

from approval.approval import (  # noqa: E402
    ApprovalCard,
    FitBreakdown,
    VerificationBadge,
)
from approval.submission import (  # noqa: E402
    SubmissionRequest,
    authorize_submit,
)


class FakeClock:
    """Deterministic clock: wall time (epoch seconds) + monotonic."""

    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.now_seconds = start
        self.monotonic_seconds = 1000.0

    def time(self) -> float:
        return self.now_seconds

    def monotonic(self) -> float:
        return self.monotonic_seconds

    def advance(self, seconds: float) -> None:
        self.now_seconds += seconds
        self.monotonic_seconds += seconds

    def iso(self) -> str:
        from datetime import datetime, timezone

        return datetime.fromtimestamp(
            self.now_seconds, tz=timezone.utc
        ).isoformat()


def verified_badge() -> VerificationBadge:
    return VerificationBadge(passed=True, text="PDF verified for ATS text extraction")


def make_fit(total: float = 82.0) -> FitBreakdown:
    return FitBreakdown(
        total=total,
        band="strong",
        dimensions={
            "role": 12.0, "stack": 16.0, "proof": 14.0,
            "seniority": 20.0, "logistics": 9.0, "semantic": 11.0,
        },
        matched_skills=["python", "react"],
        missing_skills=["go"],
    )


def make_card(
    card_id: str = "lead-001",
    *,
    source: str = "greenhouse",
    source_url: str = "https://boards.greenhouse.io/acme/jobs/123",
    verification: VerificationBadge | None = None,
    fit: FitBreakdown | None = None,
) -> ApprovalCard:
    return ApprovalCard(
        card_id=card_id,
        company="Acme Corp",
        title="Software Engineer",
        location="Lagos, Nigeria",
        work_mode="remote",
        source=source,
        source_url=source_url,
        date_posted="2026-12-06",
        fit=fit if fit is not None else make_fit(),
        diff={
            "added": [], "removed": [], "moved": [], "modified": [],
            "summary_before": "Engineer", "summary_after": "Engineer (Acme)",
            "summary_changed": True, "keyword_coverage_pct": 88.0,
            "counts": {"added": 0, "removed": 0, "moved": 0, "modified": 0},
        },
        cover_letter_preview="Dear Acme hiring team, ...",
        resume_latex="\\documentclass{article} resume",
        cover_letter_latex="\\documentclass{article} letter",
        verification=verification if verification is not None else verified_badge(),
        cost_usd=0.046,
    )


def make_approved_card(card_id: str = "lead-001", **kwargs) -> ApprovalCard:
    card = make_card(card_id, **kwargs)
    card.approve()
    return card


def make_auth(card: ApprovalCard):
    """Mint an L1 token for an approved card (double opt-in done)."""
    return authorize_submit(card, user_confirmed=True)


def make_request(
    lead_id: str = "lead-001",
    *,
    source: str = "greenhouse",
    apply_url: str = "https://boards.greenhouse.io/acme/jobs/123",
    resume_pdf_path: str = "",
) -> SubmissionRequest:
    return SubmissionRequest(
        lead_id=lead_id,
        apply_url=apply_url,
        source=source,
        resume_pdf_path=resume_pdf_path,
        fields={"#first_name": "Peter", "#email": "peter@example.com"},
    )


class FakeSmtp:
    """Records SMTP sends; never touches the network."""

    def __init__(self) -> None:
        self.sent: list[dict] = []

    def __call__(self, host, port, sender, recipient, message_bytes):
        self.sent.append(
            {
                "host": host,
                "port": port,
                "sender": sender,
                "recipient": recipient,
                "message_bytes": message_bytes,
            }
        )


class FakeOpener:
    """Records webbrowser.open calls; never opens a browser."""

    def __init__(self) -> None:
        self.opened: list[str] = []

    def __call__(self, url: str) -> bool:
        self.opened.append(url)
        return True
