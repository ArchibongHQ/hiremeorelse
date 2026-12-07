# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 3 live proof. AGPL-3.0.
"""Tests for the real Playwright driver (PRD §9; live proof 7 Dec 2026).

Two layers:

- **Offline fixture tests** (always run): the driver against local HTML
  set via ``page.set_content`` / ``data:`` URLs — no network. These
  prove CAPTCHA detection (hCaptcha / Turnstile / reCAPTCHA, and that
  the word "captcha" in page text is NOT a signal), DOM readiness, and
  the form inventory, deterministically.
- **Live tests** (only with ``HIREMEORELSE_LIVE=1``): one real page
  load and one real Ashby form load. Skipped by default so the suite
  stays green without network or a browser.

Nothing here fills a real form, clicks a real submit, or solves a
CAPTCHA. The live tests only load pages and read the DOM.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from approval.live_driver import PlaywrightDriver
    from approval.submission import (
        BrowserDriver,
        CaptchaDetected,
        DriverReadiness,
    )

    # live_driver imports playwright lazily inside PlaywrightDriver.__init__,
    # so importing it succeeds even when the package is absent — check the
    # package itself so the skip guard below is honest.
    _PLAYWRIGHT_AVAILABLE = importlib.util.find_spec("playwright") is not None
except ImportError:
    _PLAYWRIGHT_AVAILABLE = False

LIVE = os.environ.get("HIREMEORELSE_LIVE") == "1"

PLAIN_FORM_HTML = """<html><body>
<form action="/apply" method="post">
  <input type="text" name="name" value="">
  <input type="email" name="email" value="">
  <input type="file" name="resume">
  <textarea name="cover"></textarea>
  <button type="submit">Submit application</button>
</form></body></html>"""

HCAPTCHA_HTML = """<html><body>
<form><input type="text" name="name"></form>
<iframe src="https://newassets.hcaptcha.com/captcha/v1/abc/index.html"></iframe>
</body></html>"""

TURNSTILE_HTML = """<html><body>
<form><input type="text" name="name"></form>
<div class="cf-turnstile" data-sitekey="0x4AAAAAA"></div>
</body></html>"""

RECAPTCHA_HTML = """<html><body>
<form><input type="text" name="name"></form>
<div class="g-recaptcha" data-sitekey="6Le..."></div>
</body></html>"""

RECAPTCHA_NET_HTML = """<html><body>
<div><input type="text" name="name"></div>
<iframe src="https://www.recaptcha.net/recaptcha/enterprise/anchor?ar=1&k=6Lez..."></iframe>
</body></html>"""

# Ashby-style: React form with no literal <form> element — inputs live
# in divs. controls_present must be True while form_present is False.
FORMLESS_HTML = """<html><body>
<div class="application">
  <input type="text" name="_systemfield_name">
  <input type="email" name="_systemfield_email">
  <input type="file" id="_systemfield_resume">
  <button type="submit">Submit Application</button>
</div></body></html>"""

# The word "captcha" in a job description must NOT trip detection:
# detection is DOM-selector based, never page-text based.
WORD_ONLY_HTML = """<html><body>
<h1>Security Engineer</h1>
<p>You will build our captcha-solving detection pipeline and review
bot-challenge metrics. Experience with hCaptcha integrations a plus.</p>
<form><input type="text" name="name"></form>
</body></html>"""


@unittest.skipUnless(_PLAYWRIGHT_AVAILABLE, "Playwright not installed")
class TestPlaywrightDriverFixtures(unittest.TestCase):
    """Offline driver behaviour against fixture HTML (no network)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.driver = PlaywrightDriver()
        cls.driver.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.driver.close()

    def set_html(self, html: str) -> None:
        self.driver._page.set_content(html)

    def test_is_a_browser_driver(self) -> None:
        self.assertIsInstance(self.driver, BrowserDriver)

    def test_detect_captcha_none_on_plain_form(self) -> None:
        self.set_html(PLAIN_FORM_HTML)
        self.assertFalse(self.driver.detect_captcha())
        self.assertEqual(self.driver.detect_captcha_detail(), "")

    def test_detect_captcha_hcaptcha_iframe(self) -> None:
        self.set_html(HCAPTCHA_HTML)
        self.assertTrue(self.driver.detect_captcha())
        self.assertEqual(self.driver.detect_captcha_detail(), "hCaptcha iframe")

    def test_detect_captcha_turnstile(self) -> None:
        self.set_html(TURNSTILE_HTML)
        self.assertTrue(self.driver.detect_captcha())
        self.assertEqual(self.driver.detect_captcha_detail(),
                         "Cloudflare Turnstile container")

    def test_detect_captcha_recaptcha(self) -> None:
        self.set_html(RECAPTCHA_HTML)
        self.assertTrue(self.driver.detect_captcha())
        self.assertEqual(self.driver.detect_captcha_detail(),
                         "reCAPTCHA container")

    def test_detect_captcha_recaptcha_net_iframe(self) -> None:
        # Ashby serves reCAPTCHA Enterprise from recaptcha.net, not
        # google.com — the detector must name it reCAPTCHA, not generic.
        self.set_html(RECAPTCHA_NET_HTML)
        self.assertTrue(self.driver.detect_captcha())
        self.assertEqual(self.driver.detect_captcha_detail(),
                         "reCAPTCHA iframe")

    def test_word_captcha_in_text_is_not_a_signal(self) -> None:
        self.set_html(WORD_ONLY_HTML)
        self.assertFalse(self.driver.detect_captcha())

    def test_readiness_empty_form_is_not_ready(self) -> None:
        self.set_html(PLAIN_FORM_HTML)
        readiness = self.driver.check_readiness()
        self.assertIsInstance(readiness, DriverReadiness)
        self.assertFalse(readiness.ready)
        self.assertFalse(readiness.resume_uploaded)
        self.assertEqual(readiness.fields_filled, 0)

    def test_readiness_after_fill_and_upload(self) -> None:
        self.set_html(PLAIN_FORM_HTML)
        with tempfile.NamedTemporaryFile(
            suffix=".pdf", delete=False
        ) as tmp:
            tmp.write(b"%PDF-1.4 fake resume for a driver test\n")
            tmp_path = tmp.name
        try:
            self.driver.upload_file("input[type=file]", tmp_path)
            self.driver.fill_field('input[name="name"]', "Ada Lovelace")
            readiness = self.driver.check_readiness()
            self.assertTrue(readiness.resume_uploaded)
            self.assertGreaterEqual(readiness.fields_filled, 1)
            self.assertTrue(readiness.ready)
        finally:
            os.unlink(tmp_path)

    def test_element_label_returns_real_button_text(self) -> None:
        self.set_html(PLAIN_FORM_HTML)
        self.assertEqual(
            self.driver.element_label("button[type=submit]"),
            "Submit application",
        )

    def test_inspect_form_inventory(self) -> None:
        self.set_html(PLAIN_FORM_HTML)
        inv = self.driver.inspect_form()
        self.assertTrue(inv["form_present"])
        self.assertTrue(inv["controls_present"])
        self.assertEqual(inv["file_inputs"], 1)
        self.assertEqual(len(inv["inputs"]), 3)
        self.assertEqual(len(inv["textareas"]), 1)
        self.assertEqual(inv["buttons"][0]["text"], "Submit application")
        self.assertEqual(inv["captcha"], "")

    def test_inspect_formless_react_form(self) -> None:
        # Ashby-style: no <form> element, but the controls are there.
        self.set_html(FORMLESS_HTML)
        inv = self.driver.inspect_form()
        self.assertFalse(inv["form_present"])
        self.assertTrue(inv["controls_present"])
        self.assertEqual(inv["file_inputs"], 1)
        self.assertEqual(inv["buttons"][0]["type"], "submit")
        self.assertEqual(inv["buttons"][0]["text"], "Submit Application")
        # The resume file input is addressable by id even with no name.
        file_ids = [i["id"] for i in inv["inputs"] if i["type"] == "file"]
        self.assertEqual(file_ids, ["_systemfield_resume"])

    def test_wait_for_mount(self) -> None:
        self.set_html(PLAIN_FORM_HTML)
        self.assertTrue(self.driver.wait_for_mount("input", timeout_ms=2000))
        self.assertFalse(
            self.driver.wait_for_mount("input#does-not-exist", timeout_ms=1000)
        )

    def test_navigate_raises_captcha_detected(self) -> None:
        # data: URL keeps this offline: navigate must raise the moment
        # the challenge is in the DOM, before anything is filled.
        import urllib.parse

        url = "data:text/html," + urllib.parse.quote(HCAPTCHA_HTML)
        with self.assertRaises(CaptchaDetected) as ctx:
            self.driver.navigate(url)
        self.assertIn("hCaptcha", str(ctx.exception))

    def test_current_url_after_data_navigation(self) -> None:
        import urllib.parse

        url = "data:text/html," + urllib.parse.quote(PLAIN_FORM_HTML)
        self.driver.navigate(url)
        self.assertTrue(self.driver.current_url().startswith("data:text/html"))


@unittest.skipUnless(
    _PLAYWRIGHT_AVAILABLE and LIVE,
    "live tests need Playwright + HIREMEORELSE_LIVE=1",
)
class TestPlaywrightDriverLive(unittest.TestCase):
    """Live smoke tests: real pages, read-only (load + inspect only)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.driver = PlaywrightDriver()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.driver.close()

    def test_live_example_com_loads(self) -> None:
        self.driver.navigate("https://example.com")
        self.assertIn("Example", self.driver._page.title())

    def test_live_ashby_form_loads_and_reports_honestly(self) -> None:
        # One real Ashby apply URL from the matrix pool. The assertion
        # is about honest reporting, not about the page being clean:
        # either it loads with an inspectable form, or the driver raises
        # CaptchaDetected and the test records that signal.
        pool = (
            Path(__file__).resolve().parent.parent
            / "live_proof" / "fixtures" / "ashby_matrix_pool.json"
        )
        import json

        forms = json.loads(pool.read_text())["forms"]
        url = forms[0]["apply_url"]
        captcha = ""
        try:
            self.driver.navigate(url)
        except CaptchaDetected as exc:
            captcha = str(exc)
        inv = self.driver.inspect_form()
        self.assertIsInstance(inv["form_present"], bool)
        if captcha:
            self.assertNotEqual(inv["captcha"], "")
        else:
            # Ashby's React forms have no literal <form> element — the
            # controls are what count (see controls_present).
            self.assertTrue(inv["controls_present"])
            self.assertGreaterEqual(inv["file_inputs"], 1)


if __name__ == "__main__":
    unittest.main()
