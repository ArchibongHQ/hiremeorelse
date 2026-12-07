# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 4 MCP Server + Heartbeat. AGPL-3.0.
"""Heartbeat digest builder + sender (PRD §11, D11; Plan §9).

Digest-style ONLY: counts + top 3 actions + follow-up reminders —
never a full report. Templated text email, ~zero token cost: there is
no LLM call anywhere in this path (the digest is built from tracker
rows with string templates).

Quiet-window note (spec ambiguity resolved): PRD §11 says the
heartbeat lists "7-day-quiet follow-ups", PRD §10 says follow-up
*drafts* are created on "10-day quiet". Both stand: the digest
*reminds* about applications quiet for 7+ days, but
:mod:`heartbeat.followups` only *creates a draft* once an application
has been quiet for 10+ days. The digest never creates or sends a
follow-up itself.

Sending: SMTP via :mod:`smtplib` in the MVP. Credentials come from
the environment only (``HIREMEORELSE_SMTP_*``) — never from a file,
never in chat, never in code. The default SMTP host is Gmail
(``smtp.gmail.com:587``, STARTTLS) — the same default the email
submission path uses — so a user only has to set a recipient and
their own credentials; the host is a default, not a secret, and the
environment still wins over it.

The Gmail API send path (:func:`send_via_gmail_api`) is implemented
but test-gated: it builds the exact ``users.messages.send`` ``raw``
payload and hands it to an injected ``api_sender`` callable. With no
sender it refuses with :class:`GmailApiNotVerified`, naming the
missing piece — there is no in-app Gmail OAuth client on this
machine, so no live Gmail API send has been performed. The
assistant's Gmail connector scope (``users.messages.send``) was
verified ``granted`` on 7 Dec 2026, but that is the assistant's
connector, not the app's credential, and a live test send through it
needs the user's explicit go-ahead plus a recipient. Gmail MCP is
NOT implemented — it is still Developer Preview (Plan §9).
"""

from __future__ import annotations

import base64
import json
import os
import smtplib
from dataclasses import dataclass, field
from datetime import date
from email.message import EmailMessage
from pathlib import Path

from mcp_server.store import Store, days_since, today_iso

# --- config ---------------------------------------------------------------

# SMTP defaults (comms slice, 7 Dec 2026): Gmail is the documented
# MVP host — the same default the email submission path uses
# (approval/submission.py). A default is not a secret: the host and
# port carry no credential, and the environment still wins over them.
DEFAULT_SMTP_HOST = "smtp.gmail.com"
DEFAULT_SMTP_PORT = 587

DEFAULT_HEARTBEAT_TIMES = ("07:00", "10:00", "13:00", "16:00", "19:00")
HEARTBEAT_MIN_PER_DAY = 1
HEARTBEAT_MAX_PER_DAY = 5
DIGEST_TOP_ACTIONS = 3
QUIET_REMINDER_DAYS = 7   # digest reminder window (PRD §11)
HIGH_FIT_BAR = 76         # tailor bar (PRD §6): "high-fit" means >= 76

# Env vars for SMTP credentials — the ONLY place secrets live.
ENV_SMTP_HOST = "HIREMEORELSE_SMTP_HOST"
ENV_SMTP_PORT = "HIREMEORELSE_SMTP_PORT"
ENV_SMTP_USER = "HIREMEORELSE_SMTP_USER"
ENV_SMTP_PASSWORD = "HIREMEORELSE_SMTP_PASSWORD"
ENV_HEARTBEAT_TO = "HIREMEORELSE_HEARTBEAT_TO"
ENV_HEARTBEAT_FROM = "HIREMEORELSE_HEARTBEAT_FROM"


class HeartbeatError(ValueError):
    """A digest could not be built or sent (config, data, or SMTP)."""


class GmailApiNotVerified(HeartbeatError):
    """Gmail API send is not wired — verify the send tool at build time."""


@dataclass
class HeartbeatConfig:
    """Non-secret heartbeat settings (secrets live in env vars only)."""

    to_address: str = ""
    from_address: str = "HireMeOrElse <noreply@localhost>"
    smtp_host: str = DEFAULT_SMTP_HOST
    smtp_port: int = DEFAULT_SMTP_PORT
    smtp_user: str = ""
    times_per_day: list[str] = field(default_factory=lambda: list(DEFAULT_HEARTBEAT_TIMES))
    data_dir: str = "~/.hiremeorelse"

    @classmethod
    def from_env_and_file(cls, data_dir: str | Path | None = None) -> "HeartbeatConfig":
        """Load settings: JSON file ``heartbeat.json`` under the data
        dir for non-secrets, env vars for everything sensitive.

        Precedence: env var wins over the file for every field it
        sets. The SMTP password is read from the env var ONLY — it is
        never read from the file. The SMTP host/port fall back to the
        Gmail defaults (``smtp.gmail.com:587``) when neither the env
        nor the file sets them; an explicitly blank host in the file
        still counts as "not configured" and send refuses.
        """
        data_dir = Path(data_dir).expanduser() if data_dir else Path("~/.hiremeorelse").expanduser()
        cfg: dict = {}
        config_file = data_dir / "heartbeat.json"
        try:
            loaded = json.loads(config_file.read_text())
            if isinstance(loaded, dict):
                cfg = loaded
        except (OSError, json.JSONDecodeError):
            cfg = {}
        times = cfg.get("times_per_day") or list(DEFAULT_HEARTBEAT_TIMES)
        return cls(
            to_address=os.environ.get(ENV_HEARTBEAT_TO, cfg.get("to_address", "")),
            from_address=os.environ.get(ENV_HEARTBEAT_FROM, cfg.get("from_address", cls().from_address)),
            smtp_host=os.environ.get(ENV_SMTP_HOST, cfg.get("smtp_host", DEFAULT_SMTP_HOST)),
            smtp_port=int(os.environ.get(ENV_SMTP_PORT, cfg.get("smtp_port", DEFAULT_SMTP_PORT))),
            smtp_user=os.environ.get(ENV_SMTP_USER, cfg.get("smtp_user", "")),
            times_per_day=list(times),
            data_dir=str(data_dir),
        )

    def smtp_password(self) -> str:
        """SMTP password — env var only, never from a file."""
        return os.environ.get(ENV_SMTP_PASSWORD, "")

    def validate_times(self) -> None:
        """1–5 times/day (D11); each must be HH:MM."""
        if not HEARTBEAT_MIN_PER_DAY <= len(self.times_per_day) <= HEARTBEAT_MAX_PER_DAY:
            raise HeartbeatError(
                f"heartbeat times per day must be {HEARTBEAT_MIN_PER_DAY}-"
                f"{HEARTBEAT_MAX_PER_DAY}, got {len(self.times_per_day)}"
            )
        for time_text in self.times_per_day:
            try:
                hour, minute = time_text.split(":")
                hour_i, minute_i = int(hour), int(minute)
            except ValueError:
                raise HeartbeatError(f"bad heartbeat time {time_text!r}; use HH:MM") from None
            if not (0 <= hour_i <= 23 and 0 <= minute_i <= 59):
                raise HeartbeatError(f"bad heartbeat time {time_text!r}; use HH:MM")

    def save(self) -> Path:
        """Write the non-secret settings to ``heartbeat.json``.

        This is the Settings writer the heartbeat path was missing:
        the sidecar PATCH /settings calls it when ``heartbeat_times``
        changes, so the scheduler actually sends at the configured
        times. The write is atomic (a torn file used to reset the
        schedule silently) and preserves any fields already in the
        file. The SMTP password is NEVER written here — it lives in
        the environment only.
        """
        from hiremeorelse.atomic import atomic_write_json

        self.validate_times()
        data_dir = Path(self.data_dir).expanduser()
        data_dir.mkdir(parents=True, exist_ok=True)
        config_file = data_dir / "heartbeat.json"
        existing: dict = {}
        try:
            loaded = json.loads(config_file.read_text())
            if isinstance(loaded, dict):
                existing = loaded
        except (OSError, json.JSONDecodeError):
            existing = {}
        merged = {
            **existing,
            "to_address": self.to_address,
            "from_address": self.from_address,
            "smtp_host": self.smtp_host,
            "smtp_port": self.smtp_port,
            "smtp_user": self.smtp_user,
            "times_per_day": list(self.times_per_day),
        }
        atomic_write_json(config_file, merged)
        return config_file


# --- digest ---------------------------------------------------------------

@dataclass
class Digest:
    """A digest: counts + top 3 actions + follow-up reminders only."""

    date: str
    new_high_fit_roles: int
    pending_approvals: int
    quiet_follow_ups: int
    total_tracked: int
    top_actions: list[str] = field(default_factory=list)
    quiet_items: list[dict] = field(default_factory=list)
    high_fit_items: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "date": self.date,
            "kind": "digest",
            "new_high_fit_roles": self.new_high_fit_roles,
            "pending_approvals": self.pending_approvals,
            "quiet_follow_ups": self.quiet_follow_ups,
            "total_tracked": self.total_tracked,
            "top_actions": list(self.top_actions),
            "quiet_items": list(self.quiet_items),
            "high_fit_items": list(self.high_fit_items),
        }

    def to_text(self) -> str:
        """Templated text email. Deterministic, no LLM, no full report:
        only counts, the top 3 actions, and the quiet follow-up list."""
        lines = [
            f"HireMeOrElse digest — {self.date}",
            "",
            f"New high-fit roles: {self.new_high_fit_roles}",
            f"Pending approvals: {self.pending_approvals}",
            f"Follow-ups due (quiet 7+ days): {self.quiet_follow_ups}",
            f"Total tracked: {self.total_tracked}",
            "",
            "Top actions:",
        ]
        if self.top_actions:
            for i, action in enumerate(self.top_actions, 1):
                lines.append(f"  {i}. {action}")
        else:
            lines.append("  Nothing needs your attention right now.")
        if self.quiet_items:
            lines.append("")
            lines.append("Follow-up reminders (quiet 7+ days — draft only, nothing sent):")
            for item in self.quiet_items:
                lines.append(
                    f"  - {item['company']} — {item['title']} "
                    f"(applied {item['date_applied']}, quiet {item['days_quiet']}d)"
                )
        if self.high_fit_items:
            lines.append("")
            lines.append("New high-fit roles (top 3):")
            for item in self.high_fit_items:
                lines.append(
                    f"  - {item['company']} — {item['title']} "
                    f"(fit {item['fit_score']})"
                )
        lines.append("")
        lines.append("Open HireMeOrElse to review. Nothing was sent on your behalf.")
        return "\n".join(lines)


def _fit_total(row: dict) -> float | None:
    """Fit total for a tracker row: assessment_json.fit.total, else
    the stored fit_score column value, else None."""
    try:
        assessment = json.loads(row.get("assessment_json") or "{}")
    except json.JSONDecodeError:
        assessment = {}
    if isinstance(assessment, dict):
        fit = assessment.get("fit")
        if isinstance(fit, dict) and fit.get("total") is not None:
            try:
                return float(fit["total"])
            except (TypeError, ValueError):
                pass
    # P0 leads table carries fit_score; the tracker row may mirror it.
    value = row.get("fit_score")
    if value is not None:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
    return None


def build_digest(rows: list[dict], *, today: date | None = None) -> Digest:
    """Build a digest from tracker rows (pure — no I/O, no LLM).

    - new high-fit roles: rows found today (date_found == today)
      with fit >= 76 (the tailor bar).
    - pending approvals: rows with status "Awaiting Approval".
    - quiet follow-ups: rows with status "Submitted", last_update
      7+ days ago (PRD §11 reminder window; drafts are a separate
      10-day rule in followups.py).
    - top 3 actions: pending approvals first, then new high-fit
      roles, then the oldest quiet follow-up — at most 3, each a
      one-line count or single-item pointer, never a full listing.
    """
    today = today or date.today()
    today_text = today.isoformat()
    pending = [r for r in rows if r.get("status") == "Awaiting Approval"]
    new_high_fit = []
    for row in rows:
        if row.get("date_found") != today_text:
            continue
        fit = _fit_total(row)
        if fit is not None and fit >= HIGH_FIT_BAR:
            new_high_fit.append(row)
    quiet = []
    for row in rows:
        if row.get("status") != "Submitted":
            continue
        last = row.get("last_update") or row.get("date_applied") or ""
        days = days_since(last, now=today)
        if days is not None and days >= QUIET_REMINDER_DAYS:
            quiet.append((days, row))
    quiet.sort(key=lambda pair: -pair[0])

    actions: list[str] = []
    if pending:
        actions.append(f"Review {len(pending)} pending approval(s).")
    if new_high_fit:
        actions.append(f"Look at {len(new_high_fit)} new high-fit role(s).")
    if quiet:
        oldest = quiet[0][1]
        actions.append(
            f"Follow up with {oldest.get('company', '')} — "
            f"{oldest.get('position_title', '')} "
            f"(quiet {quiet[0][0]}d; draft only, nothing sent)."
        )
    actions = actions[:DIGEST_TOP_ACTIONS]

    return Digest(
        date=today_text,
        new_high_fit_roles=len(new_high_fit),
        pending_approvals=len(pending),
        quiet_follow_ups=len(quiet),
        total_tracked=len(rows),
        top_actions=actions,
        quiet_items=[
            {
                "job_id": row.get("job_id", ""),
                "company": row.get("company", ""),
                "title": row.get("position_title", ""),
                "date_applied": row.get("date_applied", ""),
                "days_quiet": days,
            }
            for days, row in quiet
        ],
        high_fit_items=[
            {
                "job_id": row.get("job_id", ""),
                "company": row.get("company", ""),
                "title": row.get("position_title", ""),
                "fit_score": _fit_total(row),
            }
            for row in new_high_fit[:DIGEST_TOP_ACTIONS]
        ],
    )


# --- sending --------------------------------------------------------------

def render_email(digest: Digest, config: HeartbeatConfig) -> EmailMessage:
    """Render the digest as a plain-text email message."""
    message = EmailMessage()
    message["Subject"] = f"HireMeOrElse digest — {digest.date}"
    message["From"] = config.from_address
    message["To"] = config.to_address
    message.set_content(digest.to_text())
    return message


def send_via_smtp(digest: Digest, config: HeartbeatConfig,
                  smtp_class=smtplib.SMTP) -> dict:
    """Send the digest via SMTP. Credentials from env only.

    ``smtp_class`` is injectable so tests use a fake (no live SMTP in
    tests, ever). Returns ``{"sent": True, "to": ..., "subject": ...}``.
    Raises HeartbeatError when the config is incomplete or SMTP fails.
    """
    if not config.to_address:
        raise HeartbeatError(
            "no recipient configured: set HIREMEORELSE_HEARTBEAT_TO "
            "(or heartbeat.json to_address)"
        )
    if not config.smtp_host:
        raise HeartbeatError(
            "no SMTP host configured: set HIREMEORELSE_SMTP_HOST "
            "(or heartbeat.json smtp_host)"
        )
    message = render_email(digest, config)
    smtp_class = smtp_class or smtplib.SMTP
    try:
        with smtp_class(config.smtp_host, config.smtp_port, timeout=30) as server:
            server.starttls()
            password = config.smtp_password()
            if config.smtp_user and password:
                server.login(config.smtp_user, password)
            elif config.smtp_user and not password:
                raise HeartbeatError(
                    "SMTP user is set but no password: set "
                    "HIREMEORELSE_SMTP_PASSWORD"
                )
            server.send_message(message)
    except HeartbeatError:
        raise
    except (smtplib.SMTPException, OSError) as exc:
        raise HeartbeatError(f"SMTP send failed: {exc}") from exc
    return {"sent": True, "to": config.to_address, "subject": message["Subject"]}


def gmail_api_message(digest: Digest, config: HeartbeatConfig) -> str:
    """Build the exact Gmail API ``users.messages.send`` payload.

    The Gmail API takes a whole RFC 822 message, base64url-encoded,
    as the ``raw`` field. This function builds that string from the
    same :func:`render_email` output SMTP uses — one rendering, two
    transports. Pure: no I/O, no credentials, safe to call in tests.
    Raises HeartbeatError when no recipient is configured.
    """
    if not config.to_address:
        raise HeartbeatError(
            "no recipient configured: set HIREMEORELSE_HEARTBEAT_TO "
            "(or heartbeat.json to_address)"
        )
    raw = render_email(digest, config).as_bytes()
    return base64.urlsafe_b64encode(raw).decode("ascii")


def send_via_gmail_api(digest: Digest, config: HeartbeatConfig,
                       api_sender=None) -> dict:
    """Gmail API send — implemented, test-gated (PRD §11 open item).

    ``api_sender`` is an injectable transport ``fn(raw) -> dict``,
    where ``raw`` is the base64url payload from
    :func:`gmail_api_message` and the return value carries the sent
    message id under ``"id"`` (the shape
    ``users.messages.send`` returns). Tests pass a fake; production
    passes a real sender built on an OAuth access token.

    With no sender this REFUSES with :class:`GmailApiNotVerified`:
    there is no in-app Gmail OAuth client on this machine, so a live
    Gmail API send has not been performed and must not be pretended.
    MVP send is SMTP (:func:`send_via_smtp`). Gmail MCP is not
    implemented at all — it is still Developer Preview.
    """
    if api_sender is None:
        raise GmailApiNotVerified(
            "Gmail API send is not wired to a live sender: no in-app "
            "Gmail OAuth client (client ID/secret + access token for "
            "users.messages.send) exists on this machine. Pass an "
            "api_sender, or use SMTP (send_via_smtp) for the MVP. "
            "The assistant's Gmail connector scope "
            "users.messages.send was verified granted on 7 Dec 2026, "
            "but that is the assistant's connector, not the app's "
            "credential, and a live test send through it needs the "
            "user's explicit go-ahead plus a recipient."
        )
    raw = gmail_api_message(digest, config)
    try:
        sent = api_sender(raw)
    except Exception as exc:  # noqa: BLE001 — surfaced as HeartbeatError
        raise HeartbeatError(f"Gmail API send failed: {exc}") from exc
    message_id = sent.get("id") if isinstance(sent, dict) else None
    return {
        "sent": True,
        "to": config.to_address,
        "subject": f"HireMeOrElse digest — {digest.date}",
        "gmail_message_id": message_id,
    }


def dispatch_digest(store: Store | None = None,
                    config: HeartbeatConfig | None = None,
                    *,
                    dry_run: bool = False,
                    smtp_class=None,
                    today: date | None = None,
                    via: str = "smtp",
                    gmail_api_sender=None,
                    telegram_token: str | None = None,
                    telegram_config=None) -> dict:
    """Build the digest from the tracker and send it (or dry-run it).

    This is the function behind the ``send_heartbeat`` MCP tool and
    the ``heartbeat_cli send`` command — one code path, not two.
    The send is logged to ``heartbeat_log`` when the database exists.
    Returns the digest dict plus ``{"sent": bool, "dry_run": bool,
    "log_id": int|None}``. Never raises for an empty tracker — an
    empty digest ("nothing needs your attention") is still sent.

    ``via`` is ``"smtp"`` (default, MVP), ``"gmail_api"``, or
    ``"telegram"``. The Gmail API route needs ``gmail_api_sender`` —
    without one it refuses (see :func:`send_via_gmail_api`); nothing
    is ever sent through a sender that was not explicitly supplied.
    The Telegram route needs ``telegram_token`` (from the OS keychain
    via the Rust backend, or ``HIREMEORELSE_TELEGRAM_BOT_TOKEN``)
    and ``telegram_config`` (a :class:`hiremeorelse.telegram.
    TelegramConfig`); without a token it refuses — the digest is
    never sent to a chat nobody linked. Each channel is independent:
    sending via Telegram never sends the email too.
    """
    store = store or Store()
    config = config or HeartbeatConfig.from_env_and_file()
    smtp_class = smtp_class or smtplib.SMTP
    digest = build_digest(store.tracker_rows(), today=today)
    result = digest.to_dict()
    if dry_run:
        result["sent"] = False
        result["dry_run"] = True
        result["email_text"] = digest.to_text()
        result["log_id"] = None
        return result
    if via == "smtp":
        send_result = send_via_smtp(digest, config, smtp_class=smtp_class)
    elif via == "gmail_api":
        send_result = send_via_gmail_api(
            digest, config, api_sender=gmail_api_sender)
    elif via == "telegram":
        from hiremeorelse.telegram import (
            TelegramConfig, TelegramError, send_digest_via_telegram)

        tg_config = telegram_config or TelegramConfig.from_file(
            config.data_dir)
        token = telegram_token or os.environ.get(
            "HIREMEORELSE_TELEGRAM_BOT_TOKEN")
        try:
            send_result = send_digest_via_telegram(
                digest, tg_config, token)
        except TelegramError as exc:
            raise HeartbeatError(str(exc)) from exc
        result["sent"] = bool(send_result.get("sent"))
        result["dry_run"] = False
        result["to"] = f"telegram:{send_result.get('chat_id')}"
        result["log_id"] = store.log_heartbeat(
            {
                "new_high_fit_roles": digest.new_high_fit_roles,
                "pending_approvals": digest.pending_approvals,
                "quiet_follow_ups": digest.quiet_follow_ups,
            }
        )
        return result
    else:
        raise HeartbeatError(
            f"unknown send route {via!r}; use 'smtp', 'gmail_api' or 'telegram'"
        )
    log_id = store.log_heartbeat(
        {
            "new_high_fit_roles": digest.new_high_fit_roles,
            "pending_approvals": digest.pending_approvals,
            "quiet_follow_ups": digest.quiet_follow_ups,
        }
    )
    result["sent"] = bool(send_result.get("sent"))
    result["dry_run"] = False
    result["to"] = send_result.get("to")
    result["log_id"] = log_id
    if send_result.get("gmail_message_id") is not None:
        result["gmail_message_id"] = send_result["gmail_message_id"]
    return result
