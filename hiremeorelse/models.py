"""Data models (Plan v2.0 §8, §10).

Plain dataclasses only — no ORM, no extra dependency (reuse ladder:
stdlib first). The SQLite schema lives in db.py; these dataclasses are
the in-memory shape of the same rows.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Controlled application status vocabulary (Plan §8 tracker Status column).
STATUSES = (
    "Discovered",
    "Gate Passed",
    "Ranked",
    "Tailoring",
    "Awaiting Approval",
    "Approved",
    "Submitted",
    "Interview",
    "Rejected",
    "Offer",
    "Withdrawn",
    "Manual Submission Required",
)

GHOST_RISK_VALUES = ("Low", "Suspect")


@dataclass
class Profile:
    """The user's master resume: the only source of facts (Plan §1.2).

    The master is immutable; every tailored variant is a diff against it.
    No claim may appear in a tailored document unless traceable here.
    """

    id: int = 0
    full_name: str = ""
    email: str = ""
    phone: str = ""
    linkedin_url: str = ""
    master_resume_text: str = ""
    voice_sample: str = ""  # user's own phrasing; overrides humanizer patterns


@dataclass
class Lead:
    """A discovered role, before or after the quality gate."""

    id: str = ""  # dedup key: MD5 (first 16 hex) of canonical apply URL
    title: str = ""
    company: str = ""
    location: str = ""
    work_mode: str = ""  # onsite / hybrid / remote
    source: str = ""
    apply_url: str = ""
    date_posted: str = ""  # ISO date
    date_found: str = ""  # ISO date, auto
    fit_score: float | None = None
    gate_passed: bool | None = None  # None = not yet gated
    gate_reason: str = ""


@dataclass
class Application:
    """One tailored application for one lead."""

    id: int = 0
    lead_id: str = ""
    status: str = "Discovered"
    tailored_resume_path: str = ""
    tailored_resume_latex_path: str = ""
    cover_letter_path: str = ""
    cost_usd: float = 0.0
    date_applied: str = ""  # ISO date, auto on submit
    follow_up_date: str = ""  # auto +7 days from date applied

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError(f"unknown application status: {self.status!r}")


@dataclass
class Approval:
    """An approval-gate decision. Nothing is submitted without one (D6 L1)."""

    id: int = 0
    application_id: int = 0
    decision: str = "pending"  # pending / approved / rejected
    reason: str = ""
    decided_at: str = ""

    def __post_init__(self) -> None:
        if self.decision not in ("pending", "approved", "rejected"):
            raise ValueError(f"unknown approval decision: {self.decision!r}")


@dataclass
class HeartbeatLog:
    """One digest heartbeat send (D11: 1-5 digests/day, ~zero token cost)."""

    id: int = 0
    sent_at: str = ""
    kind: str = "digest"
    new_high_fit_roles: int = 0
    pending_approvals: int = 0
    quiet_follow_ups: int = 0


@dataclass
class CostRecord:
    """One LLM call's cost, for the per-app cost display and budget cap."""

    id: int = 0
    created_at: str = ""
    provider: str = ""
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    purpose: str = ""  # e.g. jd-analysis, tailoring, cover-letter, review


@dataclass
class TrackerRow:
    """One row of the 20-column tracker (Plan §8).

    The 20 columns (see db.TRACKER_COLUMNS) cover every §8 item: the
    fit breakdown, gate/rejection reason, ghost-job risk and priority/flag
    share the ``assessment_json`` column; the tailored resume (PDF +
    LaTeX links) and cover-letter link share ``materials_json``; the
    connections / contact / referral items share ``contacts_json``.
    ``resume_via_form`` records whether the application went in through
    an online form rather than a résumé upload (the Notion template's
    "Résumé Form?" column) — distinct from ``materials_json``, which says
    what was attached, not how it was submitted.
    ``next_action`` is auto-suggested, not stored — see tracker.py.
    """

    job_id: str = ""
    position_title: str = ""
    company: str = ""
    industry: str = ""
    role_family: str = ""
    location_work_mode: str = ""
    source: str = ""
    apply_url: str = ""
    date_posted: str = ""
    date_found: str = ""
    date_applied: str = ""
    follow_up_date: str = ""
    last_update: str = ""
    assessment_json: str = "{}"
    salary_normalised: str = ""
    materials_json: str = "{}"
    contacts_json: str = "{}"
    status: str = "Discovered"
    resume_via_form: bool = False
    notes: str = ""

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError(f"unknown tracker status: {self.status!r}")
