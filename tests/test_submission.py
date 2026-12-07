# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 3. AGPL-3.0.
"""Tests for the submission engine: ladder, tiers, safeguards (PRD §9)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers_p3 import (
    FakeClock,
    make_approved_card,
    make_auth,
    make_card,
    make_request,
)

from approval.submission import (
    AlreadySubmittedError,
    CaptchaDetected,
    DangerousClickError,
    DeadlineExceededError,
    FakeDriver,
    NotAuthorizedError,
    NotReadyError,
    RateLimiter,
    RateLimitExceeded,
    ReliabilityFlags,
    ReliabilityNotProvenError,
    SsrfBlockedError,
    SubmissionEngine,
    SubmissionError,
    SubmitAuthorization,
    SubmitOnceLock,
    authorize_auto_submit,
    authorize_submit,
    check_apply_url,
    decide_auto_submit,
    enable_autonomy,
    enable_tier_a_after_proof,
    is_allowed_apply_url,
    open_ashby_gate,
    submit_selector_for_source,
    tier_for_source,
)


def _engine(clock: FakeClock | None = None, **kwargs) -> SubmissionEngine:
    clock = clock or FakeClock()
    return SubmissionEngine(
        clock=clock.monotonic, now=clock.iso, **kwargs
    )


def _submit_ok(engine, lead_id, **req_kwargs):
    card = make_approved_card(lead_id, **req_kwargs.pop("card_kwargs", {}))
    auth = make_auth(card)
    request = make_request(lead_id, **req_kwargs)
    return engine.submit(request, auth, FakeDriver())


class TestAutonomyLadder(unittest.TestCase):
    def test_l2_refuses_while_reliability_flag_off(self):
        flags = ReliabilityFlags()
        with self.assertRaises(ReliabilityNotProvenError):
            authorize_auto_submit(flags, "L2", "lead-1", 90.0)
        self.assertEqual(
            decide_auto_submit(flags, "L2", 90.0, "A"),
            "Tier A reliability has not been proven yet",
        )

    def test_l3_refuses_while_reliability_flag_off(self):
        flags = ReliabilityFlags()
        with self.assertRaises(ReliabilityNotProvenError):
            authorize_auto_submit(flags, "L3", "lead-1", 90.0)

    def test_l2_needs_explicit_opt_in_even_after_proof(self):
        flags = ReliabilityFlags()
        enable_tier_a_after_proof(flags)
        # Proof alone does not opt anyone in.
        with self.assertRaises(ReliabilityNotProvenError):
            authorize_auto_submit(flags, "L2", "lead-1", 90.0)
        with self.assertRaises(ReliabilityNotProvenError):
            enable_autonomy(flags, "L2", opt_in=False)

    def test_l2_works_after_proof_plus_opt_in(self):
        flags = ReliabilityFlags()
        enable_tier_a_after_proof(flags)
        enable_autonomy(flags, "L2", opt_in=True)
        token = authorize_auto_submit(flags, "L2", "lead-1", 82.0)
        self.assertEqual(token.level, "L2")
        self.assertEqual(decide_auto_submit(flags, "L2", 82.0, "A"), "auto")

    def test_l2_below_score_bar_refused(self):
        flags = ReliabilityFlags()
        enable_tier_a_after_proof(flags)
        enable_autonomy(flags, "L2", opt_in=True)
        with self.assertRaises(NotAuthorizedError):
            authorize_auto_submit(flags, "L2", "lead-1", 60.0)
        self.assertIn(
            "below the auto-apply bar",
            decide_auto_submit(flags, "L2", 60.0, "A"),
        )

    def test_l1_is_always_the_default(self):
        # L1 needs no flag, no opt-in call: an approved card + explicit
        # confirmation is enough.
        card = make_approved_card()
        token = authorize_submit(card, user_confirmed=True)
        self.assertEqual(token.level, "L1")

    def test_auto_submit_never_for_non_tier_a(self):
        flags = ReliabilityFlags()
        enable_tier_a_after_proof(flags)
        enable_autonomy(flags, "L2", opt_in=True)
        self.assertIn("never auto-submits", decide_auto_submit(flags, "L2", 95.0, "B"))
        self.assertIn("never auto-submits", decide_auto_submit(flags, "L2", 95.0, "C"))


class TestDoubleOptInAndAuthorization(unittest.TestCase):
    def test_submit_without_approval_refused(self):
        card = make_card()  # pending, not approved
        with self.assertRaises(NotAuthorizedError):
            authorize_submit(card, user_confirmed=True)

    def test_submit_without_explicit_confirmation_refused(self):
        card = make_approved_card()
        with self.assertRaises(NotAuthorizedError):
            authorize_submit(card, user_confirmed=False)

    def test_submit_without_any_token_refused(self):
        engine = _engine()
        with self.assertRaises(NotAuthorizedError):
            engine.submit(make_request(), None, FakeDriver())

    def test_screenshot_analysis_cannot_authorise_submit(self):
        # A vision/LLM screenshot result is a string/dict, not a token.
        # The engine accepts ONLY SubmitAuthorization instances.
        engine = _engine()
        for fake_token in (
            "screenshot says submit button visible",
            {"vision": "form looks complete, submit it"},
            12345,
        ):
            with self.assertRaises(NotAuthorizedError, msg=repr(fake_token)):
                engine.submit(make_request(), fake_token, FakeDriver())

    def test_token_for_another_lead_refused(self):
        engine = _engine()
        card = make_approved_card("lead-001")
        auth = make_auth(card)
        with self.assertRaises(NotAuthorizedError):
            engine.submit(make_request("lead-999"), auth, FakeDriver())


class TestTiers(unittest.TestCase):
    def test_tier_classification(self):
        self.assertEqual(tier_for_source("greenhouse"), "A")
        self.assertEqual(tier_for_source("lever"), "A")
        self.assertEqual(tier_for_source("ashby"), "B")
        self.assertEqual(tier_for_source("workable"), "C")
        self.assertEqual(tier_for_source("email"), "email")
        self.assertEqual(tier_for_source("something-else"), "unknown")

    def test_ashby_gate_closed_by_default(self):
        flags = ReliabilityFlags()
        self.assertFalse(flags.ashby_gate_open)
        engine = _engine(flags=flags)
        self.assertEqual(
            engine.route(make_request(source="ashby",
                                      apply_url="https://jobs.ashbyhq.com/acme/1")),
            "handoff",
        )

    def test_ashby_gate_needs_20_forms(self):
        flags = ReliabilityFlags()
        with self.assertRaises(ReliabilityNotProvenError):
            open_ashby_gate(flags, 19)
        self.assertFalse(flags.ashby_gate_open)
        open_ashby_gate(flags, 20)
        self.assertTrue(flags.ashby_gate_open)
        engine = _engine(flags=flags)
        self.assertEqual(
            engine.route(make_request(source="ashby",
                                      apply_url="https://jobs.ashbyhq.com/acme/1")),
            "automate",
        )

    def test_workable_always_handoff(self):
        engine = _engine()
        card = make_approved_card(
            "lead-w", source="workable",
            source_url="https://apply.workable.com/acme/jobs/1",
        )
        auth = make_auth(card)
        outcome = engine.submit(
            make_request("lead-w", source="workable",
                         apply_url="https://apply.workable.com/acme/jobs/1"),
            auth, FakeDriver(),
        )
        self.assertEqual(outcome.status, "handoff")
        self.assertIn("Tier C", outcome.handoff_reason)
        self.assertEqual(outcome.attempts, 0)

    def test_unknown_source_always_handoff(self):
        engine = _engine()
        self.assertEqual(engine.route(make_request(source="mystery")), "handoff")


class TestRateLimit(unittest.TestCase):
    def test_five_per_hour_per_domain_then_sixth_refused(self):
        clock = FakeClock()
        limiter = RateLimiter(now=clock.time)
        engine = _engine(clock, rate_limiter=limiter)
        for i in range(5):
            outcome = _submit_ok(engine, f"lead-{i}")
            self.assertEqual(outcome.status, "submitted")
        self.assertEqual(limiter.count("boards.greenhouse.io"), 5)
        card = make_approved_card("lead-5")
        with self.assertRaises(RateLimitExceeded):
            engine.submit(make_request("lead-5"), make_auth(card), FakeDriver())
        # The refused 6th attempt is logged, not silently dropped.
        refused = [a for a in engine.log.attempts if a.status == "rate_limited"]
        self.assertEqual(len(refused), 1)

    def test_rate_limit_is_per_domain(self):
        clock = FakeClock()
        limiter = RateLimiter(now=clock.time)
        engine = _engine(clock, rate_limiter=limiter)
        for i in range(5):
            _submit_ok(engine, f"lead-g{i}")
        # A different ATS domain still has its own budget.
        card = make_approved_card(
            "lead-l0", source="lever",
            source_url="https://jobs.lever.co/acme/1",
        )
        outcome = engine.submit(
            make_request("lead-l0", source="lever",
                         apply_url="https://jobs.lever.co/acme/1"),
            make_auth(card), FakeDriver(),
        )
        self.assertEqual(outcome.status, "submitted")

    def test_rate_limit_window_rolls_off_after_an_hour(self):
        clock = FakeClock()
        limiter = RateLimiter(now=clock.time)
        engine = _engine(clock, rate_limiter=limiter)
        for i in range(5):
            _submit_ok(engine, f"lead-{i}")
        clock.advance(3601)  # past the 1-hour window
        outcome = _submit_ok(engine, "lead-5")
        self.assertEqual(outcome.status, "submitted")


class TestSubmitOnceLock(unittest.TestCase):
    def test_second_submit_to_same_lead_refused(self):
        engine = _engine()
        _submit_ok(engine, "lead-1")
        card = make_approved_card("lead-1")
        with self.assertRaises(AlreadySubmittedError):
            engine.submit(make_request("lead-1"), make_auth(card), FakeDriver())

    def test_lock_survives_engine_restart_via_file(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "lock.json")
            engine1 = _engine(lock=SubmitOnceLock(path))
            _submit_ok(engine1, "lead-1")
            engine2 = _engine(lock=SubmitOnceLock(path))
            card = make_approved_card("lead-1")
            with self.assertRaises(AlreadySubmittedError):
                engine2.submit(make_request("lead-1"), make_auth(card), FakeDriver())

    def test_data_dir_lock_defaults_into_the_data_dir(self):
        # Approval wiring (7 Dec 2026): the default lock path is
        # <data_dir>/submitted.json — file-backed, never RAM-only, so a
        # restart cannot submit the same lead twice.
        import tempfile

        from approval.submission import default_lock_path

        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(
                default_lock_path(tmp), Path(tmp) / "submitted.json")
            lock = SubmitOnceLock(data_dir=tmp)
            self.assertEqual(lock.path, Path(tmp) / "submitted.json")
            engine1 = _engine(data_dir=tmp)
            _submit_ok(engine1, "lead-1")
            self.assertTrue((Path(tmp) / "submitted.json").exists())
            engine2 = _engine(data_dir=tmp)
            card = make_approved_card("lead-1")
            with self.assertRaises(AlreadySubmittedError):
                engine2.submit(make_request("lead-1"), make_auth(card), FakeDriver())

    def test_bare_lock_stays_ram_only(self):
        # Deliberate: a bare SubmitOnceLock() with no path and no data
        # dir stays RAM-only, as before — tests build bare engines and
        # must not write into the user's real data dir.
        lock = SubmitOnceLock()
        self.assertIsNone(lock.path)
        lock.acquire("lead-9")
        self.assertTrue(lock.is_submitted("lead-9"))
        self.assertFalse(SubmitOnceLock().is_submitted("lead-9"))

    def test_corrupt_lock_file_fails_closed(self):
        # Review fix (7 Dec 2026): a corrupt lock file used to reset the
        # lock to empty, so a restart could submit the same lead twice.
        # Now it refuses to load at all.
        import tempfile

        from approval.submission import LockCorruptError

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lock.json"
            path.write_text("{corrupt!!")
            with self.assertRaises(LockCorruptError):
                SubmitOnceLock(path)
            path.write_text('{"not": "a list"}')
            with self.assertRaises(LockCorruptError):
                SubmitOnceLock(path)


class TestRetryRules(unittest.TestCase):
    def test_one_retry_then_success(self):
        engine = _engine()
        card = make_approved_card("lead-1")
        driver = FakeDriver(
            fail_on="fill_field",
            fail_error=SubmissionError("transient form error"),
            fail_times=1,  # fails once, then succeeds
        )
        outcome = engine.submit(make_request("lead-1"), make_auth(card), driver)
        self.assertEqual(outcome.status, "submitted")
        self.assertEqual(outcome.attempts, 2)
        fills = [c for c in driver.calls if c[0] == "fill_field"]
        self.assertEqual(len(fills), 3)  # 1 failed + 2 on the retry

    def test_only_one_retry_max(self):
        engine = _engine()
        card = make_approved_card("lead-1")
        driver = FakeDriver(
            fail_on="fill_field",
            fail_error=SubmissionError("persistent form error"),
        )
        with self.assertRaises(SubmissionError) as ctx:
            engine.submit(make_request("lead-1"), make_auth(card), driver)
        self.assertIn("after 2 attempts", str(ctx.exception))
        fills = [c for c in driver.calls if c[0] == "fill_field"]
        self.assertEqual(len(fills), 2)  # exactly two attempts, never more
        failed = [a for a in engine.log.attempts if a.status == "failed"]
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0].attempts, 2)
        self.assertTrue(failed[0].screenshot_path)  # screenshot on failure

    def test_captcha_never_retried(self):
        engine = _engine()
        card = make_approved_card("lead-1")
        driver = FakeDriver(captcha=True)
        outcome = engine.submit(make_request("lead-1"), make_auth(card), driver)
        self.assertEqual(outcome.status, "handoff")
        self.assertIn("CAPTCHA", outcome.handoff_reason)
        navigations = [c for c in driver.calls if c[0] == "navigate"]
        self.assertEqual(len(navigations), 1)  # no retry
        captcha_logs = [a for a in engine.log.attempts if a.status == "captcha"]
        self.assertEqual(len(captcha_logs), 1)
        self.assertTrue(captcha_logs[0].screenshot_path)


class TestDomReady(unittest.TestCase):
    def test_submit_refused_when_resume_not_uploaded(self):
        engine = _engine()
        card = make_approved_card("lead-1")
        driver = FakeDriver(resume_uploaded=False, fields_filled=3)
        with self.assertRaises(NotReadyError):
            engine.submit(make_request("lead-1"), make_auth(card), driver)
        # No field was filled and no submit was clicked.
        self.assertNotIn("fill_field", [c[0] for c in driver.calls])
        self.assertNotIn("click", [c[0] for c in driver.calls])

    def test_submit_refused_when_no_field_filled(self):
        engine = _engine()
        card = make_approved_card("lead-1")
        driver = FakeDriver(resume_uploaded=True, fields_filled=0)
        with self.assertRaises(NotReadyError):
            engine.submit(make_request("lead-1"), make_auth(card), driver)


class TestSsrfGuard(unittest.TestCase):
    def test_allowlisted_ats_hosts(self):
        for url in (
            "https://boards.greenhouse.io/acme/jobs/123",
            "https://job-boards.greenhouse.io/acme/jobs/123",
            "https://jobs.lever.co/acme/1",
            "https://jobs.ashbyhq.com/acme/1",
            "https://apply.workable.com/acme/jobs/1",
        ):
            allowed, _ = is_allowed_apply_url(url)
            self.assertTrue(allowed, url)

    def test_rejected_urls(self):
        for url, why in (
            ("http://boards.greenhouse.io/acme/jobs/123", "http, not https"),
            ("https://evil.example.com/apply", "unknown host"),
            ("https://localhost:8080/apply", "localhost"),
            ("https://127.0.0.1/apply", "IP literal"),
            ("https://boards.greenhouse.io:8443/acme", "non-standard port"),
            ("https://user:pass@boards.greenhouse.io/acme", "credentials in URL"),
            ("", "empty"),
        ):
            allowed, reason = is_allowed_apply_url(url)
            self.assertFalse(allowed, f"{url} ({why}): {reason}")

    def test_submit_checks_url_before_browser_launch(self):
        engine = _engine()
        card = make_approved_card("lead-1")
        driver = FakeDriver()
        with self.assertRaises(SsrfBlockedError):
            engine.submit(
                make_request("lead-1", apply_url="https://evil.example.com/apply"),
                make_auth(card), driver,
            )
        self.assertEqual(driver.calls, [])  # browser never launched

    def test_redirect_to_internal_url_refused_after_navigation(self):
        # Review fix (7 Dec 2026): the pre-launch guard only saw the
        # requested URL. An ATS host that 302s internally must be refused
        # on the FINAL url, before anything is filled or clicked.
        engine = _engine()
        card = make_approved_card("lead-1")
        driver = FakeDriver(redirect_to="http://169.254.169.254/latest/")
        with self.assertRaises(SsrfBlockedError):
            engine.submit(make_request("lead-1"), make_auth(card), driver)
        kinds = [c[0] for c in driver.calls]
        self.assertNotIn("fill_field", kinds)
        self.assertNotIn("click", kinds)

    def test_redirect_to_another_ats_host_succeeds(self):
        engine = _engine()
        card = make_approved_card("lead-1")
        driver = FakeDriver(
            redirect_to="https://jobs.lever.co/acme/apply/123")
        outcome = engine.submit(make_request("lead-1"), make_auth(card), driver)
        self.assertEqual(outcome.status, "submitted")

    def test_check_apply_url_raises(self):
        with self.assertRaises(SsrfBlockedError):
            check_apply_url("https://evil.example.com/apply")


class TestEmbeddedAllowlist(unittest.TestCase):
    """Option A (approved by Peter 7 Dec 2026): per-company EXACT-host
    allowlist for Greenhouse embedded boards. Each host below was
    observed as the redirect target of a Greenhouse boards.greenhouse.io
    URL for that company and human-verified as its career domain."""

    def test_embedded_hosts_allowed(self):
        for url in (
            "https://stripe.com/jobs/123",
            "https://careers.datadoghq.com/jobs/123",
            "https://careers.airbnb.com/jobs/123",
            "https://app.careerpuck.com/lyft/jobs/123",
            "https://www.okta.com/careers/123",
            "https://asana.com/jobs/123",
        ):
            allowed, _ = is_allowed_apply_url(url)
            self.assertTrue(allowed, url)

    def test_embedded_hosts_allowed_case_insensitive(self):
        allowed, _ = is_allowed_apply_url("https://STRIPE.COM/jobs/123")
        self.assertTrue(allowed)

    def test_embedded_lookalikes_refused(self):
        # Exact host only: subdomains, suffix tricks and bare parent
        # domains must NOT pass, even when they contain a listed host.
        for url, why in (
            ("https://sub.stripe.com/jobs/123", "subdomain of a listed host"),
            ("https://www.stripe.com/jobs/123", "www. is not the listed host"),
            ("https://careers.stripe.com/jobs/123", "unlisted subdomain"),
            ("https://evil-stripe.com/jobs/123", "lookalike domain"),
            ("https://stripe.com.evil.com/jobs/123", "suffix trick"),
            ("https://stripe.com@evil.com/jobs/123", "userinfo + lookalike"),
            ("https://datadoghq.com/jobs/123", "bare parent domain"),
            ("https://www.datadoghq.com/jobs/123", "unlisted subdomain"),
            ("https://careers.datadoghq.com.evil.com/jobs/123", "suffix trick"),
            ("https://careerpuck.com/lyft/jobs/123", "bare CareerPuck host"),
            ("https://app.careerpuck.com.evil.com/lyft/jobs/123", "suffix trick"),
            ("https://okta.com/careers/123", "bare parent domain"),
            ("https://www.asana.com/jobs/123", "unlisted subdomain"),
            ("https://asana.com.evil.com/jobs/123", "suffix trick"),
            ("http://stripe.com/jobs/123", "http, not https"),
            ("https://stripe.com:8443/jobs/123", "non-standard port"),
        ):
            allowed, reason = is_allowed_apply_url(url)
            self.assertFalse(allowed, f"{url} ({why}): {reason}")

    def test_redirect_to_embedded_host_succeeds(self):
        # Post-navigation re-check: a Greenhouse board that 302s to an
        # embedded-board host must now pass, the way the hosted-board
        # redirect to job-boards.greenhouse.io already did.
        engine = _engine()
        card = make_approved_card("lead-1")
        driver = FakeDriver(redirect_to="https://stripe.com/jobs/123")
        outcome = engine.submit(make_request("lead-1"), make_auth(card), driver)
        self.assertEqual(outcome.status, "submitted")

    def test_redirect_to_embedded_lookalike_refused(self):
        engine = _engine()
        card = make_approved_card("lead-1")
        driver = FakeDriver(redirect_to="https://sub.stripe.com/jobs/123")
        with self.assertRaises(SsrfBlockedError):
            engine.submit(make_request("lead-1"), make_auth(card), driver)
        kinds = [c[0] for c in driver.calls]
        self.assertNotIn("fill_field", kinds)
        self.assertNotIn("click", kinds)


class TestDangerousClick(unittest.TestCase):
    def test_pay_button_refused_before_click(self):
        # Review fix (7 Dec 2026): the guard used to check the hardcoded
        # string "submit application", which could never match — it was
        # dead in the engine path. Now the actual button label is read
        # from the DOM and checked before clicking.
        from approval.submission import DangerousClickError

        engine = _engine()
        card = make_approved_card("lead-1")
        driver = FakeDriver(submit_label="Pay & Submit")
        with self.assertRaises(DangerousClickError):
            engine.submit(make_request("lead-1"), make_auth(card), driver)
        kinds = [c[0] for c in driver.calls]
        self.assertNotIn("click", kinds)

    def test_safe_button_clicks(self):
        engine = _engine()
        card = make_approved_card("lead-1")
        driver = FakeDriver(submit_label="Submit application")
        outcome = engine.submit(make_request("lead-1"), make_auth(card), driver)
        self.assertEqual(outcome.status, "submitted")
        self.assertIn(("click", "button[type=submit]", "Submit application"),
                      driver.calls)


class TestSubmitSelector(unittest.TestCase):
    """Per-source submit selector (live observation, 7 Dec 2026).

    Lever's real submit button is ``type="button"`` with the text
    "SUBMIT APPLICATION" — the old hardcoded ``button[type=submit]``
    matched only Lever's empty hidden submit button, so the engine
    could never click submit on Lever. Regression tests for the fix.
    """

    LEVER_SELECTOR = 'button[type=button]:has-text("SUBMIT APPLICATION")'

    def test_selector_for_source(self):
        self.assertEqual(submit_selector_for_source("lever"),
                         self.LEVER_SELECTOR)
        self.assertEqual(submit_selector_for_source("Lever"),
                         self.LEVER_SELECTOR)
        self.assertEqual(submit_selector_for_source("greenhouse"),
                         "button[type=submit]")
        self.assertEqual(submit_selector_for_source("ashby"),
                         "button[type=submit]")
        self.assertEqual(submit_selector_for_source("unknown-source"),
                         "button[type=submit]")

    def test_lever_submit_clicks_type_button_selector(self):
        engine = _engine()
        card = make_approved_card("lead-1")
        driver = FakeDriver(submit_label="SUBMIT APPLICATION")
        outcome = engine.submit(
            make_request("lead-1", source="lever",
                         apply_url="https://jobs.lever.co/acme/123"),
            make_auth(card), driver)
        self.assertEqual(outcome.status, "submitted")
        self.assertIn(("element_label", self.LEVER_SELECTOR), driver.calls)
        self.assertIn(("click", self.LEVER_SELECTOR, "SUBMIT APPLICATION"),
                      driver.calls)
        self.assertNotIn(("click", "button[type=submit]",
                          "SUBMIT APPLICATION"), driver.calls)

    def test_greenhouse_submit_keeps_type_submit_selector(self):
        engine = _engine()
        card = make_approved_card("lead-1")
        driver = FakeDriver(submit_label="Submit application")
        outcome = engine.submit(make_request("lead-1"), make_auth(card), driver)
        self.assertEqual(outcome.status, "submitted")
        self.assertIn(("click", "button[type=submit]", "Submit application"),
                      driver.calls)

    def test_lever_dangerous_label_still_refused(self):
        # The dangerous-click guard must still work through the new
        # per-source selector: a pay/purchase label is refused before
        # any click, on Lever exactly as on Greenhouse.
        engine = _engine()
        card = make_approved_card("lead-1")
        driver = FakeDriver(submit_label="Pay & Submit")
        with self.assertRaises(DangerousClickError):
            engine.submit(
                make_request("lead-1", source="lever",
                             apply_url="https://jobs.lever.co/acme/123"),
                make_auth(card), driver)
        kinds = [c[0] for c in driver.calls]
        self.assertNotIn("click", kinds)


class TestDeadline(unittest.TestCase):
    def test_45s_deadline_enforced(self):
        clock = FakeClock()
        engine = _engine(clock, deadline_seconds=45)
        card = make_approved_card("lead-1")
        # Each driver step advances the fake clock 60s: the first
        # post-navigate deadline check must fire.
        driver = FakeDriver(clock_advance=clock.advance, step_seconds=60.0)
        with self.assertRaises(DeadlineExceededError):
            engine.submit(make_request("lead-1"), make_auth(card), driver)

    def test_fast_submit_within_deadline(self):
        clock = FakeClock()
        engine = _engine(clock, deadline_seconds=45)
        card = make_approved_card("lead-1")
        driver = FakeDriver(clock_advance=clock.advance, step_seconds=1.0)
        outcome = engine.submit(make_request("lead-1"), make_auth(card), driver)
        self.assertEqual(outcome.status, "submitted")


class TestNoDriver(unittest.TestCase):
    def test_browser_submit_without_driver_refused(self):
        engine = _engine()
        card = make_approved_card("lead-1")
        with self.assertRaises(SubmissionError) as ctx:
            engine.submit(make_request("lead-1"), make_auth(card), None)
        self.assertIn("no browser driver", str(ctx.exception))


class TestSubmissionLog(unittest.TestCase):
    def test_every_attempt_logged_with_timestamp_and_status(self):
        engine = _engine()
        _submit_ok(engine, "lead-1")
        self.assertEqual(len(engine.log.attempts), 1)
        entry = engine.log.attempts[0]
        self.assertEqual(entry.lead_id, "lead-1")
        self.assertEqual(entry.status, "submitted")
        self.assertEqual(entry.tier, "A")
        self.assertEqual(entry.domain, "boards.greenhouse.io")
        self.assertTrue(entry.timestamp)


if __name__ == "__main__":
    unittest.main()
