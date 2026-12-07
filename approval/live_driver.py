# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 3 live proof. AGPL-3.0.
"""Real Playwright driver for the submission engine (PRD §9; Plan §9).

Implements the :class:`approval.submission.BrowserDriver` protocol with
a real headless Chromium (Playwright). This is the driver the engine's
docstring says is "supplied by the desktop shell or a later phase" —
this module IS that later-phase supply, verified live against real
Greenhouse / Lever / Ashby forms (see ``live_proof/``).

Rules this driver will never break:

- It only REPORTS a CAPTCHA (see :meth:`PlaywrightDriver.detect_captcha`).
  It never solves one, never retries one, never bypasses one. When a
  challenge appears, the engine hands the application off to a human.
- It never submits anything on its own: :meth:`click` only clicks the
  selector the engine passes, and the engine only calls it with an
  explicit :class:`approval.submission.SubmitAuthorization` token.
- It never opens a URL the engine has not already passed through the
  SSRF guard (:func:`approval.submission.check_apply_url`).

Playwright is an OPTIONAL dependency (``pip install hiremeorelse[live]``):
importing this module without Playwright installed raises an
:exc:`ImportError` with install instructions instead of failing at
import time for the rest of the package. The browser binary is resolved
in this order: ``PLAYWRIGHT_CHROMIUM_PATH`` env var, the Playwright
browser cache (``playwright install chromium``), then any Chromium on
the system. On this VM the egress proxy is required: pass
``proxy="http://127.0.0.1:18080"`` (or set ``HIREMEORELSE_PROXY``) or
navigation fails with ``ERR_TUNNEL_CONNECTION_FAILED``.

Headless Chromium on this VM must run with ``--no-sandbox`` (the
process runs as root); that flag is added automatically.
"""

from __future__ import annotations

import os
from pathlib import Path

from approval.submission import BrowserDriver, CaptchaDetected, DriverReadiness

# ---------------------------------------------------------------------------
# CAPTCHA signals — detection only, never solved or bypassed.
# ---------------------------------------------------------------------------
# Selector -> human-readable signal name. Any match means "a challenge is
# present on the page". Checked in the live DOM, not in page text, so a
# job description that merely mentions the word "captcha" cannot trip it.
CAPTCHA_SELECTORS = (
    ('iframe[src*="hcaptcha.com"]', "hCaptcha iframe"),
    ("[data-hcaptcha-widget-id]", "hCaptcha widget"),
    (".h-captcha", "hCaptcha container"),
    ('iframe[src*="challenges.cloudflare.com"]', "Cloudflare Turnstile iframe"),
    (".cf-turnstile", "Cloudflare Turnstile container"),
    ('iframe[src*="google.com/recaptcha"]', "reCAPTCHA iframe"),
    ('iframe[src*="recaptcha.net"]', "reCAPTCHA iframe"),
    (".g-recaptcha", "reCAPTCHA container"),
    ('iframe[src*="captcha"]', "captcha iframe (generic)"),
)


def _default_executable_path() -> str | None:
    """Chromium binary to use, if the caller did not give one."""
    env_path = os.environ.get("PLAYWRIGHT_CHROMIUM_PATH")
    if env_path:
        return env_path
    cache = Path.home() / ".cache" / "ms-playwright"
    if cache.is_dir():
        # Newest full-Chromium build in the Playwright cache wins.
        # (Layout is chromium-<rev>/chrome-linux64/chrome.)
        builds = sorted(cache.glob("chromium-*/chrome-linux*/chrome"))
        if builds:
            return str(builds[-1])
    return None


class PlaywrightDriver:
    """A real browser driver for :class:`approval.submission.BrowserDriver`.

    Usage::

        with PlaywrightDriver() as driver:
            engine.submit(request, authorization, driver=driver)

    The driver owns one Chromium instance and one page. It is a context
    manager so the browser is always closed, even on failure.
    """

    def __init__(
        self,
        *,
        headless: bool = True,
        executable_path: str | None = None,
        proxy: str | None = None,
        timeout_ms: int = 30_000,
        user_agent: str | None = None,
    ) -> None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:  # pragma: no cover - import-time guard
            raise ImportError(
                "Playwright is not installed. Install the live extra: "
                "pip install 'hiremeorelse[live]' (or pip install playwright "
                "then: playwright install chromium)"
            ) from exc
        self._sync_playwright = sync_playwright
        self.headless = headless
        self.executable_path = executable_path or _default_executable_path()
        self.proxy = proxy or os.environ.get("HIREMEORELSE_PROXY")
        self.timeout_ms = timeout_ms
        self.user_agent = user_agent or (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"
        )
        self._playwright = None
        self._browser = None
        self._page = None

    # -- lifecycle ------------------------------------------------------
    def __enter__(self) -> "PlaywrightDriver":
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def start(self) -> None:
        """Launch Chromium and open one page. Idempotent."""
        if self._page is not None:
            return
        self._playwright = self._sync_playwright().start()
        launch_kwargs: dict = {
            "headless": self.headless,
            "args": ["--no-sandbox"],
        }
        if self.executable_path:
            launch_kwargs["executable_path"] = self.executable_path
        if self.proxy:
            launch_kwargs["proxy"] = {"server": self.proxy}
        self._browser = self._playwright.chromium.launch(**launch_kwargs)
        self._page = self._browser.new_page(user_agent=self.user_agent)
        self._page.set_default_timeout(self.timeout_ms)

    def _require_page(self):
        if self._page is None:
            self.start()
        return self._page

    def close(self) -> None:
        if self._browser is not None:
            try:
                self._browser.close()
            finally:
                self._browser = None
                self._page = None
        if self._playwright is not None:
            try:
                self._playwright.stop()
            finally:
                self._playwright = None

    # -- BrowserDriver protocol ----------------------------------------
    def navigate(self, url: str) -> None:
        page = self._require_page()
        page.goto(url, wait_until="domcontentloaded")
        # Give client-rendered ATS forms a moment to mount.
        try:
            page.wait_for_load_state("networkidle", timeout=15_000)
        except Exception:
            pass  # networkidle is best-effort; the DOM may still be usable.
        # Protocol contract: raise the moment a CAPTCHA appears, so the
        # engine hands off instead of filling a challenged form. The
        # signal name travels in the exception for the handoff note.
        detail = self.detect_captcha_detail()
        if detail:
            raise CaptchaDetected(
                f"CAPTCHA / bot challenge detected on the form ({detail})"
            )

    def fill_field(self, selector: str, value: str) -> None:
        page = self._require_page()
        page.fill(selector, value)

    def click(self, selector: str, label: str = "") -> None:
        page = self._require_page()
        page.click(selector)

    def upload_file(self, selector: str, path: str) -> None:
        page = self._require_page()
        page.set_input_files(selector, path)

    def screenshot(self, path: str) -> str:
        page = self._require_page()
        page.screenshot(path=path)
        return path

    def detect_captcha(self) -> bool:
        return self.detect_captcha_detail() != ""

    def detect_captcha_detail(self) -> str:
        """Which CAPTCHA signal matched, or ``""`` when none did.

        Extra method beyond the protocol: the engine only needs the
        boolean, but live proof (and the handoff note) needs to know
        WHICH challenge appeared — hCaptcha, Turnstile, or reCAPTCHA.
        """
        page = self._require_page()
        for selector, name in CAPTCHA_SELECTORS:
            try:
                if page.locator(selector).count() > 0:
                    return name
            except Exception:
                continue
        return ""

    def check_readiness(self) -> DriverReadiness:
        """DOM-verified readiness: resume uploaded AND >=1 field filled."""
        page = self._require_page()
        readiness = page.evaluate(
            """() => {
            const fileInputs = [...document.querySelectorAll('input[type=file]')];
            const resumeUploaded = fileInputs.some(i => i.files && i.files.length > 0);
            let filled = 0;
            for (const el of document.querySelectorAll('input, textarea, select')) {
                if (el.type === 'file' || el.type === 'hidden' || el.type === 'submit'
                    || el.type === 'button' || el.type === 'checkbox' || el.type === 'radio') continue;
                if (el.tagName === 'SELECT') { if (el.selectedIndex > 0) filled++; continue; }
                if (el.value && el.value.trim() !== '') filled++;
            }
            return {resume_uploaded: resumeUploaded, fields_filled: filled};
            }"""
        )
        return DriverReadiness(
            resume_uploaded=bool(readiness["resume_uploaded"]),
            fields_filled=int(readiness["fields_filled"]),
        )

    def element_label(self, selector: str) -> str:
        page = self._require_page()
        try:
            return (page.locator(selector).first.inner_text() or "").strip()
        except Exception:
            return ""

    def current_url(self) -> str:
        return self._require_page().url

    # -- inspection helpers (live proof; read-only, no form interaction)
    def wait_for_mount(self, selector: str, timeout_ms: int = 20_000) -> bool:
        """Wait for a selector to appear (client-rendered ATS forms mount
        late). Returns True when it appeared, False on timeout. Read-only:
        it only waits, it never fills or clicks."""
        page = self._require_page()
        try:
            page.wait_for_selector(selector, timeout=timeout_ms)
            return True
        except Exception:
            return False

    def inspect_form(self) -> dict:
        """Inventory the current page's form WITHOUT filling or clicking.

        Returns field counts, the file inputs, the submit button label,
        and any CAPTCHA signal. Used by the Ashby test matrix and the
        Lever hCaptcha observation — inspection only, never a submit.
        """
        page = self._require_page()
        inventory = page.evaluate(
            """() => {
            const form = document.querySelector('form') || document;
            const inputs = [...form.querySelectorAll('input')].map(i => ({
                type: i.type || 'text', name: i.name || '', id: i.id || '',
                required: !!i.required,
                placeholder: (i.placeholder || '').slice(0, 60),
            }));
            const textareas = [...form.querySelectorAll('textarea')].map(t => ({
                name: t.name || '', id: t.id || '', required: !!t.required,
            }));
            const selects = [...form.querySelectorAll('select')].map(s => ({
                name: s.name || '', id: s.id || '', required: !!s.required,
                options: s.options.length,
            }));
            const buttons = [...form.querySelectorAll('button')].map(b => ({
                type: b.type || '', text: (b.innerText || '').trim().slice(0, 60),
            }));
            const fileInputs = inputs.filter(i => i.type === 'file').length;
            const controlCount = inputs.length + textareas.length + selects.length;
            return {inputs, textareas, selects, buttons, file_inputs: fileInputs,
                    // Literal <form> element (Ashby's React forms have
                    // none — their inputs live in divs). Do NOT use this
                    // alone to decide a form exists; see controls_present.
                    form_present: !!document.querySelector('form'),
                    // A form's worth of controls is present, <form> or not.
                    controls_present: controlCount > 0};
            }"""
        )
        inventory["captcha"] = self.detect_captcha_detail()
        inventory["url"] = self.current_url()
        inventory["title"] = page.title()
        return inventory

