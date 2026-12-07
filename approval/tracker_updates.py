# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 3 Approval Interface + Submission Engine. AGPL-3.0.
"""Tracker updates (PRD §10; Plan §8).

Wires submission outcomes into the 19-column tracker (P0
``hiremeorelse.tracker`` / ``hiremeorelse.db``). Rules:

- Status transitions go ONLY through the controlled vocabulary —
  never an invented status value. The vocabulary is the PRD §10 list,
  identical to P0 ``models.STATUSES`` (tests assert the two match).
- ``Date Applied`` is auto-set on submit; ``Follow-up date`` is auto
  +7 days from it (same rule as P0 ``tracker.follow_up_date`` — tests
  assert the two agree); ``Last update`` is auto-set on every change.
- Gate/rejection reason and ghost-job risk live in the
  ``assessment_json`` column (P0's mapping); ``Next action`` is
  auto-suggested, never stored (P0 ``tracker.suggest_next_action``).

Rows are plain dicts keyed by the 19 tracker column names, so this
works on SQLite rows, CSV rows, or a ``TrackerRow`` converted with
``dataclasses.asdict()``. The module is self-contained (it does not
import P0) and the tests verify it agrees with P0's helpers.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

# Controlled status vocabulary (PRD §10) — identical to P0 models.STATUSES.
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

FOLLOW_UP_DELAY_DAYS = 7

# Allowed transitions: the forward pipeline plus the exits the PRD
# names (reject/withdraw from the approval and submitted states;
# manual-submission-required back to submitted once the user submits).
# Terminal states (Rejected, Offer, Withdrawn) have no outgoing edges.
ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "Discovered": ("Gate Passed", "Withdrawn"),
    "Gate Passed": ("Ranked", "Rejected", "Withdrawn"),
    "Ranked": ("Tailoring", "Rejected", "Withdrawn"),
    "Tailoring": ("Awaiting Approval", "Rejected", "Withdrawn"),
    "Awaiting Approval": ("Approved", "Rejected", "Withdrawn"),
    "Approved": ("Submitted", "Manual Submission Required", "Rejected", "Withdrawn"),
    "Submitted": ("Interview", "Rejected", "Offer", "Withdrawn"),
    "Interview": ("Offer", "Rejected", "Withdrawn"),
    "Rejected": (),
    "Offer": (),
    "Withdrawn": (),
    "Manual Submission Required": ("Submitted", "Withdrawn"),
}


class TrackerError(ValueError):
    """A tracker update was refused (bad status or bad transition)."""


def validate_status(status: str) -> None:
    """Raise unless ``status`` is in the controlled vocabulary."""
    if status not in STATUSES:
        raise TrackerError(
            f"unknown tracker status {status!r}; must be one of: "
            + ", ".join(STATUSES)
        )


def _today_iso(today: str | None) -> str:
    return today or date.today().isoformat()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def follow_up_date(date_applied: str) -> str:
    """Auto follow-up date: +7 days from the date applied (Plan §8)."""
    return (
        date.fromisoformat(date_applied) + timedelta(days=FOLLOW_UP_DELAY_DAYS)
    ).isoformat()


def _assessment(row: dict) -> dict:
    try:
        data = json.loads(row.get("assessment_json") or "{}")
    except json.JSONDecodeError:
        data = {}
    return data if isinstance(data, dict) else {}


def _set_assessment(row: dict, data: dict) -> None:
    row["assessment_json"] = json.dumps(data, sort_keys=True)


def _materials(row: dict) -> dict:
    try:
        data = json.loads(row.get("materials_json") or "{}")
    except json.JSONDecodeError:
        data = {}
    return data if isinstance(data, dict) else {}


def _set_materials(row: dict, data: dict) -> None:
    row["materials_json"] = json.dumps(data, sort_keys=True)


def transition_status(
    row: dict,
    new_status: str,
    *,
    today: str | None = None,
    reason: str = "",
    ghost_risk: str = "",
) -> dict:
    """Move a tracker row to ``new_status``.

    Validates the vocabulary AND the allowed-transition map, then
    updates ``status`` and ``last_update`` (auto). ``reason`` is stored
    as the gate/rejection reason in ``assessment_json``;
    ``ghost_risk`` must be "Low" or "Suspect" when given. Returns the
    row (mutated in place).
    """
    validate_status(new_status)
    current = row.get("status", "Discovered")
    validate_status(current)
    if new_status != current and new_status not in ALLOWED_TRANSITIONS[current]:
        raise TrackerError(
            f"illegal status transition: {current!r} -> {new_status!r}; "
            f"allowed from {current!r}: "
            + (", ".join(ALLOWED_TRANSITIONS[current]) or "(none — terminal)")
        )
    row["status"] = new_status
    row["last_update"] = _today_iso(today)
    if reason:
        data = _assessment(row)
        data["gate_rejection_reason"] = reason
        _set_assessment(row, data)
    if ghost_risk:
        if ghost_risk not in GHOST_RISK_VALUES:
            raise TrackerError(
                f"ghost-job risk must be one of {GHOST_RISK_VALUES}, "
                f"got {ghost_risk!r}"
            )
        data = _assessment(row)
        data["ghost_job_risk"] = ghost_risk
        _set_assessment(row, data)
    return row


# ---------------------------------------------------------------------------
# Outcome recorders (one per submission-flow event)
# ---------------------------------------------------------------------------
def mark_awaiting_approval(
    row: dict, *, fit_breakdown: dict | None = None, today: str | None = None
) -> dict:
    """Tailoring finished: the card is in the approval queue."""
    if fit_breakdown is not None:
        data = _assessment(row)
        data["fit_score"] = fit_breakdown.get("total")
        data["fit_breakdown"] = fit_breakdown
        _set_assessment(row, data)
    return transition_status(row, "Awaiting Approval", today=today)


def mark_approved(row: dict, *, today: str | None = None) -> dict:
    """The user approved the card (submit comes next)."""
    return transition_status(row, "Approved", today=today)


def mark_submitted(
    row: dict,
    *,
    today: str | None = None,
    resume_pdf: str = "",
    resume_latex: str = "",
    cover_letter: str = "",
) -> dict:
    """A submission succeeded: Date Applied auto, Follow-up auto +7d,
    materials links recorded. Only from Approved or Manual Submission
    Required (the transition map enforces it)."""
    applied = _today_iso(today)
    row = transition_status(row, "Submitted", today=today)
    row["date_applied"] = applied
    row["follow_up_date"] = follow_up_date(applied)
    if resume_pdf or resume_latex or cover_letter:
        data = _materials(row)
        if resume_pdf:
            data["tailored_resume_pdf"] = resume_pdf
        if resume_latex:
            data["tailored_resume_latex"] = resume_latex
        if cover_letter:
            data["cover_letter"] = cover_letter
        _set_materials(row, data)
    return row


def mark_manual_submission_required(
    row: dict, *, reason: str = "", today: str | None = None
) -> dict:
    """Handoff: automation was not safe; the user submits manually."""
    return transition_status(
        row, "Manual Submission Required", today=today, reason=reason
    )


def mark_rejected(
    row: dict, *, reason: str = "", today: str | None = None
) -> dict:
    """The user rejected the card, or the employer rejected the
    application. The reason is recorded (feeds the feedback loop)."""
    return transition_status(row, "Rejected", today=today, reason=reason)


def mark_interview(row: dict, *, today: str | None = None) -> dict:
    return transition_status(row, "Interview", today=today)


def mark_offer(row: dict, *, today: str | None = None) -> dict:
    return transition_status(row, "Offer", today=today)


def mark_withdrawn(
    row: dict, *, reason: str = "", today: str | None = None
) -> dict:
    return transition_status(row, "Withdrawn", today=today, reason=reason)


def set_ghost_risk(row: dict, risk: str) -> dict:
    """Set the ghost-job risk (Low/Suspect) without changing status."""
    if risk not in GHOST_RISK_VALUES:
        raise TrackerError(
            f"ghost-job risk must be one of {GHOST_RISK_VALUES}, got {risk!r}"
        )
    data = _assessment(row)
    data["ghost_job_risk"] = risk
    _set_assessment(row, data)
    row["last_update"] = _today_iso(None)
    return row


def new_tracker_row(
    *,
    job_id: str,
    position_title: str = "",
    company: str = "",
    source: str = "",
    apply_url: str = "",
    date_posted: str = "",
    date_found: str = "",
    location_work_mode: str = "",
    industry: str = "",
    role_family: str = "",
    salary_normalised: str = "",
    today: str | None = None,
) -> dict:
    """A fresh 20-column tracker row in Discovered state."""
    found = date_found or _today_iso(today)
    return {
        "job_id": job_id,
        "position_title": position_title,
        "company": company,
        "industry": industry,
        "role_family": role_family,
        "location_work_mode": location_work_mode,
        "source": source,
        "apply_url": apply_url,
        "date_posted": date_posted,
        "date_found": found,
        "date_applied": "",
        "follow_up_date": "",
        "last_update": found,
        "assessment_json": "{}",
        "salary_normalised": salary_normalised,
        "materials_json": "{}",
        "contacts_json": "{}",
        "status": "Discovered",
        "resume_via_form": False,
        "notes": "",
    }
