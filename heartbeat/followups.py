# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 4 MCP Server + Heartbeat. AGPL-3.0.
"""Follow-up reminder logic (PRD §10; Plan §8).

Rules, all enforced here:

- **10-day quiet:** a follow-up draft is only created for an
  application with status ``Submitted`` whose last update is 10 or
  more days ago. (The heartbeat *digest* reminds at 7 days — see
  :mod:`heartbeat.heartbeat` — but a *draft* waits until day 10.)
- **Max 2 drafts:** at most two drafts per application, ever. A third
  is refused, not created.
- **Drafts ONLY, never sends:** this module has no SMTP, no API
  client, no send path at all. A draft is stored as JSON under the
  data dir for the user to approve; sending is a separate, explicit
  user action outside this module.
- **Deterministic text:** the draft is generated from tracker data
  (company, title, contact name when recorded, date applied) with a
  fixed template — no LLM call, so the wording is stable and costs
  nothing.

Draft storage: ``follow_up_drafts.json`` under the data dir
(``~/.hiremeorelse`` by default), one entry per draft:
``{"job_id", "draft_no", "created_at", "to", "subject", "body",
"status": "draft"}``. ``status`` is always ``"draft"`` — this module
never writes any other value.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from mcp_server.store import days_since

QUIET_DRAFT_DAYS = 10
MAX_DRAFTS_PER_APPLICATION = 2


class FollowUpError(ValueError):
    """A follow-up draft could not be created (rule violation)."""


@dataclass
class FollowUpDraft:
    """One stored follow-up draft (draft only — never sent)."""

    job_id: str
    draft_no: int
    created_at: str
    to: str
    subject: str
    body: str
    status: str = "draft"

    def to_dict(self) -> dict:
        return {
            "job_id": self.job_id,
            "draft_no": self.draft_no,
            "created_at": self.created_at,
            "to": self.to,
            "subject": self.subject,
            "body": self.body,
            "status": self.status,
        }


class DraftStore:
    """JSON-file store for follow-up drafts (data dir, never the repo)."""

    def __init__(self, path: str | Path | None = None):
        default = Path("~/.hiremeorelse").expanduser() / "follow_up_drafts.json"
        self.path = Path(path) if path else default

    def _load(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text())
        except (OSError, json.JSONDecodeError):
            return []
        return data if isinstance(data, list) else []

    def _save(self, drafts: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(drafts, indent=2))

    def drafts_for(self, job_id: str) -> list[dict]:
        return [d for d in self._load() if d.get("job_id") == job_id]

    def draft_count(self, job_id: str) -> int:
        return len(self.drafts_for(job_id))

    def add(self, draft: FollowUpDraft) -> FollowUpDraft:
        """Store a draft. Refuses when the 2-draft cap is reached."""
        drafts = self._load()
        existing = [d for d in drafts if d.get("job_id") == draft.job_id]
        if len(existing) >= MAX_DRAFTS_PER_APPLICATION:
            raise FollowUpError(
                f"job {draft.job_id} already has {MAX_DRAFTS_PER_APPLICATION} "
                "follow-up drafts (max 2); no further draft will be created"
            )
        drafts.append(draft.to_dict())
        self._save(drafts)
        return draft

    def all_drafts(self) -> list[dict]:
        return self._load()


def _contact_name(row: dict) -> str:
    """Contact 1 name from the tracker contacts_json, else ''."""
    try:
        contacts = json.loads(row.get("contacts_json") or "{}")
    except json.JSONDecodeError:
        contacts = {}
    if isinstance(contacts, dict):
        return str(contacts.get("contact_1") or contacts.get("contact1") or "")
    return ""


def is_quiet_for_draft(row: dict, *, today: date | None = None) -> bool:
    """True when a draft may be created: status Submitted and last
    update 10+ days ago. Anything else (other status, recent update,
    undated) is not due."""
    if row.get("status") != "Submitted":
        return False
    last = row.get("last_update") or row.get("date_applied") or ""
    days = days_since(last, now=today)
    return days is not None and days >= QUIET_DRAFT_DAYS


def due_follow_ups(rows: list[dict], store: DraftStore,
                   *, today: date | None = None) -> list[dict]:
    """Rows due a follow-up draft: 10-day quiet AND under the 2-draft
    cap. Rows at the cap are listed separately in the result as
    ``at_cap`` so the caller can report them honestly."""
    due = []
    at_cap = []
    for row in rows:
        if not is_quiet_for_draft(row, today=today):
            continue
        job_id = row.get("job_id", "")
        if store.draft_count(job_id) >= MAX_DRAFTS_PER_APPLICATION:
            at_cap.append(job_id)
        else:
            due.append(row)
    return due, at_cap


def generate_draft(row: dict, draft_no: int, *,
                   today: date | None = None) -> FollowUpDraft:
    """Deterministic draft text from tracker data (no LLM).

    Template only — the company, role, contact name and applied date
    come from the row; nothing is invented. When no contact is
    recorded the salutation falls back to "Hiring team".
    """
    today = today or date.today()
    company = row.get("company", "")
    title = row.get("position_title", "")
    applied = row.get("date_applied", "")
    contact = _contact_name(row)
    greeting = f"Hi {contact}," if contact else "Hi Hiring team,"
    subject = f"Following up — {title} application ({company})"
    body = (
        f"{greeting}\n\n"
        f"I applied for the {title} role at {company}"
        + (f" on {applied}" if applied else "")
        + " and wanted to check in on the status of my application.\n\n"
        "I'm still very interested in the role and would welcome the "
        "chance to discuss how I can contribute.\n\n"
        "Thank you for your time,\n"
        "[Your name]\n\n"
        "---\n"
        "Draft only — created by HireMeOrElse. Nothing has been sent."
    )
    return FollowUpDraft(
        job_id=row.get("job_id", ""),
        draft_no=draft_no,
        created_at=today.isoformat(),
        to=contact,
        subject=subject,
        body=body,
    )


def create_draft(row: dict, store: DraftStore, *,
                 today: date | None = None) -> FollowUpDraft:
    """Create + store one follow-up draft for a due row.

    Refuses (raises FollowUpError) when the row is not 10-day quiet
    or the 2-draft cap is reached. Never sends anything.
    """
    if not is_quiet_for_draft(row, today=today):
        raise FollowUpError(
            f"job {row.get('job_id', '')} is not 10-day quiet; "
            "no follow-up draft will be created"
        )
    job_id = row.get("job_id", "")
    existing = store.draft_count(job_id)
    if existing >= MAX_DRAFTS_PER_APPLICATION:
        raise FollowUpError(
            f"job {job_id} already has {MAX_DRAFTS_PER_APPLICATION} "
            "follow-up drafts (max 2)"
        )
    draft = generate_draft(row, draft_no=existing + 1, today=today)
    return store.add(draft)
