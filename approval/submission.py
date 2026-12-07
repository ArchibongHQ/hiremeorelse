# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 3 Approval Interface + Submission Engine. AGPL-3.0.
"""Submission engine (PRD §9; Plan §9, D6).

Autonomy ladder (L1 default; L2/L3 opt-in only):

- **L1 approve-each** — every submission needs an approved card and an
  explicit user confirmation (double opt-in). This is the default.
- **L2 auto-apply above a score on supported ATSs** — only after the
  reliability flag is set (Phase 3 proves Tier A first) AND the user
  opts in explicitly.
- **L3 full autopilot up to the daily cap** — same two gates as L2,
  plus the daily cap (100/day ceiling, never a quota).

Reliability tiers:

- **Tier A — clean automated submit:** Greenhouse, Lever. Via a
  ``BrowserDriver`` (see below). Lever may trigger hCaptcha on
  checkbox/radio clicks — the driver reports it, the engine hands
  off, never bypasses it.
- **Tier B — conditional:** Ashby. Handoff path FIRST; automation only
  behind the 20+ real-form test-matrix gate (closed by default).
- **Tier C — handoff only:** Workable. Automation is never attempted.
- **Email applications:** SMTP with the compiled PDF attached,
  supported from day one (see :func:`send_email_application`).

The browser driver is a PROTOCOL, not an implementation: Playwright /
Patchright are external browser tools and are NOT installed or driven
here. A real driver is supplied by the desktop shell (Tauri sidecar)
or by a later phase; this module ships a :class:`FakeDriver` for
tests. Live-browser verification is recorded as open (see README).

Safeguards — all enforced in code, all tested:

- rate limit: 5 submissions/hour per source domain (6th refused);
- submit-once lock: never apply twice to the same lead ID;
- every submission attempt is logged with timestamps, status, and a
  screenshot on failure (via the driver interface);
- never retry a failed submission more than once; never retry a
  CAPTCHA failure automatically;
- double opt-in for any automated submit;
- DOM-verified ready only (resume uploaded + >=1 field filled — the
  driver reports readiness, submit refuses without it);
- vision/LLM screenshot actions can NEVER authorise a submit: submit
  requires an explicit :class:`SubmitAuthorization` token, which only
  the approval flow (or the L2/L3 opt-in path) can mint — a screenshot
  analysis result cannot produce one;
- SSRF guard before browser launch (allowlist check on the apply URL —
  same-host / ATS domains only);
- 45s deadline per submission attempt;
- dangerous-click guard: clicks on pay / purchase / authorise-payment
  controls are refused.
"""

from __future__ import annotations

import email.message
import email.utils
import os
import re
import smtplib
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Protocol, runtime_checkable
from urllib.parse import urlparse

# ---------------------------------------------------------------------------
# Constants (PRD §9 / D6 / D3)
# ---------------------------------------------------------------------------
RATE_LIMIT_PER_HOUR = 5
SUBMISSION_DEADLINE_SECONDS = 45
MAX_RETRIES = 1  # one retry max: two attempts total, never more
ASHBY_TEST_MATRIX_MIN_FORMS = 20
DAILY_CAP = 100  # gated ceiling, never a quota (D3)
L2_DEFAULT_MIN_SCORE = 76  # tailor bar (PRD §6)

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
class SubmissionError(Exception):
    """Base class for submission failures (transient unless stated)."""


class CaptchaDetected(SubmissionError):
    """A CAPTCHA / Turnstile challenge appeared. Never retried, never bypassed."""


class RateLimitExceeded(SubmissionError):
    """5 submissions/hour/domain already used. Not retried."""


class AlreadySubmittedError(SubmissionError):
    """The submit-once lock: this lead was already submitted."""


class NotReadyError(SubmissionError):
    """DOM not verified ready (resume not uploaded or no field filled)."""


class SsrfBlockedError(SubmissionError):
    """The apply URL failed the SSRF allowlist check."""


class NotAuthorizedError(SubmissionError):
    """No explicit submit authorisation token (or the token is invalid)."""


class ReliabilityNotProvenError(SubmissionError):
    """L2/L3 (or Ashby automation) refused: the reliability flag is off."""


class DeadlineExceededError(SubmissionError):
    """The 45s per-attempt deadline expired."""


class DangerousClickError(SubmissionError):
    """A click target matched the dangerous-click guard."""


class LockCorruptError(SubmissionError):
    """The submit-once lock file is unreadable. Fail closed: refuse to
    submit until a human repairs or deletes the file, instead of
    silently resetting the lock and risking a double application."""


# ---------------------------------------------------------------------------
# SSRF guard — allowlist of apply-URL hosts (same-host / ATS domains only)
# ---------------------------------------------------------------------------
ALLOWED_APPLY_HOST_SUFFIXES = (
    "greenhouse.io",      # boards.greenhouse.io, job-boards.greenhouse.io
    "lever.co",           # jobs.lever.co, api.lever.co
    "ashbyhq.com",        # jobs.ashbyhq.com, api.ashbyhq.com
    "workable.com",       # apply.workable.com, *.workable.com
)

# Exact hosts that are allowed even though they are not ATS domains:
# company career pages reached through the ATS are covered by the
# suffixes above; anything else is handoff, never automated.
ALLOWED_APPLY_HOSTS = frozenset({
    "boards.greenhouse.io",
    "job-boards.greenhouse.io",
    "jobs.lever.co",
    "jobs.ashbyhq.com",
    "apply.workable.com",
})

# Per-company exact-host allowlist for Greenhouse EMBEDDED boards
# (Option A, approved by Peter 7 Dec 2026).
#
# Greenhouse has two board shapes. Hosted boards redirect
# boards.greenhouse.io -> job-boards.greenhouse.io, which is already
# allowlisted above. Embedded boards redirect off Greenhouse to the
# company's own career site, and the post-navigation guard used to
# refuse every one of them. These six hosts are the redirect targets
# observed on 7 Dec 2026 when probing Greenhouse boards.greenhouse.io
# URLs, each human-verified as that company's career domain. A host
# enters this list ONLY when both hold: (1) observed as the redirect
# target of a Greenhouse boards.greenhouse.io URL for that company,
# and (2) a human verified it is that company's own career domain.
# Adding a host is a deliberate commit plus a test — never a silent
# change, never a suffix wildcard, never a subdomain-by-pattern.
# Exact match only: subdomains, lookalikes and suffix tricks
# (e.g. sub.stripe.com, stripe.com.evil.com) are still refused.
# The engine still only reaches these hosts via a Greenhouse redirect
# (pre-launch guard on the ATS URL + post-navigation re-check on the
# final URL); no embedded-board host is ever fetched directly.
ALLOWED_EMBEDDED_HOSTS = frozenset({
    # Stripe — observed redirect target of boards.greenhouse.io/stripe.
    "stripe.com",
    # Datadog — observed redirect target of boards.greenhouse.io/datadog.
    "careers.datadoghq.com",
    # Airbnb — observed redirect target of boards.greenhouse.io/airbnb.
    "careers.airbnb.com",
    # Lyft — observed redirect target of boards.greenhouse.io/lyft.
    # FLAG: app.careerpuck.com is a THIRD-PARTY host shared by many
    # employers, not Lyft's own domain. It is listed only because it
    # was the observed Greenhouse redirect target for Lyft, and the
    # engine reaches it only via that Greenhouse redirect, never
    # directly. Do not add other CareerPuck-hosted employers here
    # without their own observed redirect + human verification.
    "app.careerpuck.com",
    # Okta — observed redirect target of boards.greenhouse.io/okta.
    "www.okta.com",
    # Asana — observed redirect target of boards.greenhouse.io/asana.
    "asana.com",
})


def _host_allowed(host: str) -> bool:
    host = host.lower()
    if host in ALLOWED_APPLY_HOSTS:
        return True
    if host in ALLOWED_EMBEDDED_HOSTS:
        return True
    return any(host == suffix or host.endswith("." + suffix)
               for suffix in ALLOWED_APPLY_HOST_SUFFIXES)


def is_allowed_apply_url(url: str) -> tuple[bool, str]:
    """SSRF guard: is this apply URL safe to open in a browser?

    Returns ``(allowed, reason)``. Allowed only when: https scheme,
    no userinfo, no non-standard port, host is an ATS host (allowlist
    above) or a per-company exact host in ``ALLOWED_EMBEDDED_HOSTS``
    (Greenhouse embedded boards, Option A), and the host is not an IP
    literal / localhost. Everything else is refused — the caller hands
    off instead of launching.
    """
    if not url or not isinstance(url, str):
        return False, "empty apply URL"
    try:
        parsed = urlparse(url)
    except ValueError as exc:
        return False, f"unparseable URL: {exc}"
    if parsed.scheme != "https":
        return False, f"only https apply URLs are allowed, got {parsed.scheme!r}"
    if parsed.username or parsed.password:
        return False, "apply URL must not contain credentials"
    host = (parsed.hostname or "").lower()
    if not host:
        return False, "apply URL has no host"
    if host in ("localhost",) or host.endswith(".local"):
        return False, "localhost apply URLs are not allowed"
    # IP literals (v4 or bracketed v6) are never allowlisted.
    if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", host) or ":" in host:
        return False, "IP-literal apply URLs are not allowed"
    if parsed.port is not None and parsed.port != 443:
        return False, f"non-standard port {parsed.port} on apply URL"
    if not _host_allowed(host):
        return False, f"host {host!r} is not an allowlisted ATS host"
    return True, "allowed"


def check_apply_url(url: str) -> None:
    """Raise :class:`SsrfBlockedError` unless the URL passes the guard."""
    allowed, reason = is_allowed_apply_url(url)
    if not allowed:
        raise SsrfBlockedError(f"SSRF guard refused apply URL: {reason}")


# ---------------------------------------------------------------------------
# Dangerous-click guard (JustHireMe actuator pattern)
# ---------------------------------------------------------------------------
DANGEROUS_CLICK_RE = re.compile(
    r"\b(pay|purchase|checkout|buy now|subscribe|authori[sz]e(\s+payment)?"
    r"|confirm\s+payment|add\s+payment|billing)\b",
    re.IGNORECASE,
)


def check_click_target(label: str) -> None:
    """Refuse clicks on pay / purchase / authorise-payment controls."""
    if label and DANGEROUS_CLICK_RE.search(label):
        raise DangerousClickError(
            f"refusing click on dangerous target: {label!r}"
        )


# ---------------------------------------------------------------------------
# Reliability flags — L2/L3 and Ashby automation gates (all OFF by default)
# ---------------------------------------------------------------------------
@dataclass
class ReliabilityFlags:
    """The gates that unlock automation. Everything defaults to OFF.

    - ``tier_a_proven``: Phase 3 has proven Tier A (Greenhouse/Lever)
      reliability. Until then L2/L3 refuse to run.
    - ``l2_opt_in`` / ``l3_opt_in``: the user's explicit opt-in for
      that autonomy level (opt-in only, never implied).
    - ``ashby_gate_open``: the 20+ real-form test matrix passed.
    - ``ashby_forms_tested``: how many real Ashby forms were tested.
    """

    tier_a_proven: bool = False
    l2_opt_in: bool = False
    l3_opt_in: bool = False
    ashby_gate_open: bool = False
    ashby_forms_tested: int = 0


def enable_tier_a_after_proof(flags: ReliabilityFlags) -> None:
    """Set the Tier A reliability flag — only after Phase 3 proves it.

    This is a named, deliberate function (not a config flip): call it
    once Tier A clean submits have been demonstrated on real forms.
    It does NOT opt the user into L2 or L3; those need their own
    explicit opt-in via :func:`enable_autonomy`.
    """
    flags.tier_a_proven = True


def open_ashby_gate(flags: ReliabilityFlags, forms_tested: int) -> None:
    """Open the Ashby automation gate after the test matrix passes.

    Requires ``forms_tested >= 20`` real Ashby forms (R9); fewer raises
    and leaves the gate closed.

    SAFE DEFAULT (decision, 7 Dec 2026 — do not weaken it): the 20-form
    live matrix ran that day and came back 0/20 automatable — every
    form carries a dormant invisible reCAPTCHA badge (Enterprise
    anchor iframe, ``recaptcha.net``, 256x60, ``visibility:hidden``,
    same site key ``6LezdY0tAAAAAEnollNLCAI0z1VDGwM7AzGrU4XZ`` on all
    probed forms; evidence in
    ``live_proof/results/ashby_matrix_2026-12-07.md``). A dormant
    badge counts as CAPTCHA present: the detector was NOT changed to
    ignore it, and this function must NOT be called on the strength
    of "20 forms tested" alone — the gate opens only after a matrix
    that actually passes (forms automatable, no challenge in the DOM)
    and a human decision. Until then the gate stays closed and Ashby
    submissions hand off.
    """
    if forms_tested < ASHBY_TEST_MATRIX_MIN_FORMS:
        raise ReliabilityNotProvenError(
            f"Ashby automation needs {ASHBY_TEST_MATRIX_MIN_FORMS}+ real forms "
            f"tested, got {forms_tested}; gate stays closed"
        )
    flags.ashby_forms_tested = forms_tested
    flags.ashby_gate_open = True


def enable_autonomy(flags: ReliabilityFlags, level: str, *, opt_in: bool) -> None:
    """Opt the user into L2 or L3. Refuses unless Tier A is proven
    AND the caller passes ``opt_in=True`` explicitly.

    L1 needs no call: it is the default and is always available.
    """
    if level not in ("L2", "L3"):
        raise ValueError("autonomy level must be 'L2' or 'L3' (L1 is the default)")
    if not opt_in:
        raise ReliabilityNotProvenError(
            f"{level} requires explicit user opt-in (opt_in=True)"
        )
    if not flags.tier_a_proven:
        raise ReliabilityNotProvenError(
            f"{level} refused: Tier A reliability has not been proven yet "
            "(call enable_tier_a_after_proof only after Phase 3 proves it)"
        )
    if level == "L2":
        flags.l2_opt_in = True
    else:
        flags.l3_opt_in = True


# ---------------------------------------------------------------------------
# Tiers
# ---------------------------------------------------------------------------
TIER_A_SOURCES = ("greenhouse", "lever")
TIER_B_SOURCES = ("ashby",)
TIER_C_SOURCES = ("workable",)


def tier_for_source(source: str) -> str:
    """Reliability tier for a source name: 'A' | 'B' | 'C' | 'email' | 'unknown'."""
    source = (source or "").strip().lower()
    if source in TIER_A_SOURCES:
        return "A"
    if source in TIER_B_SOURCES:
        return "B"
    if source in TIER_C_SOURCES:
        return "C"
    if source in ("email", "smtp"):
        return "email"
    return "unknown"


# ---------------------------------------------------------------------------
# Submit-button selectors — per ATS source (live-proved 7 Dec 2026)
# ---------------------------------------------------------------------------
# The engine used to hardcode ``button[type=submit]``. That matches
# Greenhouse and Ashby forms, but Lever's real submit button is
# ``type="button"`` with the text "SUBMIT APPLICATION" — the hardcoded
# selector matched only Lever's empty hidden ``type="submit"`` button,
# so the engine could never click submit on Lever (live observation,
# ``live_proof/results/lever_hcaptcha_2026-12-07.md``). Each source
# gets the selector its real forms use; unknown sources keep the
# default. The dangerous-click guard still runs on the label read
# through the same selector before any click, and the CAPTCHA rules
# are untouched: a Lever form with hCaptcha in the DOM still hands
# off before this selector is ever used.
DEFAULT_SUBMIT_SELECTOR = "button[type=submit]"
SUBMIT_SELECTORS = {
    "lever": 'button[type=button]:has-text("SUBMIT APPLICATION")',
}


def submit_selector_for_source(source: str) -> str:
    """CSS selector for the submit button on ``source``'s real forms."""
    return SUBMIT_SELECTORS.get(
        (source or "").strip().lower(), DEFAULT_SUBMIT_SELECTOR
    )


# ---------------------------------------------------------------------------
# Submit authorisation — the ONLY way to authorise a submit
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SubmitAuthorization:
    """Explicit authorisation for one submission.

    Minted ONLY by :func:`authorize_submit` (approved card + explicit
    user confirmation) or :func:`authorize_auto_submit` (L2/L3 opt-in
    path). A screenshot analysis, a vision model, or an LLM can NEVER
    mint one — there is no constructor path from a screenshot, and
    :meth:`SubmissionEngine.submit` refuses any call without a token
    of this exact type. The token carries the lead id it was minted
    for; it cannot authorise a different lead.
    """

    lead_id: str
    level: str  # L1 | L2 | L3
    issued_at: str
    issued_by: str  # "user-confirmation" | "auto-l2" | "auto-l3"


def authorize_submit(card, *, user_confirmed: bool) -> SubmitAuthorization:
    """Mint an L1 authorisation token for an approved card.

    Double opt-in: the card must be ``approved`` (opt-in 1: the
    approval decision) AND ``user_confirmed`` must be True (opt-in 2:
    the explicit "submit now" confirmation). Either missing raises.
    """
    status = getattr(card, "status", None)
    card_id = getattr(card, "card_id", "?")
    if status != "approved":
        raise NotAuthorizedError(
            f"card {card_id} is {status!r}, not 'approved'; "
            "submit requires an approved card"
        )
    if not user_confirmed:
        raise NotAuthorizedError(
            "submit requires explicit user confirmation (double opt-in)"
        )
    return SubmitAuthorization(
        lead_id=card_id,
        level="L1",
        issued_at=datetime.now(timezone.utc).isoformat(),
        issued_by="user-confirmation",
    )


def authorize_auto_submit(
    flags: ReliabilityFlags, level: str, lead_id: str, fit_total: float,
    *, min_score: float = L2_DEFAULT_MIN_SCORE,
) -> SubmitAuthorization:
    """Mint an L2/L3 authorisation token. Refuses unless the level is
    opted in, Tier A is proven, and the fit score clears the bar."""
    if level == "L2":
        if not flags.l2_opt_in:
            raise ReliabilityNotProvenError("L2 is not opted in")
    elif level == "L3":
        if not flags.l3_opt_in:
            raise ReliabilityNotProvenError("L3 is not opted in")
    else:
        raise ValueError("auto-submit authorisation is L2 or L3 only")
    if not flags.tier_a_proven:
        raise ReliabilityNotProvenError(
            f"{level} refused: Tier A reliability has not been proven yet"
        )
    if fit_total < min_score:
        raise NotAuthorizedError(
            f"{level} auto-submit needs fit >= {min_score}, got {fit_total}"
        )
    return SubmitAuthorization(
        lead_id=lead_id,
        level=level,
        issued_at=datetime.now(timezone.utc).isoformat(),
        issued_by=f"auto-{level.lower()}",
    )


# ---------------------------------------------------------------------------
# Browser driver protocol (Playwright/Patchright supplied externally)
# ---------------------------------------------------------------------------
@dataclass
class DriverReadiness:
    """DOM-verified readiness: resume uploaded AND >=1 field filled."""

    resume_uploaded: bool
    fields_filled: int

    @property
    def ready(self) -> bool:
        return self.resume_uploaded and self.fields_filled >= 1

    def describe(self) -> str:
        return (
            f"resume_uploaded={self.resume_uploaded}, "
            f"fields_filled={self.fields_filled}"
        )


@runtime_checkable
class BrowserDriver(Protocol):
    """The driver interface a real browser backend must implement.

    A real implementation (Playwright / Patchright) is supplied by the
    desktop shell or a later phase — it is NOT installed or driven
    here. Every method that touches the page is expected to raise
    :class:`CaptchaDetected` the moment a CAPTCHA / Turnstile challenge
    appears, and to surface readiness honestly via
    :meth:`check_readiness`.
    """

    def navigate(self, url: str) -> None: ...
    def fill_field(self, selector: str, value: str) -> None: ...
    def click(self, selector: str, label: str = "") -> None: ...
    def upload_file(self, selector: str, path: str) -> None: ...
    def screenshot(self, path: str) -> str: ...
    def detect_captcha(self) -> bool: ...
    def check_readiness(self) -> DriverReadiness: ...
    def element_label(self, selector: str) -> str:
        """Visible text of the element (read BEFORE any click).

        The engine runs the dangerous-click guard on this label before
        clicking submit — a real driver must return the actual button
        text, not the label the engine guessed.
        """
        ...

    def current_url(self) -> str:
        """URL the browser is on now, after any redirects.

        The engine re-runs the SSRF guard on it after navigation — an
        ATS host that 302s to an internal/phishing URL must not slip
        past the pre-launch check.
        """
        ...

    def close(self) -> None: ...


class FakeDriver:
    """A fake driver for tests (and for the demo): no browser, no network.

    Records every call in ``calls``. ``ready`` / ``captcha`` /
    ``fail_on`` knobs let tests drive each safeguard deterministically.
    ``step_seconds`` advances the injected clock per call when the
    engine shares a fake clock (see tests).
    """

    def __init__(
        self,
        *,
        resume_uploaded: bool = True,
        fields_filled: int = 3,
        captcha: bool = False,
        fail_on: str | None = None,
        fail_error: Exception | None = None,
        fail_times: int | None = None,
        clock_advance: Callable[[float], None] | None = None,
        step_seconds: float = 0.0,
        submit_label: str = "submit application",
        redirect_to: str | None = None,
    ) -> None:
        self.resume_uploaded = resume_uploaded
        self.fields_filled = fields_filled
        self.captcha = captcha
        self.fail_on = fail_on
        self.fail_error = fail_error
        # When set, ``fail_on`` fails only that many times, then succeeds
        # (lets tests exercise "one retry then success"). None = always.
        self.fail_times = fail_times
        self._fail_count = 0
        self._clock_advance = clock_advance
        self._step_seconds = step_seconds
        # Test knobs for the driver-hardening guards (review fix, 7 Dec
        # 2026): the visible submit-button text, and a redirect target
        # the browser lands on instead of the requested URL.
        self.submit_label = submit_label
        self.redirect_to = redirect_to
        self._current_url = ""
        self.calls: list[tuple] = []
        self.closed = False

    def _tick(self, name: str, *args) -> None:
        self.calls.append((name, *args))
        if self._clock_advance is not None and self._step_seconds:
            self._clock_advance(self._step_seconds)
        if self.fail_on == name and (
            self.fail_times is None or self._fail_count < self.fail_times
        ):
            self._fail_count += 1
            raise self.fail_error or SubmissionError(f"fake driver failed on {name}")

    def navigate(self, url: str) -> None:
        self._tick("navigate", url)
        self._current_url = self.redirect_to or url

    def element_label(self, selector: str) -> str:
        self.calls.append(("element_label", selector))
        # The label of the submit button, whatever per-source selector
        # the engine used to address it (default ``button[type=submit]``
        # or a per-source selector such as Lever's ``type="button"``
        # one). Any other selector returns "".
        if selector in (DEFAULT_SUBMIT_SELECTOR, *SUBMIT_SELECTORS.values()):
            return self.submit_label
        return ""

    def current_url(self) -> str:
        self.calls.append(("current_url",))
        return self._current_url

    def fill_field(self, selector: str, value: str) -> None:
        self._tick("fill_field", selector, value)

    def click(self, selector: str, label: str = "") -> None:
        self._tick("click", selector, label)

    def upload_file(self, selector: str, path: str) -> None:
        self._tick("upload_file", selector, path)

    def screenshot(self, path: str) -> str:
        self._tick("screenshot", path)
        return path

    def detect_captcha(self) -> bool:
        self.calls.append(("detect_captcha",))
        return self.captcha

    def check_readiness(self) -> DriverReadiness:
        self.calls.append(("check_readiness",))
        return DriverReadiness(
            resume_uploaded=self.resume_uploaded,
            fields_filled=self.fields_filled,
        )

    def close(self) -> None:
        self.closed = True
        self.calls.append(("close",))


# ---------------------------------------------------------------------------
# Rate limiter (5 submissions/hour per source domain)
# ---------------------------------------------------------------------------
class RateLimiter:
    """Per-domain hourly rate limit. ``now`` is injectable for tests."""

    def __init__(
        self,
        max_per_hour: int = RATE_LIMIT_PER_HOUR,
        now: Callable[[], float] | None = None,
    ) -> None:
        self.max_per_hour = max_per_hour
        self._now = now or time.time
        self._hits: dict[str, list[float]] = {}

    def _prune(self, domain: str, now: float) -> None:
        self._hits[domain] = [t for t in self._hits.get(domain, []) if now - t < 3600]

    def check(self, domain: str) -> None:
        """Raise :class:`RateLimitExceeded` if the domain is at its cap."""
        now = self._now()
        self._prune(domain, now)
        if len(self._hits.get(domain, [])) >= self.max_per_hour:
            raise RateLimitExceeded(
                f"rate limit: {self.max_per_hour} submissions/hour already "
                f"used for {domain}"
            )

    def record(self, domain: str) -> None:
        now = self._now()
        self._prune(domain, now)
        self._hits.setdefault(domain, []).append(now)

    def count(self, domain: str) -> int:
        self._prune(domain, self._now())
        return len(self._hits.get(domain, []))


# ---------------------------------------------------------------------------
# Submit-once lock
# ---------------------------------------------------------------------------
# The lock file lives in the user's data dir (``~/.hiremeorelse`` by
# default), next to the SQLite database — never in the repo, never in
# /tmp. A RAM-only lock forgets every submission on restart and can
# apply twice to the same lead.
DEFAULT_DATA_DIR = Path("~/.hiremeorelse").expanduser()
SUBMIT_ONCE_FILENAME = "submitted.json"


def default_lock_path(data_dir: str | Path | None = None) -> Path:
    """The submit-once lock file for a data dir (default ``~/.hiremeorelse``)."""
    base = Path(data_dir).expanduser() if data_dir else DEFAULT_DATA_DIR
    return base / SUBMIT_ONCE_FILENAME


class SubmitOnceLock:
    """Never apply twice to the same lead ID.

    In-memory set, optionally backed by a JSON file so the lock
    survives a restart. The file (if given) holds a plain JSON list of
    submitted lead IDs — no secrets, no personal data beyond the ID.
    Pass ``data_dir`` (or ``path``) to get the file-backed lock; with
    neither, the lock is RAM-only, as before — callers that submit for
    real (the sidecar, the engine with a data dir) always pass one.
    """

    def __init__(
        self,
        path: str | Path | None = None,
        *,
        data_dir: str | Path | None = None,
    ) -> None:
        if path is None and data_dir is not None:
            path = default_lock_path(data_dir)
        self.path = Path(path).expanduser() if path else None
        self._submitted: set[str] = set()
        if self.path is not None and self.path.exists():
            import json

            try:
                data = json.loads(self.path.read_text())
            except (OSError, ValueError) as exc:
                # Fail closed (review fix, 7 Dec 2026): a corrupt lock
                # file used to reset the lock to empty, so a restart
                # could submit the same lead twice.
                raise LockCorruptError(
                    f"submit-once lock file {self.path} is unreadable: "
                    f"{exc}. Refusing to submit until it is repaired or "
                    "deleted by hand."
                ) from exc
            if isinstance(data, list):
                self._submitted = {str(x) for x in data}
            else:
                raise LockCorruptError(
                    f"submit-once lock file {self.path} holds "
                    f"{type(data).__name__}, not a list."
                )

    def _persist(self) -> None:
        if self.path is None:
            return
        import json

        from hiremeorelse.atomic import atomic_write_json

        # Atomic write (review fix): a crash mid-write used to leave a
        # torn file, which the next load read as empty.
        atomic_write_json(self.path, sorted(self._submitted))

    def is_submitted(self, lead_id: str) -> bool:
        return lead_id in self._submitted

    def acquire(self, lead_id: str) -> None:
        """Claim a lead ID. Raises if it was already submitted."""
        if lead_id in self._submitted:
            raise AlreadySubmittedError(
                f"lead {lead_id} was already submitted (submit-once lock)"
            )
        self._submitted.add(lead_id)
        self._persist()

    def release(self, lead_id: str) -> None:
        """Release a claim (used when an attempt fails before any
        submission happened, so a later retry is still possible)."""
        self._submitted.discard(lead_id)
        self._persist()


# ---------------------------------------------------------------------------
# Submission log (every attempt, with timestamps/status/screenshot)
# ---------------------------------------------------------------------------
@dataclass
class SubmissionAttempt:
    lead_id: str
    timestamp: str
    status: str  # submitted | failed | captcha | handoff | rate_limited | refused
    tier: str
    domain: str
    attempts: int = 1
    error: str = ""
    screenshot_path: str = ""


class SubmissionLog:
    """Append-only log of submission attempts (in-memory list)."""

    def __init__(self) -> None:
        self.attempts: list[SubmissionAttempt] = []

    def record(self, attempt: SubmissionAttempt) -> None:
        self.attempts.append(attempt)

    def for_lead(self, lead_id: str) -> list[SubmissionAttempt]:
        return [a for a in self.attempts if a.lead_id == lead_id]

    def submitted_today(self, today: str) -> int:
        """Successful submissions whose ISO date is ``today`` (daily cap)."""
        return sum(
            1
            for a in self.attempts
            if a.status == "submitted" and a.timestamp.startswith(today)
        )


# ---------------------------------------------------------------------------
# Submission outcome
# ---------------------------------------------------------------------------
@dataclass
class SubmissionOutcome:
    lead_id: str
    status: str  # submitted | handoff | failed
    tier: str
    attempts: int = 1
    error: str = ""
    screenshot_path: str = ""
    submitted_at: str = ""
    handoff_reason: str = ""


# ---------------------------------------------------------------------------
# The engine
# ---------------------------------------------------------------------------
@dataclass
class SubmissionRequest:
    """Everything one submission needs (built from an approval card)."""

    lead_id: str
    apply_url: str
    source: str  # greenhouse | lever | ashby | workable | email | ...
    resume_pdf_path: str = ""
    cover_letter_pdf_path: str = ""
    fields: dict[str, str] = field(default_factory=dict)  # selector -> value
    email_to: str = ""  # email applications only
    email_subject: str = ""
    email_body: str = ""


class SubmissionEngine:
    """Tiered submission with every §9 safeguard enforced.

    ``flags`` defaults to a fresh (all-off) :class:`ReliabilityFlags`:
    L2/L3 and Ashby automation refuse until explicitly enabled.
    ``clock`` is a monotonic-seconds callable (injectable for tests);
    ``now`` is a wall-clock ISO callable for log timestamps.
    """

    def __init__(
        self,
        flags: ReliabilityFlags | None = None,
        rate_limiter: RateLimiter | None = None,
        lock: SubmitOnceLock | None = None,
        log: SubmissionLog | None = None,
        clock: Callable[[], float] | None = None,
        now: Callable[[], str] | None = None,
        deadline_seconds: float = SUBMISSION_DEADLINE_SECONDS,
        daily_cap: int = DAILY_CAP,
        data_dir: str | Path | None = None,
    ) -> None:
        self.flags = flags or ReliabilityFlags()
        self.rate_limiter = rate_limiter or RateLimiter()
        # Submit-once lock (approval wiring, 7 Dec 2026): with a data
        # dir the lock is file-backed at <data_dir>/submitted.json, so
        # it survives a restart; without one it stays RAM-only, as
        # before (tests build bare engines). Production construction
        # always passes a data dir — the sidecar owns the lock there.
        self.lock = lock or SubmitOnceLock(data_dir=data_dir)
        self.log = log or SubmissionLog()
        self._clock = clock or time.monotonic
        self._now = now or (lambda: datetime.now(timezone.utc).isoformat())
        self.deadline_seconds = deadline_seconds
        self.daily_cap = daily_cap

    # -- helpers --------------------------------------------------------
    @staticmethod
    def _domain(url: str) -> str:
        return (urlparse(url).hostname or "").lower()

    def _check_deadline(self, started: float) -> None:
        if self._clock() - started > self.deadline_seconds:
            raise DeadlineExceededError(
                f"submission exceeded the {self.deadline_seconds}s deadline"
            )

    def _screenshot_on_failure(
        self, driver: BrowserDriver | None, lead_id: str
    ) -> str:
        """Take a failure screenshot via the driver; never raises."""
        if driver is None:
            return ""
        # Sanitize the lead id: it is caller-supplied and lands in a path.
        safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", lead_id)[:64]
        path = f"/tmp/hiremeorelse-failure-{safe_id}.png"
        try:
            return driver.screenshot(path)
        except Exception:
            return ""

    def _record(
        self, request: SubmissionRequest, status: str, attempts: int,
        error: str = "", screenshot_path: str = "",
    ) -> None:
        self.log.record(
            SubmissionAttempt(
                lead_id=request.lead_id,
                timestamp=self._now(),
                status=status,
                tier=tier_for_source(request.source),
                domain=self._domain(request.apply_url),
                attempts=attempts,
                error=error,
                screenshot_path=screenshot_path,
            )
        )

    # -- routing --------------------------------------------------------
    def route(self, request: SubmissionRequest) -> str:
        """Decide the path for a request: 'automate' | 'handoff' | 'email'.

        Tier C (Workable) is always handoff. Tier B (Ashby) automates
        only when the test-matrix gate is open. Unknown sources hand
        off — automation is never attempted on a source we have not
        classified. Email requests route to SMTP, not a browser.
        """
        tier = tier_for_source(request.source)
        if tier == "email":
            return "email"
        if tier == "C":
            return "handoff"
        if tier == "B":
            return "automate" if self.flags.ashby_gate_open else "handoff"
        if tier == "A":
            return "automate"
        return "handoff"

    def handoff_reason(self, request: SubmissionRequest) -> str:
        tier = tier_for_source(request.source)
        if tier == "C":
            return (
                "Tier C (Workable): submit button is behind Cloudflare "
                "Turnstile — manual submission required"
            )
        if tier == "B":
            return (
                "Tier B (Ashby): automation gate closed — fewer than "
                f"{ASHBY_TEST_MATRIX_MIN_FORMS} real forms tested; "
                "manual submission required"
            )
        if tier == "unknown":
            return f"unknown source {request.source!r}: automation not attempted"
        return "manual submission required"

    # -- main entry point ----------------------------------------------
    def submit(
        self,
        request: SubmissionRequest,
        authorization: SubmitAuthorization,
        driver: BrowserDriver | None = None,
        *,
        smtp_sender: Callable | None = None,
    ) -> SubmissionOutcome:
        """Submit one approved application, with all safeguards.

        Raises on refusal/failure; on CAPTCHA the outcome is a handoff
        (the caller records it as "Manual Submission Required").
        ``smtp_sender`` is the injectable SMTP transport for email
        requests (see :func:`send_email_application`); tests pass a
        fake, production passes the real sender.
        """
        # 0. Authorisation token: the right type, the right lead.
        if not isinstance(authorization, SubmitAuthorization):
            raise NotAuthorizedError(
                "submit requires a SubmitAuthorization token — a screenshot "
                "analysis or vision result can never authorise a submit"
            )
        if authorization.lead_id != request.lead_id:
            raise NotAuthorizedError(
                "authorisation token was minted for a different lead"
            )
        # L2/L3 tokens are only valid when the level is still enabled.
        if authorization.level == "L2" and not self.flags.l2_opt_in:
            raise ReliabilityNotProvenError("L2 is not opted in")
        if authorization.level == "L3" and not self.flags.l3_opt_in:
            raise ReliabilityNotProvenError("L3 is not opted in")
        if authorization.level in ("L2", "L3") and not self.flags.tier_a_proven:
            raise ReliabilityNotProvenError("Tier A reliability is not proven")

        # 1. SSRF guard BEFORE any browser launch.
        if tier_for_source(request.source) != "email":
            check_apply_url(request.apply_url)

        # 2. Submit-once lock.
        self.lock.acquire(request.lead_id)

        # 3. Daily cap (L3 autopilot bound; applies to every level).
        today = self._now()[:10]
        if self.log.submitted_today(today) >= self.daily_cap:
            self.lock.release(request.lead_id)
            self._record(request, "refused", 0,
                         f"daily cap of {self.daily_cap} submissions reached")
            raise SubmissionError(f"daily cap of {self.daily_cap} reached")

        route = self.route(request)
        if route == "handoff":
            reason = self.handoff_reason(request)
            self.lock.release(request.lead_id)
            self._record(request, "handoff", 0, reason)
            return SubmissionOutcome(
                lead_id=request.lead_id, status="handoff",
                tier=tier_for_source(request.source),
                attempts=0, handoff_reason=reason,
            )
        if route == "email":
            return self._submit_email(request, smtp_sender)
        return self._submit_browser(request, driver)

    # -- email path ------------------------------------------------------
    def _submit_email(
        self, request: SubmissionRequest, smtp_sender: Callable | None
    ) -> SubmissionOutcome:
        domain = self._domain(request.apply_url) or "email"
        try:
            self.rate_limiter.check(domain)
        except RateLimitExceeded as exc:
            self.lock.release(request.lead_id)
            self._record(request, "rate_limited", 0, str(exc))
            raise
        try:
            send_email_application(request, smtp_sender=smtp_sender)
        except Exception as exc:
            self.lock.release(request.lead_id)
            self._record(request, "failed", 1, str(exc))
            raise SubmissionError(f"email submission failed: {exc}") from exc
        self.rate_limiter.record(domain)
        self._record(request, "submitted", 1)
        return SubmissionOutcome(
            lead_id=request.lead_id, status="submitted",
            tier="email", attempts=1, submitted_at=self._now(),
        )

    # -- browser path ----------------------------------------------------
    def _submit_browser(
        self, request: SubmissionRequest, driver: BrowserDriver | None
    ) -> SubmissionOutcome:
        if driver is None:
            self.lock.release(request.lead_id)
            self._record(request, "refused", 0, "no browser driver supplied")
            raise SubmissionError(
                "no browser driver supplied — a real Playwright/Patchright "
                "driver is required for automated submission (see README)"
            )
        domain = self._domain(request.apply_url)
        try:
            self.rate_limiter.check(domain)
        except RateLimitExceeded as exc:
            self.lock.release(request.lead_id)
            self._record(request, "rate_limited", 0, str(exc))
            raise

        last_error: Exception | None = None
        attempts = 0
        while attempts <= MAX_RETRIES:
            attempts += 1
            started = self._clock()
            try:
                self._attempt_browser(request, driver, started)
            except CaptchaDetected as exc:
                # CAPTCHA: NEVER retried, NEVER bypassed — hand off.
                shot = self._screenshot_on_failure(driver, request.lead_id)
                self.lock.release(request.lead_id)
                self._record(request, "captcha", attempts, str(exc), shot)
                return SubmissionOutcome(
                    lead_id=request.lead_id, status="handoff",
                    tier=tier_for_source(request.source), attempts=attempts,
                    error=str(exc), screenshot_path=shot,
                    handoff_reason=(
                        "CAPTCHA / bot challenge detected — manual "
                        "submission required (never bypassed)"
                    ),
                )
            except (RateLimitExceeded, SsrfBlockedError, NotAuthorizedError,
                    NotReadyError, DeadlineExceededError,
                    DangerousClickError) as exc:
                # Non-transient refusals: no retry.
                shot = self._screenshot_on_failure(driver, request.lead_id)
                self.lock.release(request.lead_id)
                self._record(request, "failed", attempts, str(exc), shot)
                raise
            except SubmissionError as exc:
                last_error = exc
                if attempts > MAX_RETRIES:
                    shot = self._screenshot_on_failure(driver, request.lead_id)
                    self.lock.release(request.lead_id)
                    self._record(request, "failed", attempts, str(exc), shot)
                    raise SubmissionError(
                        f"submission failed after {attempts} attempts: {exc}"
                    ) from exc
                # One retry only; loop continues.
                continue
            # Success.
            self.rate_limiter.record(domain)
            self._record(request, "submitted", attempts)
            return SubmissionOutcome(
                lead_id=request.lead_id, status="submitted",
                tier=tier_for_source(request.source), attempts=attempts,
                submitted_at=self._now(),
            )
        # Unreachable in practice; kept so the lock is never stranded.
        self.lock.release(request.lead_id)
        raise SubmissionError(f"submission failed: {last_error}")

    def _attempt_browser(
        self, request: SubmissionRequest, driver: BrowserDriver, started: float
    ) -> None:
        """One browser attempt: navigate -> readiness -> fill -> submit.

        Order matters: the SSRF guard already ran before launch; the
        DOM-readiness check runs before any submit click; the CAPTCHA
        check runs after navigation and before the submit click.
        """
        self._check_deadline(started)
        driver.navigate(request.apply_url)
        self._check_deadline(started)
        # Post-navigation SSRF re-check (review fix, 7 Dec 2026): the
        # pre-launch guard only saw the requested URL. If the ATS host
        # redirected somewhere else, the final URL gets the same guard
        # before anything is filled or clicked.
        final_url = driver.current_url()
        if final_url and final_url != request.apply_url:
            check_apply_url(final_url)
        if driver.detect_captcha():
            raise CaptchaDetected("CAPTCHA / bot challenge detected on the form")
        readiness = driver.check_readiness()
        if not readiness.ready:
            raise NotReadyError(
                f"DOM not verified ready ({readiness.describe()}); "
                "refusing submit — resume must be uploaded and at least "
                "one field filled"
            )
        self._check_deadline(started)
        if request.resume_pdf_path:
            driver.upload_file("input[type=file]", request.resume_pdf_path)
            self._check_deadline(started)
        for selector, value in request.fields.items():
            driver.fill_field(selector, value)
            self._check_deadline(started)
        if driver.detect_captcha():
            raise CaptchaDetected("CAPTCHA / bot challenge detected before submit")
        # The submit click itself: read the ACTUAL button label from the
        # DOM and run the dangerous-click guard on it (pay / purchase /
        # authorise-payment) BEFORE clicking. The old code checked the
        # hardcoded string "submit application", which could never match
        # — the guard was dead in the engine path (review fix, 7 Dec 2026).
        # An empty label falls back to the declared one; a real driver is
        # contractually required to return the actual text.
        # The selector is per-source: Lever's real submit button is
        # type="button", not type="submit" (live observation, 7 Dec 2026).
        selector = submit_selector_for_source(request.source)
        label = driver.element_label(selector) or "submit application"
        check_click_target(label)
        self._check_deadline(started)
        driver.click(selector, label=label)
        self._check_deadline(started)


# ---------------------------------------------------------------------------
# Email submission (SMTP, PDF attached) — supported from day one
# ---------------------------------------------------------------------------
def smtp_credentials_from_env(
    user_env: str = "HIREMEORELSE_SMTP_USER",
    password_env: str = "HIREMEORELSE_SMTP_PASSWORD",
) -> tuple[str, str]:
    """Read SMTP credentials from the environment only.

    Never from code, never from a file in the repo. Raises when either
    is missing — the caller surfaces that, it is never silently empty.
    """
    user = os.environ.get(user_env, "")
    password = os.environ.get(password_env, "")
    if not user or not password:
        raise SubmissionError(
            f"SMTP credentials not set (need {user_env} and {password_env} "
            "in the environment / keychain — never in code)"
        )
    return user, password


def build_email_message(request: SubmissionRequest, sender: str) -> email.message.EmailMessage:
    """Build the MIME message: body + compiled PDF attached.

    Raises when the resume PDF path is missing or unreadable — an
    email application without its tailored PDF is never sent.
    """
    if not request.email_to:
        raise SubmissionError("email application needs a recipient address")
    if not request.resume_pdf_path:
        raise SubmissionError("email application needs the tailored resume PDF")
    pdf_path = Path(request.resume_pdf_path)
    if not pdf_path.exists():
        raise SubmissionError(f"resume PDF not found: {request.resume_pdf_path}")
    msg = email.message.EmailMessage()
    msg["From"] = sender
    msg["To"] = request.email_to
    msg["Subject"] = request.email_subject or f"Application: {request.lead_id}"
    msg["Date"] = email.utils.formatdate(localtime=True)
    msg.set_content(request.email_body or "")
    pdf_bytes = pdf_path.read_bytes()
    msg.add_attachment(
        pdf_bytes,
        maintype="application",
        subtype="pdf",
        filename=pdf_path.name,
    )
    return msg


def send_email_application(
    request: SubmissionRequest,
    *,
    smtp_sender: Callable | None = None,
    smtp_host: str = "smtp.gmail.com",
    smtp_port: int = 587,
) -> None:
    """Send an email application via SMTP with the PDF attached.

    ``smtp_sender`` is an injectable transport ``fn(host, port, sender,
    recipient, message_bytes)`` — tests pass a fake; production passes
    a real :mod:`smtplib` sender. When ``smtp_sender`` is None, the
    real sender is used with credentials from the environment only.
    """
    sender, _password = smtp_credentials_from_env()
    msg = build_email_message(request, sender)
    if smtp_sender is not None:
        smtp_sender(smtp_host, smtp_port, sender, request.email_to,
                    msg.as_bytes())
        return
    _real_smtp_send(smtp_host, smtp_port, sender, _password,
                    request.email_to, msg)


def _real_smtp_send(
    host: str, port: int, sender: str, password: str,
    recipient: str, message: email.message.EmailMessage,
) -> None:
    """The real SMTP transport (stdlib smtplib, STARTTLS)."""
    with smtplib.SMTP(host, port, timeout=30) as server:
        server.starttls()
        server.login(sender, password)
        server.send_message(message, from_addr=sender, to_addrs=[recipient])


# ---------------------------------------------------------------------------
# L2/L3 auto-apply decision helper
# ---------------------------------------------------------------------------
def decide_auto_submit(
    flags: ReliabilityFlags,
    level: str,
    fit_total: float,
    tier: str,
    *,
    min_score: float = L2_DEFAULT_MIN_SCORE,
) -> str:
    """Decide whether an L2/L3 run may auto-submit this lead.

    Returns "auto" or a refusal reason string. Refuses when: the level
    is L1 (approve-each always), Tier A is unproven, the level is not
    opted in, the tier is not A (B/C/email never auto-submit), or the
    fit score is below the bar.
    """
    if level == "L1":
        return "L1 is approve-each: auto-submit is never allowed"
    if level not in ("L2", "L3"):
        return f"unknown autonomy level {level!r}"
    if not flags.tier_a_proven:
        return "Tier A reliability has not been proven yet"
    if level == "L2" and not flags.l2_opt_in:
        return "L2 is not opted in"
    if level == "L3" and not flags.l3_opt_in:
        return "L3 is not opted in"
    if tier != "A":
        return f"tier {tier} never auto-submits (only Tier A does)"
    if fit_total < min_score:
        return f"fit {fit_total} is below the auto-apply bar {min_score}"
    return "auto"
