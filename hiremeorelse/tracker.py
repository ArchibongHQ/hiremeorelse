"""Tracker helpers (Plan v2.0 §8).

Follow-up date is auto +7 days from the date applied. Next action is
auto-suggested from status + quiet time — it is derived, never stored,
so it can never go stale in the spreadsheet.
"""

from __future__ import annotations

from datetime import date, timedelta

FOLLOW_UP_DELAY_DAYS = 7
QUIET_FOLLOW_UP_DAYS = 7
MAX_FOLLOW_UP_DRAFTS = 2


def parse_iso_date(value: str) -> date:
    return date.fromisoformat(value)


def follow_up_date(date_applied: str) -> str:
    """Auto follow-up date: +7 days from the date applied (Plan §8)."""
    return (parse_iso_date(date_applied) + timedelta(days=FOLLOW_UP_DELAY_DAYS)).isoformat()


def suggest_next_action(status: str, days_since_update: int, *, follow_ups_sent: int = 0) -> str:
    """Auto-suggested next action for a tracker row."""
    if status in ("Rejected", "Withdrawn", "Offer"):
        return "No action — closed."
    if status == "Awaiting Approval":
        return "Review the tailored CV and cover letter, then approve or reject."
    if status == "Approved":
        return "Submit the application."
    if status == "Submitted" and days_since_update >= QUIET_FOLLOW_UP_DAYS:
        if follow_ups_sent >= MAX_FOLLOW_UP_DRAFTS:
            return "No further follow-up drafts (max 2 reached)."
        return "Draft a follow-up email (draft only — never sends itself)."
    if status == "Interview":
        return "Prepare for the interview."
    if status == "Manual Submission Required":
        return "Submit manually in the browser, then mark Submitted."
    if status in ("Discovered", "Gate Passed", "Ranked", "Tailoring"):
        return "Wait for tailoring and approval."
    return "Review status."
