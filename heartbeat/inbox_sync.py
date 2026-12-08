# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Forwarded-email inbox sync (PRD §10; audit gap G2). AGPL-3.0.
"""Inbox sync from forwarded employer emails (PRD §10).

The 2026 pattern this copies is the forwarded-email tracker: the user
gets one Gmail filter (or Outlook rule) that forwards only job emails
to themselves, and the tracker reads each forwarded email, matches it
to an application by company and role, and proposes a status change
with the sender, subject and snippet as its citation. The user
approves the batch; nothing changes until then.

This is deliberately NOT a Gmail API inbox read. It needs no inbox
password and no OAuth read access: the app never sees the inbox, only
the emails the user chooses to forward and ingest. The full message
body is read once to classify it and is not stored — only sender,
subject, snippet and meaning are kept.

Safety rules (the pattern's own, kept verbatim as behaviour):

- An email never moves an application backwards. A late confirmation
  cannot pull an Interview back to Submitted; the allowed moves are
  the tracker transition table
  (:mod:`approval.tracker_updates`) and nothing else.
- Nothing overrides an accepted offer — with one exception: a
  rejection can arrive at any stage, including after an offer, so
  Offer -> Rejected is the single allowed override. Every other move
  out of a terminal status is refused.
- Emails the reader is unsure about wait in a short review list and
  nothing changes until the user confirms them. A proposal flagged
  ``needs_review`` waits for that confirmation; confirming it applies
  the change. A proposal flagged ``blocked`` can never be applied —
  it is unclassifiable, unmatched, or asks for a move the transition
  table forbids — and can only be dismissed.

Interview dates (A2): when an invitation includes a parseable date
and time, the proposal carries it and the approved update stores it
in the tracker's ``assessment_json`` as ``interview_at`` so the date
shows on the card without reopening the email. When no date parses,
the proposal carries none and says so — no date is ever guessed.

Silence spotted (A3): :func:`silence_spotted` flags applications
with status Submitted and no reply for 21 days, so the user can
follow up or move on. It is a flag, not a draft — follow-up drafts
still follow the 10-day-quiet / max-2 rules in
:mod:`heartbeat.followups`.

Ingest: a saved email file (``.eml`` or plain text) via the CLI
(``python -m heartbeat.inbox_sync ingest <file>``) or the sidecar
``POST /api/v1/inbox/ingest`` endpoint, which takes the raw text.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from approval.tracker_updates import (
    ALLOWED_TRANSITIONS,
    TrackerError,
    transition_status,
)
from mcp_server.store import days_since

# --- classification -------------------------------------------------------

# An email is classified by the strongest signal it carries, in this
# order. Rejection and offer are checked first because both routinely
# contain the confirmation phrasing ("thank you for applying") too.
_REJECTION_RES = [
    r"regret to inform",
    r"not been selected",
    r"not selected",
    r"not moving forward",
    r"will not be proceeding",
    r"decided to move forward with (other|another)",
    r"unsuccessful (on this occasion|application)",
    r"we have filled (the|this) (role|position)",
]
_OFFER_RES = [
    r"pleased to offer",
    r"delighted to offer",
    r"offer of employment",
    r"formal offer",
    r"we would like to offer you",
]
_INTERVIEW_RES = [
    r"interview",
    r"invite you (to|for) (an? )?(interview|chat|call|meeting)",
    r"schedule (an? )?(interview|chat|call)",
    r"technical (interview|assessment|screen)",
]
_CONFIRMATION_RES = [
    r"application received",
    r"we received your application",
    r"your application has been received",
    r"thank you for applying",
    r"thanks for applying",
    r"we have received your application",
]

# (kind, target status) for each classification.
KIND_TARGET = {
    "confirmation": "Submitted",
    "interview": "Interview",
    "rejection": "Rejected",
    "offer": "Offer",
}

SILENCE_DAYS = 21  # A3: no reply for three weeks counts as unanswered.
SNIPPET_CHARS = 200  # Only the snippet is kept, never the full body.


class InboxSyncError(ValueError):
    """An inbox-sync step was refused (bad input, bad transition)."""


@dataclass
class ForwardedEmail:
    """One forwarded email: only sender, subject, snippet and meaning
    are kept. The full body is read once to classify it and is not
    stored."""

    sender: str = ""
    subject: str = ""
    snippet: str = ""
    body: str = ""
    received_at: str = ""

    def citation(self) -> dict:
        return {"sender": self.sender, "subject": self.subject,
                "snippet": self.snippet}


@dataclass
class InboxProposal:
    """One proposed tracker update, awaiting the user's approval.

    ``needs_review`` proposals wait for the user's confirmation;
    confirming one applies the change. ``blocked`` proposals (a
    non-empty reason) can never be applied — unclassifiable email, no
    match, or a move the transition table forbids — and can only be
    dismissed.
    """

    proposal_id: str = ""
    job_id: str = ""
    company: str = ""
    position_title: str = ""
    kind: str = "other"  # confirmation / interview / rejection / offer / other
    proposed_status: str = ""
    interview_at: str = ""  # ISO "YYYY-MM-DDTHH:MM", when one parsed
    confidence: str = "low"  # high / low
    reason: str = ""
    citation: dict = field(default_factory=dict)
    needs_review: bool = False
    blocked: str = ""
    status: str = "pending"  # pending / approved / rejected
    created_at: str = ""

    def to_dict(self) -> dict:
        return {
            "proposal_id": self.proposal_id,
            "job_id": self.job_id,
            "company": self.company,
            "position_title": self.position_title,
            "kind": self.kind,
            "proposed_status": self.proposed_status,
            "interview_at": self.interview_at,
            "confidence": self.confidence,
            "reason": self.reason,
            "citation": self.citation,
            "needs_review": self.needs_review,
            "blocked": self.blocked,
            "status": self.status,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "InboxProposal":
        return cls(
            proposal_id=str(data.get("proposal_id", "")),
            job_id=str(data.get("job_id", "")),
            company=str(data.get("company", "")),
            position_title=str(data.get("position_title", "")),
            kind=str(data.get("kind", "other")),
            proposed_status=str(data.get("proposed_status", "")),
            interview_at=str(data.get("interview_at", "")),
            confidence=str(data.get("confidence", "low")),
            reason=str(data.get("reason", "")),
            citation=dict(data.get("citation") or {}),
            needs_review=bool(data.get("needs_review", False)),
            blocked=str(data.get("blocked", "")),
            status=str(data.get("status", "pending")),
            created_at=str(data.get("created_at", "")),
        )


# --- parsing ---------------------------------------------------------------

_HEADER_RE = re.compile(r"^(From|Subject|Date)\s*:\s*(.*)$", re.IGNORECASE)


def parse_forwarded_email(raw: str) -> ForwardedEmail:
    """Parse a saved email (``.eml`` or plain text) into its parts.

    RFC822-style headers (``From:`` / ``Subject:`` / ``Date:``, with
    folded continuation lines) are read when present; without them
    the whole text is the body. The snippet is the first 200
    characters of the body, whitespace-collapsed.
    """
    text = (raw or "").replace("\r\n", "\n")
    headers: dict[str, str] = {}
    body = text
    lines = text.split("\n")
    current: str | None = None
    for i, line in enumerate(lines):
        if i == 0 and not _HEADER_RE.match(line) and line.strip():
            break  # No headers at all: the whole text is the body.
        if line.strip() == "":
            body = "\n".join(lines[i + 1:])
            break
        m = _HEADER_RE.match(line)
        if m:
            current = m.group(1).lower()
            headers[current] = m.group(2).strip()
        elif current and line[:1] in (" ", "\t"):
            headers[current] += " " + line.strip()
        else:
            # A non-header line before the blank line: treat everything
            # from here as the body (malformed header block).
            body = "\n".join(lines[i:])
            break
    else:
        body = ""
    snippet = re.sub(r"\s+", " ", body).strip()[:SNIPPET_CHARS]
    return ForwardedEmail(
        sender=headers.get("from", ""),
        subject=headers.get("subject", ""),
        snippet=snippet,
        body=body,
        received_at=headers.get("date", ""),
    )


# --- classification ---------------------------------------------------------

_MONTHS = {name: i + 1 for i, name in enumerate(
    ["january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"])}
_WEEKDAY = r"(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?,?\s*"


def _to_24h(hour: int, minute: int, ampm: str | None) -> tuple[int, int]:
    if ampm:
        ampm = ampm.strip().lower()
        if ampm == "pm" and hour < 12:
            hour += 12
        elif ampm == "am" and hour == 12:
            hour = 0
    return hour, minute


def extract_interview_datetime(text: str) -> str | None:
    """Pull a date + time out of an interview invitation, as ISO
    ``YYYY-MM-DDTHH:MM``. Returns None when nothing parses — no date
    is ever guessed. Handles ISO, ``15 December 2026 at 10:00`` and
    ``December 15, 2026 at 2:30 PM`` (weekday prefix tolerated)."""
    if not text:
        return None
    m = re.search(
        r"(\d{4})-(\d{2})-(\d{2})[T ](\d{1,2}):(\d{2})", text)
    if m:
        year, month, day, hour, minute = (int(g) for g in m.groups())
        if 1 <= month <= 12 and 1 <= day <= 31 and hour <= 23 and minute <= 59:
            return (f"{year:04d}-{month:02d}-{day:02d}T"
                    f"{hour:02d}:{minute:02d}")
        return None
    month_names = "|".join(_MONTHS)
    m = re.search(
        rf"(?:{_WEEKDAY})?(\d{{1,2}})\s+({month_names})\s+(\d{{4}})"
        rf"\s*(?:at\s*)?(\d{{1,2}}):(\d{{2}})\s*([APap][Mm])?",
        text, re.IGNORECASE)
    if m:
        day, month_name, year, hour, minute, ampm = m.groups()
        hour, minute = _to_24h(int(hour), int(minute), ampm)
        month = _MONTHS[month_name.lower()]
        if 1 <= int(day) <= 31 and hour <= 23 and minute <= 59:
            return (f"{int(year):04d}-{month:02d}-{int(day):02d}T"
                    f"{hour:02d}:{minute:02d}")
        return None
    m = re.search(
        rf"(?:{_WEEKDAY})?({month_names})\s+(\d{{1,2}}),?\s+(\d{{4}})"
        rf"\s*(?:at\s*)?(\d{{1,2}}):(\d{{2}})\s*([APap][Mm])?",
        text, re.IGNORECASE)
    if m:
        month_name, day, year, hour, minute, ampm = m.groups()
        hour, minute = _to_24h(int(hour), int(minute), ampm)
        month = _MONTHS[month_name.lower()]
        if 1 <= int(day) <= 31 and hour <= 23 and minute <= 59:
            return (f"{int(year):04d}-{month:02d}-{int(day):02d}T"
                    f"{hour:02d}:{minute:02d}")
    return None


def classify_email(email: ForwardedEmail) -> tuple[str, str, str]:
    """Classify an email: (kind, confidence, reason).

    ``high`` confidence needs a strong phrase; anything weaker is
    ``low`` and goes to the review list. Interview classification
    also requires a parseable date+time for high confidence — an
    invite without a readable time is still an interview, but low
    confidence, so the user checks the date by hand.
    """
    haystack = f"{email.subject}\n{email.body}"
    for patterns, kind in ((_REJECTION_RES, "rejection"),
                           (_OFFER_RES, "offer"),
                           (_INTERVIEW_RES, "interview"),
                           (_CONFIRMATION_RES, "confirmation")):
        for pattern in patterns:
            if re.search(pattern, haystack, re.IGNORECASE):
                if kind == "interview":
                    when = extract_interview_datetime(haystack)
                    if when:
                        return kind, "high", f"interview invite for {when}"
                    return (kind, "low",
                            "interview invite without a readable date/time")
                return kind, "high", f"matched {pattern!r}"
    return "other", "low", "no employer-update signal found"


# --- matching ----------------------------------------------------------------

def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def _sender_domain(sender: str) -> str:
    m = re.search(r"@([A-Za-z0-9.\-]+)", sender or "")
    return (m.group(1).lower() if m else "")


def _score_row(email: ForwardedEmail, row: dict) -> tuple[int, bool]:
    """Match score for one tracker row: (score, company_hit).

    Company evidence is required — the sender domain containing the
    company slug, or the company name in the subject/body. Role-title
    words add up to 2 points on top. A row with no company evidence
    scores 0 and can never match.
    """
    company = (row.get("company") or "").strip()
    if not company:
        return 0, False
    slug = _norm(company.split()[0]) if company.split() else ""
    domain = _sender_domain(email.sender)
    text = _norm(f"{email.subject} {email.body}")
    company_hit = bool(slug and slug in _norm(domain)) or bool(
        _norm(company) and _norm(company) in text)
    if not company_hit:
        return 0, False
    score = 3
    title_words = [w for w in re.split(r"\W+", row.get("position_title") or "")
                   if len(w) > 3]
    subject_body = f"{email.subject} {email.body}".lower()
    hits = sum(1 for w in title_words if w.lower() in subject_body)
    return score + min(hits, 2), True


def match_tracker_row(email: ForwardedEmail,
                      rows: list[dict]) -> dict | None:
    """Best-matching tracker row, or None when there is no match or
    the match is ambiguous (two rows tie)."""
    scored = [(score, row) for row in rows
              for score, hit in [_score_row(email, row)] if hit and score >= 3]
    if not scored:
        return None
    scored.sort(key=lambda item: item[0], reverse=True)
    if len(scored) > 1 and scored[0][0] == scored[1][0]:
        return None  # Ambiguous: two rows match equally well.
    return scored[0][1]


# --- proposals ---------------------------------------------------------------

def _is_terminal(status: str) -> bool:
    return not ALLOWED_TRANSITIONS.get(status, ())


def propose_updates(email: ForwardedEmail, rows: list[dict], *,
                    today: date | None = None) -> tuple[list[InboxProposal], list[str]]:
    """Propose tracker updates for one email.

    Returns ``(proposals, skipped)``. ``skipped`` is human-readable
    reasons for emails that produced no proposal (already recorded,
    terminal row, nothing to do). A proposal with ``needs_review``
    True waits in the review list until the user confirms it; a
    proposal with ``blocked`` set can never be applied and can only
    be dismissed.
    """
    today = today or date.today()
    kind, confidence, reason = classify_email(email)
    proposals: list[InboxProposal] = []
    skipped: list[str] = []

    def _review_proposal(job_id: str, company: str, title: str,
                         target: str, why: str,
                         blocked: str = "") -> InboxProposal:
        return InboxProposal(
            proposal_id=uuid.uuid4().hex[:12],
            job_id=job_id, company=company, position_title=title,
            kind=kind, proposed_status=target, confidence=confidence,
            reason=why, citation=email.citation(), needs_review=True,
            blocked=blocked, created_at=today.isoformat())

    if kind == "other":
        proposals.append(_review_proposal(
            "", "", "", "",
            f"could not classify this email: {reason}",
            blocked="unclassifiable email — no status change proposed"))
        return proposals, skipped

    row = match_tracker_row(email, rows)
    if row is None:
        proposals.append(_review_proposal(
            "", "", "", KIND_TARGET[kind],
            "no tracker row matches this email (or two match equally)",
            blocked="no matching tracker row"))
        return proposals, skipped

    target = KIND_TARGET[kind]
    current = row.get("status", "Discovered")
    company = row.get("company", "")
    title = row.get("position_title", "")
    interview_at = ""
    if kind == "interview":
        interview_at = extract_interview_datetime(
            f"{email.subject}\n{email.body}") or ""
    if target == current:
        skipped.append(
            f"{company} — {title}: already {current}; email adds nothing")
        return proposals, skipped
    if _is_terminal(current) and not (
            current == "Offer" and target == "Rejected"):
        skipped.append(
            f"{company} — {title}: status is {current} (terminal); "
            f"the email's {kind} does not change it")
        return proposals, skipped
    if target not in ALLOWED_TRANSITIONS.get(current, ()) and not (
            current == "Offer" and target == "Rejected"):
        # The email asks for a move the transition table forbids
        # (e.g. a late confirmation for a row already at Interview):
        # it waits in the review list but can never be applied.
        proposals.append(_review_proposal(
            row.get("job_id", ""), company, title, target,
            f"{current} -> {target} is not an allowed move; "
            f"a late {kind} email cannot move it backwards",
            blocked=f"{current} -> {target} is not an allowed move"))
        return proposals, skipped
    proposals.append(InboxProposal(
        proposal_id=uuid.uuid4().hex[:12],
        job_id=row.get("job_id", ""), company=company,
        position_title=title, kind=kind, proposed_status=target,
        interview_at=interview_at, confidence=confidence,
        reason=(reason if kind != "interview" or interview_at else
                reason + "; no interview date found in the invite"),
        citation=email.citation(), needs_review=(confidence != "high"),
        created_at=today.isoformat()))
    return proposals, skipped


def silence_spotted(rows: list[dict], *, days: int = SILENCE_DAYS,
                    today: date | None = None) -> list[dict]:
    """Applications with no reply for ``days`` (default 21): status
    Submitted whose last update (or applied date) is that old. A flag
    for the user to follow up on or move on from — it changes nothing
    by itself."""
    today = today or date.today()
    out = []
    for row in rows:
        if row.get("status") != "Submitted":
            continue
        last = row.get("last_update") or row.get("date_applied") or ""
        quiet = days_since(last, now=today)
        if quiet is not None and quiet >= days:
            out.append({
                "job_id": row.get("job_id", ""),
                "company": row.get("company", ""),
                "position_title": row.get("position_title", ""),
                "days_quiet": quiet,
                "last_update": last,
            })
    return out


# --- store + apply ------------------------------------------------------------

class InboxProposalStore:
    """JSON-file store for inbox proposals (data dir, never the repo).
    Mirrors :class:`heartbeat.followups.DraftStore`."""

    def __init__(self, path: str | Path | None = None):
        default = Path("~/.hiremeorelse").expanduser() / "inbox_proposals.json"
        self.path = Path(path) if path else default

    def _load(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text())
        except (OSError, json.JSONDecodeError):
            return []
        return data if isinstance(data, list) else []

    def _save(self, proposals: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(proposals, indent=2))

    def add(self, proposal: InboxProposal) -> InboxProposal:
        proposals = self._load()
        proposals.append(proposal.to_dict())
        self._save(proposals)
        return proposal

    def add_many(self, proposals: list[InboxProposal]) -> list[InboxProposal]:
        stored = self._load()
        stored.extend(p.to_dict() for p in proposals)
        self._save(stored)
        return proposals

    def pending(self) -> list[dict]:
        return [p for p in self._load() if p.get("status") == "pending"]

    def get(self, proposal_id: str) -> dict | None:
        for p in self._load():
            if p.get("proposal_id") == proposal_id:
                return p
        return None

    def decide(self, proposal_id: str, decision: str) -> dict:
        """Mark a proposal ``approved`` or ``rejected``. The caller
        applies the tracker change first for ``approved`` — this only
        records the decision."""
        if decision not in ("approved", "rejected"):
            raise InboxSyncError(
                f"decision must be 'approved' or 'rejected', got {decision!r}")
        stored = self._load()
        for p in stored:
            if p.get("proposal_id") == proposal_id:
                if p.get("status") != "pending":
                    raise InboxSyncError(
                        f"proposal {proposal_id} is already {p.get('status')}")
                p["status"] = decision
                self._save(stored)
                return p
        raise InboxSyncError(f"no proposal {proposal_id!r}")


def _assessment_dict(raw) -> dict:
    """An assessment blob as a dict. A corrupt blob degrades to {}
    (the sidecar does the same for tracker reads) instead of failing
    the apply — the status change still lands, the blob is rebuilt."""
    if isinstance(raw, dict):
        return raw
    try:
        data = json.loads(raw or "{}")
    except (json.JSONDecodeError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def apply_proposal(conn, proposal: dict, *,
                   today: date | None = None) -> dict:
    """Apply an approved proposal to the tracker (one write
    transaction). Refuses ``blocked`` proposals — unclassifiable,
    unmatched, or a move the transition table forbids — and any move
    the transition table forbids, except the single documented
    override: a rejection after an accepted offer (Offer -> Rejected),
    which the reference pattern allows because a rejection can arrive
    at any stage. A ``needs_review`` proposal applies once the user
    confirms it — that confirmation is the approval itself.
    Interview dates land in ``assessment_json`` as ``interview_at``.
    The citation is appended to ``notes`` so the change is traceable
    to the email it came from."""
    import sqlite3

    if proposal.get("blocked"):
        raise InboxSyncError(
            f"proposal is blocked and can only be dismissed: "
            f"{proposal.get('blocked')}")
    if proposal.get("status") not in (None, "pending"):
        raise InboxSyncError(
            f"proposal is already {proposal.get('status')!r}")
    job_id = proposal.get("job_id", "")
    target = proposal.get("proposed_status", "")
    if not job_id or not target:
        raise InboxSyncError("proposal has no job or target status")
    today_iso = (today or date.today()).isoformat()
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            "SELECT * FROM tracker WHERE job_id = ?", (job_id,)
        ).fetchone()
        if row is None:
            conn.rollback()
            raise InboxSyncError(f"no tracker row {job_id!r}")
        data = dict(row)
        current = data.get("status", "Discovered")
        if target == current:
            conn.rollback()
            return {"applied": False, "job_id": job_id,
                    "reason": f"already {current}"}
        citation = proposal.get("citation") or {}
        reason = (
            f"Inbox {proposal.get('kind')}: "
            f"{citation.get('subject', '')} ({citation.get('sender', '')})"
        )
        if current == "Offer" and target == "Rejected":
            # The one documented override (see module docstring):
            # the transition table forbids leaving a terminal status,
            # so set it directly instead of through transition_status.
            data["status"] = "Rejected"
            data["last_update"] = today_iso
            assessment = _assessment_dict(data.get("assessment_json"))
            assessment["gate_rejection_reason"] = reason
            data["assessment_json"] = json.dumps(assessment, sort_keys=True)
        else:
            try:
                data = transition_status(
                    data, target, today=today_iso, reason=reason
                    if target == "Rejected" else "")
            except TrackerError as exc:
                conn.rollback()
                raise InboxSyncError(str(exc)) from exc
            if proposal.get("interview_at"):
                assessment = _assessment_dict(data.get("assessment_json"))
                assessment["interview_at"] = proposal["interview_at"]
                data["assessment_json"] = json.dumps(
                    assessment, sort_keys=True)
        notes = (data.get("notes") or "").strip()
        data["notes"] = f"{notes}\n{reason}".strip() if notes else reason
        conn.execute(
            "UPDATE tracker SET status=?, assessment_json=?, notes=?,"
            " last_update=? WHERE job_id=?",
            (data["status"], data["assessment_json"], data["notes"],
             data["last_update"], job_id),
        )
        conn.commit()
    except sqlite3.DatabaseError:
        conn.rollback()
        raise
    return {"applied": True, "job_id": job_id,
            "from": current, "to": data["status"],
            "interview_at": proposal.get("interview_at", "")}


# --- CLI -----------------------------------------------------------------------

def _open_db(db_path: str | Path | None, data_dir: str | Path):
    import hiremeorelse.db as dbmod

    data_dir = Path(data_dir).expanduser()
    data_dir.mkdir(parents=True, exist_ok=True)
    path = Path(db_path) if db_path else data_dir / "hiremeorelse.db"
    conn = dbmod.connect(str(path))
    dbmod.init_db(conn)
    return conn


def _tracker_rows(conn) -> list[dict]:
    rows = conn.execute("SELECT * FROM tracker").fetchall()
    return [dict(r) for r in rows]


def main(argv: list[str] | None = None) -> int:
    """CLI: ingest a saved email, list proposals, approve/reject them,
    or flag silent applications.

    ``ingest`` only stores proposals — nothing changes until
    ``approve`` runs on a proposal id, which is the batch approval
    the PRD requires.
    """
    parser = argparse.ArgumentParser(
        description="Forwarded-email inbox sync (proposals only until approved)")
    parser.add_argument("--db", default=None, help="SQLite DB path")
    parser.add_argument("--data-dir", default="~/.hiremeorelse",
                        help="Data dir (proposals store lives here)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ingest = sub.add_parser("ingest", help="Propose updates from a saved email file")
    p_ingest.add_argument("file", help="Saved .eml / text file of the forwarded email")

    sub.add_parser("list", help="Pending proposals (incl. the needs-review queue)")

    p_approve = sub.add_parser("approve", help="Apply approved proposals by id")
    p_approve.add_argument("ids", nargs="+")

    p_reject = sub.add_parser("reject", help="Dismiss proposals by id")
    p_reject.add_argument("ids", nargs="+")

    sub.add_parser("silence", help="Applications with no reply for 21+ days")

    args = parser.parse_args(argv)
    data_dir = Path(args.data_dir).expanduser()
    store = InboxProposalStore(data_dir / "inbox_proposals.json")

    if args.cmd == "ingest":
        raw = Path(args.file).read_text()
        conn = _open_db(args.db, data_dir)
        try:
            email = parse_forwarded_email(raw)
            proposals, skipped = propose_updates(email, _tracker_rows(conn))
        finally:
            conn.close()
        store.add_many(proposals)
        print(json.dumps({
            "proposals": [p.to_dict() for p in proposals],
            "skipped": skipped,
        }, indent=2))
        return 0

    if args.cmd == "list":
        print(json.dumps(store.pending(), indent=2))
        return 0

    if args.cmd in ("approve", "reject"):
        conn = _open_db(args.db, data_dir)
        try:
            for proposal_id in args.ids:
                proposal = store.get(proposal_id)
                if proposal is None:
                    print(f"{proposal_id}: no such proposal")
                    continue
                if args.cmd == "approve":
                    try:
                        result = apply_proposal(conn, proposal)
                    except InboxSyncError as exc:
                        print(f"{proposal_id}: refused — {exc}")
                        continue
                    store.decide(proposal_id, "approved")
                    print(f"{proposal_id}: {result}")
                else:
                    store.decide(proposal_id, "rejected")
                    print(f"{proposal_id}: dismissed")
        finally:
            conn.close()
        return 0

    if args.cmd == "silence":
        conn = _open_db(args.db, data_dir)
        try:
            rows = silence_spotted(_tracker_rows(conn))
        finally:
            conn.close()
        print(json.dumps(rows, indent=2))
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
