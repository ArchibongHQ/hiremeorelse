# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Telegram delivery channel. AGPL-3.0.
"""Telegram delivery channel (opt-in, independent of email + notifications).

Sends the same digest and reminder content the email heartbeat carries
— approvals waiting, digest ready, submission result, new matching
role — to the user's own Telegram chat through their own bot, via the
Telegram Bot API (``sendMessage`` / ``getMe`` / ``getUpdates``).

Security rules (the project's established secrets rule):
- The bot token is stored ONLY in the Rust keychain backend, provider
  ``telegram`` (see ``src-tauri/src/keychain.rs``). It NEVER lives in
  SQLite, never in a file, never in logs, never in a message, and the
  frontend never sees it back. The sidecar holds it in process memory
  only — handed over the loopback channel by the Rust backend at link
  time (``telegram_handshake``) or injected as the
  ``HIREMEORELSE_TELEGRAM_BOT_TOKEN`` environment variable when the
  Rust backend spawns the sidecar. A sidecar restart loses the
  in-memory copy; the Rust backend re-injects it from the keychain.
- The chat ID is a setting, not a secret, and lives in
  ``telegram.json`` under the data dir alongside the per-kind toggles.
- Every log line and every error message passes through
  :func:`redact`, so a token can never leak into a log even by
  accident. Message content is counts, role titles, and short
  summaries only — never a secret, never a key, never full CV text.

Fail-closed: a failed send raises :class:`TelegramError` and never
blocks the approval queue, never retries in a tight loop (the client
enforces a minimum gap between sends and an hourly cap), and the
failure is logged with the error — not the token.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from hiremeorelse.atomic import atomic_write_json

# Telegram Bot API (https://core.telegram.org/bots/api). Plain HTTPS
# POSTs with stdlib urllib only — no third-party dependency.
TELEGRAM_API_BASE = "https://api.telegram.org"
ENV_TELEGRAM_BOT_TOKEN = "HIREMEORELSE_TELEGRAM_BOT_TOKEN"

# sendMessage caps a message at 4096 UTF-8 characters.
MAX_MESSAGE_CHARS = 4096
# Fail-closed rate limits: never hammer the Bot API from a retry loop.
MIN_SEND_GAP_SECONDS = 1.0
MAX_SENDS_PER_HOUR = 30

# A Telegram chat ID is an integer (negative for groups). 1-64 chars.
_CHAT_ID_RE = re.compile(r"^-?\d{1,64}$")
# Bot tokens look like 123456789:AAE... — validated loosely here; the
# real check is the getMe call at link time.
_TOKEN_RE = re.compile(r"^\d{1,20}:[A-Za-z0-9_-]{20,}$")


class TelegramError(ValueError):
    """A Telegram operation could not be completed (config, API, or network)."""


def redact(text: str, token: str | None) -> str:
    """Remove every occurrence of ``token`` from ``text``.

    Call this on any string that goes into a log line or an error
    message. With no token it is a no-op.
    """
    if not token or not text:
        return text
    return text.replace(token, "[bot token]")


# --- config -----------------------------------------------------------------

@dataclass
class TelegramConfig:
    """Non-secret Telegram settings (the token is NOT here — see above)."""

    chat_id: str = ""
    enabled: bool = False
    send_digest: bool = True
    send_approvals: bool = True
    send_submissions: bool = True
    send_new_roles: bool = True

    @classmethod
    def from_file(cls, data_dir: str | Path) -> "TelegramConfig":
        """Load ``telegram.json``; a missing or broken file means
        "not linked" — never an exception at load time."""
        path = Path(data_dir).expanduser() / "telegram.json"
        try:
            loaded = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            return cls()
        if not isinstance(loaded, dict):
            return cls()
        return cls(
            chat_id=str(loaded.get("chat_id", "") or ""),
            enabled=bool(loaded.get("enabled", False)),
            send_digest=bool(loaded.get("send_digest", True)),
            send_approvals=bool(loaded.get("send_approvals", True)),
            send_submissions=bool(loaded.get("send_submissions", True)),
            send_new_roles=bool(loaded.get("send_new_roles", True)),
        )

    def save(self, data_dir: str | Path) -> Path:
        """Write the non-secret settings atomically. The token is
        NEVER written here — it lives in the keychain only."""
        path = Path(data_dir).expanduser() / "telegram.json"
        atomic_write_json(path, self.to_dict())
        return path

    def to_dict(self) -> dict:
        return {
            "chat_id": self.chat_id,
            "enabled": self.enabled,
            "send_digest": self.send_digest,
            "send_approvals": self.send_approvals,
            "send_submissions": self.send_submissions,
            "send_new_roles": self.send_new_roles,
        }

    def validate_chat_id(self) -> None:
        """A chat ID must be an integer (negative for groups)."""
        if not _CHAT_ID_RE.fullmatch(self.chat_id or ""):
            raise TelegramError(
                f"bad Telegram chat ID {self.chat_id!r}: expected an "
                "integer (negative for a group chat)"
            )

    def validate_token_shape(self, token: str) -> None:
        """Loose shape check — the real check is getMe at link time."""
        if not _TOKEN_RE.fullmatch(token or ""):
            raise TelegramError(
                "that does not look like a Telegram bot token: "
                "expected digits, a colon, then a long secret "
                "(copy it from @BotFather)"
            )


# --- Bot API client -----------------------------------------------------------

class TelegramClient:
    """Minimal Bot API client (stdlib only).

    ``post`` is injectable so tests use a fake (no live Telegram in
    tests, ever). It takes ``(url, payload_dict)`` and returns the
    decoded JSON ``result`` of a successful call. Rate limits are
    enforced in :meth:`send_message` — a second send inside the gap
    or past the hourly cap raises :class:`TelegramError` instead of
    calling the API.
    """

    def __init__(self, post=None, now=None) -> None:
        self._post = post or _default_post
        self._now = now or time.monotonic
        self._last_send_at: float | None = None
        self._send_times: list[float] = []

    def _api(self, token: str, method: str, payload: dict) -> dict:
        url = f"{TELEGRAM_API_BASE}/bot{token}/{method}"
        try:
            result = self._post(url, payload)
        except Exception as exc:  # noqa: BLE001 — surfaced as TelegramError
            raise TelegramError(
                f"Telegram {method} failed: {redact(str(exc), token)}"
            ) from exc
        if not isinstance(result, dict):
            raise TelegramError(f"Telegram {method} returned an unexpected reply")
        return result

    def get_me(self, token: str) -> dict:
        """Verify a token: returns the bot's ``{id, username, ...}``."""
        return self._api(token, "getMe", {})

    def get_updates(self, token: str) -> list[dict]:
        """Recent updates (used to find a chat ID). Returns the raw list."""
        result = self._api(token, "getUpdates", {"timeout": 0})
        updates = result.get("result", [])
        return updates if isinstance(updates, list) else []

    def send_message(self, token: str, chat_id: str, text: str) -> dict:
        """Send one plain-text message. Rate-limited and fail-closed."""
        if len(text) > MAX_MESSAGE_CHARS:
            text = text[: MAX_MESSAGE_CHARS - 3] + "..."
        now = self._now()
        if self._last_send_at is not None and now - self._last_send_at < MIN_SEND_GAP_SECONDS:
            raise TelegramError(
                "Telegram send refused: too soon after the last send "
                "(rate limit — try again in a moment)"
            )
        self._send_times = [t for t in self._send_times if now - t < 3600]
        if len(self._send_times) >= MAX_SENDS_PER_HOUR:
            raise TelegramError(
                "Telegram send refused: hourly send cap reached "
                f"({MAX_SENDS_PER_HOUR}/hour)"
            )
        result = self._api(token, "sendMessage",
                           {"chat_id": chat_id, "text": text})
        self._last_send_at = now
        self._send_times.append(now)
        return result


def _default_post(url: str, payload: dict) -> dict:
    """Real Bot API POST (stdlib urllib). The token is in the URL —
    never log ``url``; errors are redacted by the caller."""
    data = urllib.parse.urlencode(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise TelegramError(f"Telegram API error {exc.code}: {detail}") from exc
    except OSError as exc:
        raise TelegramError(f"Telegram request failed: {exc}") from exc
    if not body.get("ok"):
        raise TelegramError(
            f"Telegram API refused: {body.get('description', 'unknown error')}"
        )
    return body.get("result", {})


def parse_chat_ids(updates: list[dict]) -> list[dict]:
    """Extract unique chats from getUpdates results.

    Each entry: ``{"chat_id": str, "title": str}`` where the title is
    the username, first name, or group title — whichever the update
    carries. Used by the setup guide's "find your chat ID" step.
    """
    seen: dict[str, dict] = {}
    for update in updates or []:
        message = update.get("message") or update.get("channel_post") or {}
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        if chat_id is None:
            continue
        key = str(chat_id)
        if key in seen:
            continue
        title = (
            chat.get("title")
            or chat.get("username")
            or chat.get("first_name")
            or ""
        )
        seen[key] = {"chat_id": key, "title": title}
    return list(seen.values())


# --- message rendering --------------------------------------------------------
# Same content as the email digest (heartbeat.build_digest) — counts,
# role titles, short summaries only. Never a secret, never a key,
# never full CV text. The token is never passed to these functions.

def render_digest_message(digest) -> str:
    """Plain-text Telegram version of a heartbeat digest."""
    lines = [
        f"HireMeOrElse digest — {digest.date}",
        "",
        f"New high-fit roles: {digest.new_high_fit_roles}",
        f"Pending approvals: {digest.pending_approvals}",
        f"Follow-ups due (quiet 7+ days): {digest.quiet_follow_ups}",
        f"Total tracked: {digest.total_tracked}",
        "",
        "Top actions:",
    ]
    if digest.top_actions:
        for i, action in enumerate(digest.top_actions, 1):
            lines.append(f"  {i}. {action}")
    else:
        lines.append("  Nothing needs your attention right now.")
    lines.append("")
    lines.append("Open HireMeOrElse to review. Nothing was sent on your behalf.")
    return "\n".join(lines)


def render_reminder(kind: str, payload: dict) -> str:
    """One reminder message. ``kind`` is approvals | submissions |
    new_roles. ``payload`` carries counts and titles only."""
    if kind == "approvals":
        count = int(payload.get("pending_approvals", 0))
        oldest = payload.get("oldest_waiting_days")
        text = f"HireMeOrElse: {count} approval(s) waiting for you."
        if oldest is not None:
            text += f" The oldest has waited {oldest} day(s)."
        return text + " Open the app to review — nothing is submitted until you approve it."
    if kind == "submissions":
        company = payload.get("company", "")
        title = payload.get("title", "")
        outcome = payload.get("outcome", "submitted")
        return (
            f"HireMeOrElse: application {outcome} — {company} — {title}. "
            "See the tracker for the receipt."
        )
    if kind == "new_roles":
        count = int(payload.get("new_high_fit_roles", 0))
        top = payload.get("top_role") or {}
        text = f"HireMeOrElse: {count} new high-fit role(s) found."
        if top.get("company") and top.get("title"):
            text += f" Top match: {top['company']} — {top['title']}."
        return text
    raise TelegramError(f"unknown reminder kind {kind!r}")


# --- sending ------------------------------------------------------------------

def require_linked(config: TelegramConfig, token: str | None) -> None:
    """Fail closed: sending needs a linked bot AND an enabled channel."""
    if not token:
        raise TelegramError(
            "Telegram is not linked: add your bot in Settings first "
            "(tap the ? next to Telegram for the setup guide)"
        )
    if not config.enabled:
        raise TelegramError("Telegram messages are turned off in Settings")
    config.validate_chat_id()


def send_digest_via_telegram(digest, config: TelegramConfig,
                             token: str | None,
                             client: TelegramClient | None = None) -> dict:
    """Send one digest to Telegram. Returns ``{"sent": True, ...}``.

    Refuses (TelegramError) when the channel is off, unlinked, or the
    digest toggle is off. Never raises for an empty digest — an empty
    digest ("nothing needs your attention") is still sent.
    """
    require_linked(config, token)
    if not config.send_digest:
        raise TelegramError("digest messages are turned off in Settings")
    client = client or TelegramClient()
    text = render_digest_message(digest)
    assert token is not None  # require_linked proved it
    sent = client.send_message(token, config.chat_id, text)
    return {
        "sent": True,
        "chat_id": config.chat_id,
        "telegram_message_id": sent.get("message_id"),
    }


def send_reminder_via_telegram(kind: str, payload: dict,
                               config: TelegramConfig,
                               token: str | None,
                               client: TelegramClient | None = None) -> dict:
    """Send one reminder to Telegram. The per-kind toggle gates it."""
    require_linked(config, token)
    toggle = {
        "approvals": config.send_approvals,
        "submissions": config.send_submissions,
        "new_roles": config.send_new_roles,
    }.get(kind)
    if toggle is None:
        raise TelegramError(f"unknown reminder kind {kind!r}")
    if not toggle:
        raise TelegramError(f"{kind} reminders are turned off in Settings")
    client = client or TelegramClient()
    text = render_reminder(kind, payload)
    assert token is not None  # require_linked proved it
    sent = client.send_message(token, config.chat_id, text)
    return {
        "sent": True,
        "kind": kind,
        "chat_id": config.chat_id,
        "telegram_message_id": sent.get("message_id"),
    }
