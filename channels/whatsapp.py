# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — WhatsApp delivery channel (Cloud API). AGPL-3.0.
"""WhatsApp delivery via the official WhatsApp Business Cloud API.

Research (verified 7 Dec 2026 against Meta's own docs and three
independent guides — see docs/whatsapp-channel.md for sources):

- The Cloud API is the ONLY supported route. The legacy On-Premises
  API's last supported client expired 23 Oct 2025. Unofficial client
  libraries and phone automation violate WhatsApp's terms and can get
  the number banned — this module uses the Cloud API and nothing else.
- Setup the user must do in Meta's dashboard: a Meta Business
  portfolio, a Meta app (Business type) with the WhatsApp product, a
  phone number (Meta provisions a free test number), the Phone Number
  ID + Messaging account ID, and a permanent System User access token
  (the dashboard's temporary token expires in under 24 hours and is
  testing-only). Business verification is NOT required to start — a
  new portfolio can reach 250 unique users a day — but it raises the
  limits.
- Business-initiated messages MUST be approved templates (Meta
  reviews them, up to 24 hours). Free-form messages are allowed ONLY
  inside the 24-hour customer service window, which opens when the
  user messages the business. Meta's own pricing docs: "Non-template
  messages can only be sent in an open 24-hour customer service
  window... non-template messages cannot be used to reach out to
  users." This desktop app has no inbound webhook (no public HTTPS
  endpoint), so the sidecar can NEVER know whether a window is open.
  The channel therefore sends templates ONLY. There is no free-form
  send function in this module — that is deliberate, not missing.
- Pricing (Meta, per delivered message since 1 Jul 2025; only
  delivered messages are charged): 1,000 free service messages a
  month per number; beyond that, and for utility templates, the
  per-message utility rate applies (Nigeria: $0.0067 per delivered
  utility message on the rate card effective 1 Oct 2026 — about $1 a
  month at 5 digests a day). Rates change only on quarter days; check
  Meta's rate card before quoting a cost.
- The test message uses Meta's pre-approved ``hello_world`` template,
  which every new account already has — it works before the user
  creates any template of their own. Scheduled digests use the
  configured utility template (default ``hiremeorelse_digest``),
  which the user must create and get approved in the dashboard; until
  then the send refuses with a clear error naming the missing piece.

Secrets: the access token comes from the environment only
(``HIREMEORELSE_WHATSAPP_TOKEN``) — never from a file, never in
chat, never in code, never in a log. The desktop shell stores the
token the user types in Settings in the Rust keychain (provider
``whatsapp``) and hands it to the sidecar child through its
environment at spawn (see src-tauri/src/sidecar.rs) — the same
pattern as the other keys. Non-secrets (phone number ID, recipient,
template name, toggles) live in ``whatsapp.json`` under the data
dir, written atomically, exactly like ``heartbeat.json``.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from hiremeorelse.atomic import atomic_write_json

# --- Cloud API constants --------------------------------------------------
# Graph API version pinned to the version in Meta's current examples
# (v27.0 as of Nov 2026). Pin it: an unpinned version silently moves.
GRAPH_API_VERSION = "v27.0"
GRAPH_API_BASE = "https://graph.facebook.com"
REQUEST_TIMEOUT_SECONDS = 30

# Template names. hello_world is pre-approved on every new account —
# the test message uses it so linking works before the user creates
# any template of their own. Digests use the user's own utility
# template, which they must create and get approved (see SETUP_GUIDE).
TEST_TEMPLATE_NAME = "hello_world"
DEFAULT_TEMPLATE_NAME = "hiremeorelse_digest"

# WhatsApp template body parameters are capped (1024 chars per
# parameter on Meta's side); the digest is truncated to fit, with an
# ellipsis, rather than failing the send.
MAX_BODY_CHARS = 1000

# Rate limits (this app's own guard, far below Meta's 80 msg/s):
# at most one send a minute, at most 20 an hour. A digest schedule
# is 1–5 sends a day, so these never bite legitimate use — they exist
# so a bug or a stuck scheduler cannot spray messages.
MIN_SEND_INTERVAL_SECONDS = 60
MAX_SENDS_PER_HOUR = 20

# Env vars — the ONLY place secrets live.
ENV_WHATSAPP_TOKEN = "HIREMEORELSE_WHATSAPP_TOKEN"
ENV_WHATSAPP_PHONE_NUMBER_ID = "HIREMEORELSE_WHATSAPP_PHONE_NUMBER_ID"
ENV_WHATSAPP_TO = "HIREMEORELSE_WHATSAPP_TO"
ENV_WHATSAPP_TEMPLATE = "HIREMEORELSE_WHATSAPP_TEMPLATE"

_E164_RE = re.compile(r"^\+?[1-9]\d{7,14}$")
_PHONE_NUMBER_ID_RE = re.compile(r"^\d{1,64}$")
_TEMPLATE_NAME_RE = re.compile(r"^[a-z0-9_]{1,512}$")


class WhatsAppError(ValueError):
    """A WhatsApp send failed (config, validation, or Meta's API)."""


class WhatsAppNotConfigured(WhatsAppError):
    """The channel is off or missing a piece — nothing was sent."""


SETUP_GUIDE = """Linking WhatsApp — what you need to do (about 15 minutes,
once). WhatsApp is stricter than Telegram: Meta only lets a business
message people through its official Cloud API, and it charges per
delivered message.

1. Create a Meta Business portfolio at business.facebook.com
   (free; it is Meta's account for a business). You do not need a
   registered company to start — a portfolio for yourself is fine —
   but business verification raises your sending limits later.
2. At developers.facebook.com, create an app (type: Business) and
   add the WhatsApp product. Meta gives you a free test phone number
   on the spot.
3. On the WhatsApp > API Setup page, copy two numbers: the Phone
   Number ID (the numeric ID of the sender number — NOT the phone
   number itself) and the Messaging account ID. Paste the Phone
   Number ID into HireMeOrElse below.
4. Still on API Setup, click Generate access token and send yourself
   the hello_world test message. That token expires in under 24
   hours — it is for testing only. For the app to keep working, make
   a permanent one: Business Settings > System users > Add a system
   user, give it your app (Manage app) and your WhatsApp account
   (Manage WhatsApp Business accounts), then Generate token with
   whatsapp_business_messaging, whatsapp_business_management and
   business_management. Paste that token into HireMeOrElse — it is
   stored in your OS keychain, never in a file.
5. Add your own phone number as the recipient below (international
   format, e.g. +2348012345678). The test number can only message
   numbers you verify in the dashboard.
6. Tap Link, then Send test message. You should get hello_world on
   your phone.
7. For the daily digests you need your own template: in the
   dashboard, create a Utility template called hiremeorelse_digest
   with one body variable, e.g. body "{{1}}", and wait for Meta to
   approve it (up to 24 hours). Until it is approved, digests refuse
   to send and say so — the test message still works, because
   hello_world is pre-approved.

Costs and limits, honestly (Meta's rate card, effective 1 Oct 2026):
- Meta charges per DELIVERED message, by category and by the
  recipient's country. A utility message to a Nigerian number is
  $0.0067 — about $1 a month at 5 digests a day.
- The first 1,000 service messages a month per number are free.
  Service messages are replies inside the 24-hour window; digests
  are template messages, so they are charged from the first one.
- A new, unverified portfolio can reach 250 different people a day
  with templates. You are messaging one person (yourself), so the
  cap never bites here.
- Rule that shapes this whole channel: Meta only allows free-form
  messages inside the 24-hour window after the other person messages
  you. Digests are sent on a schedule, not as replies, so they MUST
  be templates. That is why HireMeOrElse never sends free-form
  WhatsApp messages — it is Meta's rule, not a missing feature.
- Never use unofficial WhatsApp libraries or phone automation to get
  around this: they violate WhatsApp's terms and can get the number
  banned.
"""


def validate_e164(value) -> str:
    """Validate an E.164 recipient number; return digits without '+'.

    Accepts an optional leading '+'. Rejects national format (a
    leading 0 is a trunk prefix, not E.164), spaces, dashes, and
    anything that is not 8–15 digits starting with a non-zero digit.
    """
    if not isinstance(value, str):
        raise WhatsAppError(
            f"bad WhatsApp recipient {value!r}: use international "
            "format, e.g. +2348012345678")
    cleaned = value.strip()
    if not _E164_RE.match(cleaned):
        raise WhatsAppError(
            f"bad WhatsApp recipient {value!r}: use international "
            "format, e.g. +2348012345678 (digits only, no spaces or "
            "dashes, no leading 0)")
    return cleaned.lstrip("+")


def validate_phone_number_id(value) -> str:
    """Validate the Meta Phone Number ID (digits only, not a phone number)."""
    if not isinstance(value, str) or not _PHONE_NUMBER_ID_RE.match(value.strip()):
        raise WhatsAppError(
            f"bad WhatsApp Phone Number ID {value!r}: it is the numeric "
            "ID from API Setup, not the phone number itself")
    return value.strip()


def validate_template_name(value) -> str:
    """Validate a template name (Meta: lowercase letters, digits, _)."""
    if not isinstance(value, str) or not _TEMPLATE_NAME_RE.match(value):
        raise WhatsAppError(
            f"bad WhatsApp template name {value!r}: lowercase letters, "
            "digits and _ only, e.g. hiremeorelse_digest")
    return value


@dataclass
class WhatsAppConfig:
    """Non-secret WhatsApp settings (the token lives in env only).

    ``enabled`` is the master switch: every reminder type is gated
    behind it, so the channel is opt-in once and each type can then
    be silenced individually. Env vars win over the file for every
    field they set; the token is read from the env var ONLY.
    """

    enabled: bool = False
    phone_number_id: str = ""
    recipient: str = ""
    template_name: str = DEFAULT_TEMPLATE_NAME
    test_template_name: str = TEST_TEMPLATE_NAME
    notify_digest: bool = True
    notify_approvals: bool = True
    notify_submission: bool = True
    notify_new_role: bool = True
    data_dir: str = "~/.hiremeorelse"

    @classmethod
    def from_env_and_file(cls, data_dir: str | Path | None = None) -> "WhatsAppConfig":
        """Load settings: JSON file ``whatsapp.json`` under the data
        dir for non-secrets, env vars for everything sensitive (and
        for non-secrets when set)."""
        data_dir = Path(data_dir).expanduser() if data_dir else Path("~/.hiremeorelse").expanduser()
        cfg: dict = {}
        config_file = data_dir / "whatsapp.json"
        try:
            loaded = json.loads(config_file.read_text())
            if isinstance(loaded, dict):
                cfg = loaded
        except (OSError, json.JSONDecodeError):
            cfg = {}
        enabled_env = os.environ.get("HIREMEORELSE_WHATSAPP_ENABLED")
        if enabled_env is not None:
            enabled = enabled_env.strip().lower() in ("1", "true", "yes", "on")
        else:
            enabled = bool(cfg.get("enabled", False))
        return cls(
            enabled=enabled,
            phone_number_id=os.environ.get(
                ENV_WHATSAPP_PHONE_NUMBER_ID, cfg.get("phone_number_id", "")),
            recipient=os.environ.get(ENV_WHATSAPP_TO, cfg.get("recipient", "")),
            template_name=os.environ.get(
                ENV_WHATSAPP_TEMPLATE, cfg.get("template_name", DEFAULT_TEMPLATE_NAME)),
            test_template_name=cfg.get("test_template_name", TEST_TEMPLATE_NAME),
            notify_digest=bool(cfg.get("notify_digest", True)),
            notify_approvals=bool(cfg.get("notify_approvals", True)),
            notify_submission=bool(cfg.get("notify_submission", True)),
            notify_new_role=bool(cfg.get("notify_new_role", True)),
            data_dir=str(data_dir),
        )

    def token(self) -> str:
        """Access token — env var only, never from a file."""
        return os.environ.get(ENV_WHATSAPP_TOKEN, "")

    def token_present(self) -> bool:
        return bool(self.token())

    def validate(self) -> None:
        """Validate the non-secret fields (raises WhatsAppError)."""
        if self.phone_number_id:
            validate_phone_number_id(self.phone_number_id)
        if self.recipient:
            validate_e164(self.recipient)
        validate_template_name(self.template_name)
        validate_template_name(self.test_template_name)

    def save(self) -> Path:
        """Write the non-secret settings to ``whatsapp.json``.

        Atomic write; preserves fields already in the file. The
        access token is NEVER written here — it lives in the
        environment (desktop: handed to the sidecar from the Rust
        keychain at spawn) only.
        """
        self.validate()
        data_dir = Path(self.data_dir).expanduser()
        data_dir.mkdir(parents=True, exist_ok=True)
        config_file = data_dir / "whatsapp.json"
        existing: dict = {}
        try:
            loaded = json.loads(config_file.read_text())
            if isinstance(loaded, dict):
                existing = loaded
        except (OSError, json.JSONDecodeError):
            existing = {}
        merged = {
            **existing,
            "enabled": self.enabled,
            "phone_number_id": self.phone_number_id,
            "recipient": self.recipient,
            "template_name": self.template_name,
            "test_template_name": self.test_template_name,
            "notify_digest": self.notify_digest,
            "notify_approvals": self.notify_approvals,
            "notify_submission": self.notify_submission,
            "notify_new_role": self.notify_new_role,
        }
        atomic_write_json(config_file, merged)
        return config_file

    def to_dict(self) -> dict:
        """Public status shape: presence flags only, never the token."""
        missing = setup_state(self)["missing"]
        return {
            "enabled": self.enabled,
            "phone_number_id": self.phone_number_id,
            "recipient": self.recipient,
            "template_name": self.template_name,
            "test_template_name": self.test_template_name,
            "notify_digest": self.notify_digest,
            "notify_approvals": self.notify_approvals,
            "notify_submission": self.notify_submission,
            "notify_new_role": self.notify_new_role,
            "token_present": self.token_present(),
            "ready": not missing,
            "missing": missing,
            "setup_guide": SETUP_GUIDE,
        }


def setup_state(config: WhatsAppConfig) -> dict:
    """What is still missing before the channel can send anything.

    Returns ``{"ready": bool, "missing": [str, ...], "setup_guide": str}``.
    Business verification is deliberately NOT in the missing list:
    Meta lets a new portfolio send (250 unique users a day), so it is
    not a blocker for messaging yourself — the guide mentions it as
    the way to raise limits.
    """
    missing: list[str] = []
    if not config.enabled:
        missing.append("channel is off: turn on WhatsApp in Settings")
    if not config.token_present():
        missing.append(
            "access token: set HIREMEORELSE_WHATSAPP_TOKEN "
            "(desktop: paste the permanent System User token in Settings)")
    if not config.phone_number_id:
        missing.append(
            "Phone Number ID: copy it from WhatsApp > API Setup "
            "(the numeric ID, not the phone number itself)")
    if not config.recipient:
        missing.append(
            "recipient: your own WhatsApp number in international "
            "format, e.g. +2348012345678")
    return {"ready": not missing, "missing": missing, "setup_guide": SETUP_GUIDE}


# --- payload ---------------------------------------------------------------

def build_template_payload(recipient: str, template_name: str,
                           body_text: str | None = None) -> dict:
    """Build a Cloud API template-message payload.

    ``body_text`` becomes the single ``{{1}}`` body parameter, cut to
    Meta's parameter limit. With no body text the template is sent
    bare (that is how ``hello_world`` works — it takes no parameters).
    The payload never contains a token: auth travels in the header.
    """
    to = validate_e164(recipient)
    name = validate_template_name(template_name)
    template: dict = {
        "name": name,
        "language": {"code": "en_US"},
    }
    if body_text is not None:
        text = body_text[:MAX_BODY_CHARS - 1] + "…" \
            if len(body_text) > MAX_BODY_CHARS else body_text
        template["components"] = [{
            "type": "body",
            "parameters": [{"type": "text", "text": text}],
        }]
    return {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "template",
        "template": template,
    }


# --- transport ---------------------------------------------------------------

def _default_transport(url: str, payload: dict, headers: dict) -> tuple[int, dict]:
    """POST JSON to the Graph API with urllib (stdlib only).

    Returns ``(status, parsed_json)``. Raises WhatsAppError on
    transport failure — the caller never retries (one attempt per
    send; the next scheduled digest is the retry).
    """
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={**headers, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read() or b"{}")
        except (ValueError, OSError):
            body = {}
        err = body.get("error", {}) if isinstance(body, dict) else {}
        raise WhatsAppError(
            f"WhatsApp send failed (HTTP {exc.code}): "
            f"{err.get('message', 'no detail from Meta')} "
            f"(Meta error code {err.get('code', 'unknown')})"
        ) from exc
    except (urllib.error.URLError, OSError) as exc:
        raise WhatsAppError(f"WhatsApp send failed: {exc}") from exc


class _RateLimiter:
    """One send a minute, at most 20 an hour (in-process guard).

    ``clock`` is injectable (``time.monotonic`` by default) so tests
    control time. Exceeding the limit refuses — it never queues.
    """

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._sent_at: list[float] = []

    def check(self) -> None:
        now = self._clock()
        self._sent_at = [t for t in self._sent_at if now - t < 3600]
        if self._sent_at and now - self._sent_at[-1] < MIN_SEND_INTERVAL_SECONDS:
            raise WhatsAppError(
                "WhatsApp rate limit: at most one message a minute — "
                "try again shortly")
        if len(self._sent_at) >= MAX_SENDS_PER_HOUR:
            raise WhatsAppError(
                "WhatsApp rate limit: at most 20 messages an hour")
        self._sent_at.append(now)


# One limiter per process: the guard is about the process's own sends,
# not per config object.
_DEFAULT_LIMITER = _RateLimiter()


def _require_ready(config: WhatsAppConfig, *, kind: str) -> None:
    """Refuse (before any network call) unless the channel can send."""
    if not config.enabled:
        raise WhatsAppNotConfigured(
            f"WhatsApp {kind} not sent: the channel is off — turn on "
            "WhatsApp in Settings")
    state = setup_state(config)
    if state["missing"]:
        raise WhatsAppNotConfigured(
            f"WhatsApp {kind} not sent: " + "; ".join(state["missing"]))


def send_template_message(config: WhatsAppConfig, *, body_text: str | None = None,
                          template_name: str | None = None,
                          transport=None, limiter=None) -> dict:
    """Send one template message. Returns ``{"sent": True, "message_id": ...}``.

    ``transport`` is injectable ``fn(url, payload, headers) ->
    (status, body)``; tests pass a fake, production uses the Graph
    API. ``limiter`` is injectable for tests; the default is the
    process-wide limiter. One attempt only — no retry loop.
    """
    _require_ready(config, kind="message")
    name = validate_template_name(template_name or config.template_name)
    payload = build_template_payload(
        config.recipient, name, body_text=body_text)
    url = (f"{GRAPH_API_BASE}/{GRAPH_API_VERSION}/"
           f"{validate_phone_number_id(config.phone_number_id)}/messages")
    headers = {"Authorization": f"Bearer {config.token()}"}
    (limiter or _DEFAULT_LIMITER).check()
    send = transport or _default_transport
    try:
        status, body = send(url, payload, headers)
    except WhatsAppError:
        raise
    except Exception as exc:  # noqa: BLE001 — surfaced as WhatsAppError
        raise WhatsAppError(f"WhatsApp send failed: {exc}") from exc
    if status < 200 or status >= 300:
        err = body.get("error", {}) if isinstance(body, dict) else {}
        raise WhatsAppError(
            f"WhatsApp send failed (HTTP {status}): "
            f"{err.get('message', 'no detail from Meta')} "
            f"(Meta error code {err.get('code', 'unknown')})")
    messages = body.get("messages", []) if isinstance(body, dict) else []
    message_id = messages[0].get("id") if messages else None
    return {"sent": True, "message_id": message_id,
            "template": name, "to": payload["to"]}


def send_test_message(config: WhatsAppConfig, *, transport=None,
                      limiter=None) -> dict:
    """Send the pre-approved ``hello_world`` template (link check).

    Works on a fresh account before the user creates any template of
    their own — that is the point of the test: it proves the token,
    the Phone Number ID, and the recipient all work.
    """
    return send_template_message(
        config, body_text=None,
        template_name=config.test_template_name,
        transport=transport, limiter=limiter)


def send_digest_via_whatsapp(digest, config: WhatsAppConfig, *,
                             transport=None, limiter=None) -> dict:
    """Send a digest as the user's own utility template.

    The body is the digest text (counts + top 3 actions + role
    titles, never a full report, never CV text), cut to Meta's
    parameter limit. Refuses when the digest toggle is off. Always a
    template — never free-form: without an inbound webhook the
    sidecar can never know whether Meta's 24-hour window is open.
    """
    if not config.notify_digest:
        raise WhatsAppNotConfigured(
            "WhatsApp digest not sent: digest notifications are off "
            "in the WhatsApp settings")
    return send_template_message(
        config, body_text=digest.to_text(),
        template_name=config.template_name,
        transport=transport, limiter=limiter)
