# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — native desktop notifications. AGPL-3.0.
"""Reminder scheduler: decides what is due, never delivers it.

Delivery is the Tauri notification plugin's job (the React frontend
calls it); this module only decides, with an injected clock so tests
never wait on a real schedule.

Content rule, enforced by construction: titles and bodies are built
from counts and role titles only. No secrets, keys, CV text, or
cover letters ever reach a notification.
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, time as dtime, timedelta
from pathlib import Path

from hiremeorelse.atomic import atomic_write_json

KINDS = ("approvals", "digest", "submitted", "new_roles", "test")

DEFAULT_QUIET_START = "22:00"
DEFAULT_QUIET_END = "07:00"

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

# A digest/approvals event re-fires only when its content changes,
# or after this long with the same content (a daily nudge, not a
# per-poll repeat).
REFIRE_AFTER = timedelta(hours=24)

# At most this many role titles in one "new roles" body.
MAX_TITLES_IN_BODY = 3


class NotificationError(ValueError):
    """A notification setting or event is invalid."""


def _parse_hhmm(value: str, name: str) -> dtime:
    if not isinstance(value, str) or not _TIME_RE.match(value):
        raise NotificationError(f"{name} must be HH:MM, got {value!r}")
    hour, minute = value.split(":")
    return dtime(int(hour), int(minute))


@dataclass(frozen=True)
class NotificationSettings:
    """Opt-in notification preferences. Everything defaults OFF."""

    enabled: bool = False
    approvals: bool = False
    digest: bool = False
    submitted: bool = False
    new_roles: bool = False
    quiet_start: str = DEFAULT_QUIET_START
    quiet_end: str = DEFAULT_QUIET_END

    @classmethod
    def from_dict(cls, data: dict | None) -> "NotificationSettings":
        """Build from a plain dict; unknown keys are rejected."""
        data = dict(data or {})
        known = set(cls.__dataclass_fields__)
        unknown = set(data) - known
        if unknown:
            raise NotificationError(
                f"unknown notification keys: {sorted(unknown)}")
        return cls(**data)

    def validate(self) -> None:
        for name in ("enabled", "approvals", "digest", "submitted",
                     "new_roles"):
            if not isinstance(getattr(self, name), bool):
                raise NotificationError(f"{name} must be true or false")
        _parse_hhmm(self.quiet_start, "quiet_start")
        _parse_hhmm(self.quiet_end, "quiet_end")

    def __post_init__(self) -> None:
        self.validate()

    def to_dict(self) -> dict:
        return {
            "enabled": self.enabled,
            "approvals": self.approvals,
            "digest": self.digest,
            "submitted": self.submitted,
            "new_roles": self.new_roles,
            "quiet_start": self.quiet_start,
            "quiet_end": self.quiet_end,
        }


@dataclass
class NotificationEvent:
    """One due notification: counts and role titles only."""

    kind: str
    title: str
    body: str
    created_at: str  # ISO datetime
    dedup_key: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:16])

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "body": self.body,
            "created_at": self.created_at,
            "dedup_key": self.dedup_key,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "NotificationEvent":
        return cls(
            kind=str(data["kind"]),
            title=str(data["title"]),
            body=str(data["body"]),
            created_at=str(data["created_at"]),
            dedup_key=str(data.get("dedup_key") or ""),
            id=str(data.get("id") or uuid.uuid4().hex[:16]),
        )


class NotificationStore:
    """Pending events + dedup state, in notifications.json.

    Corrupt or missing file reads as empty — a torn state file must
    never crash the sidecar, and must never re-fire everything.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.pending: list[NotificationEvent] = []
        self.last_fired: dict[str, str] = {}   # kind -> ISO datetime
        self.last_signature: dict[str, str] = {}  # kind -> content signature
        self.fired_slots: list[str] = []  # digest slots, "YYYY-MM-DDTHH:MM"
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        try:
            self.pending = [NotificationEvent.from_dict(e)
                            for e in raw.get("pending", [])
                            if isinstance(e, dict)]
        except (KeyError, TypeError, ValueError):
            self.pending = []
        self.last_fired = {k: str(v) for k, v in
                           raw.get("last_fired", {}).items()
                           if isinstance(k, str)}
        self.last_signature = {k: str(v) for k, v in
                               raw.get("last_signature", {}).items()
                               if isinstance(k, str)}
        self.fired_slots = [str(s) for s in raw.get("fired_slots", [])
                            if isinstance(s, str)]

    def save(self) -> None:
        atomic_write_json(self.path, {
            "pending": [e.to_dict() for e in self.pending],
            "last_fired": self.last_fired,
            "last_signature": self.last_signature,
            "fired_slots": self.fired_slots,
        })

    def add(self, event: NotificationEvent) -> None:
        if any(e.id == event.id for e in self.pending):
            return
        self.pending.append(event)
        self.save()

    def ack(self, event_id: str) -> bool:
        before = len(self.pending)
        self.pending = [e for e in self.pending if e.id != event_id]
        if len(self.pending) != before:
            self.save()
            return True
        return False


class ReminderScheduler:
    """Decides which reminders are due. Clock is injectable for tests."""

    def __init__(self, settings: NotificationSettings,
                 store: NotificationStore,
                 clock=datetime.now):
        settings.validate()
        self.settings = settings
        self.store = store
        self.clock = clock

    # -- quiet hours ------------------------------------------------------
    def in_quiet_hours(self, now: datetime | None = None) -> bool:
        now = now or self.clock()
        start = _parse_hhmm(self.settings.quiet_start, "quiet_start")
        end = _parse_hhmm(self.settings.quiet_end, "quiet_end")
        t = now.time()
        if start <= end:
            return start <= t < end
        # Overnight window, e.g. 22:00-07:00.
        return t >= start or t < end

    # -- scheduled + snapshot checks --------------------------------------
    def check(self, now: datetime | None = None,
              snapshot: dict | None = None,
              times: list[str] | None = None) -> list[NotificationEvent]:
        """Create events for what is newly due. Returns the new events.

        ``snapshot`` is live state: ``pending_approvals`` (int),
        ``submitted_today`` (int), ``manual_today`` (int, submissions
        needing a human), ``new_roles_today`` (list of {"title",
        "company"}). ``times`` is the 1–5×/day schedule (the heartbeat
        times); a digest fires at a slot only when there is something
        to report. Nothing is created while notifications are off,
        during quiet hours, or when the queue is empty.
        """
        now = now or self.clock()
        snapshot = dict(snapshot or {})
        if not self.settings.enabled or self.in_quiet_hours(now):
            return []
        created: list[NotificationEvent] = []

        pending = int(snapshot.get("pending_approvals") or 0)
        submitted = int(snapshot.get("submitted_today") or 0)
        manual = int(snapshot.get("manual_today") or 0)
        new_roles = snapshot.get("new_roles_today") or []

        if self.settings.approvals and pending > 0:
            event = self._maybe_fire(
                now, "approvals", f"{pending}",
                "Applications waiting for approval",
                f"{pending} application{'s' if pending != 1 else ''} "
                "waiting for your review. Open Approvals to decide.")
            if event:
                created.append(event)

        if self.settings.submitted and (submitted > 0 or manual > 0):
            signature = f"{submitted}/{manual}"
            parts = []
            if submitted:
                parts.append(f"{submitted} submitted")
            if manual:
                parts.append(f"{manual} need manual submission")
            event = self._maybe_fire(
                now, "submitted", signature,
                "Submission update",
                f"Today: {', '.join(parts)}.")
            if event:
                created.append(event)

        if self.settings.new_roles and new_roles:
            titles = [f"{r.get('title', '')} at {r.get('company', '')}"
                      for r in new_roles[:MAX_TITLES_IN_BODY]]
            signature = "|".join(sorted(
                f"{r.get('title', '')}@{r.get('company', '')}"
                for r in new_roles))
            body = ("New matching roles: " + "; ".join(titles)
                    + (f" and {len(new_roles) - MAX_TITLES_IN_BODY} more"
                       if len(new_roles) > MAX_TITLES_IN_BODY else "")
                    + ".")
            event = self._maybe_fire(now, "new_roles", signature,
                                     "New roles found", body)
            if event:
                created.append(event)

        if self.settings.digest and times:
            for slot_time in times:
                try:
                    slot_hour, slot_minute = slot_time.split(":")
                    slot_dt = now.replace(hour=int(slot_hour),
                                          minute=int(slot_minute),
                                          second=0, microsecond=0)
                except ValueError:
                    continue
                slot_key = slot_dt.strftime("%Y-%m-%dT%H:%M")
                # Fire once per slot, only at/after the slot time, and
                # only when there is something to report.
                if (slot_dt <= now and slot_key not in self.store.fired_slots
                        and (pending > 0 or submitted > 0 or new_roles)):
                    self.store.fired_slots.append(slot_key)
                    self.store.save()
                    created.append(self._new_event(
                        now, "digest", slot_key,
                        "Your HireMeOrElse digest is ready",
                        self._digest_body(pending, submitted, new_roles)))
        return created

    def _digest_body(self, pending: int, submitted: int,
                     new_roles: list) -> str:
        parts = []
        if pending:
            parts.append(f"{pending} waiting for approval")
        if submitted:
            parts.append(f"{submitted} submitted today")
        if new_roles:
            parts.append(f"{len(new_roles)} new matching role"
                         f"{'s' if len(new_roles) != 1 else ''}")
        return "Today: " + ", ".join(parts) + "."

    def _maybe_fire(self, now: datetime, kind: str, signature: str,
                    title: str, body: str) -> NotificationEvent | None:
        """Fire when the content changed, or 24h since the last fire."""
        last_sig = self.store.last_signature.get(kind)
        last_at = self.store.last_fired.get(kind)
        if last_sig == signature and last_at:
            try:
                if now - datetime.fromisoformat(last_at) < REFIRE_AFTER:
                    return None
            except ValueError:
                pass
        self.store.last_signature[kind] = signature
        self.store.last_fired[kind] = now.isoformat()
        event = self._new_event(now, kind, signature, title, body)
        self.store.save()
        return event

    def _new_event(self, now: datetime, kind: str, dedup_key: str,
                   title: str, body: str) -> NotificationEvent:
        event = NotificationEvent(
            kind=kind, title=title, body=body,
            created_at=now.isoformat(), dedup_key=dedup_key)
        self.store.add(event)
        return event

    # -- delivery ---------------------------------------------------------
    def due(self, now: datetime | None = None) -> list[NotificationEvent]:
        """Pending events, withheld during quiet hours.

        A test event is explicit and immediate: it is delivered even
        in quiet hours, so "Send test notification" proves the channel
        whenever the user taps it.
        """
        now = now or self.clock()
        if self.in_quiet_hours(now):
            return [e for e in self.store.pending if e.kind == "test"]
        return list(self.store.pending)

    def test_event(self, now: datetime | None = None) -> NotificationEvent:
        """One immediate test notification. Explicit user action: it
        bypasses the master switch and the per-type toggles, and is
        delivered even in quiet hours."""
        now = now or self.clock()
        return self._new_event(
            now, "test", f"test-{now.isoformat()}",
            "HireMeOrElse test notification",
            "Desktop notifications are working. "
            "This is only a test — nothing was sent anywhere.")

    def ack(self, event_id: str) -> bool:
        return self.store.ack(event_id)
