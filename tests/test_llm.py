"""LLM adapter + CLI backend tests (Plan §2 D9). Stdlib unittest only.

No real API keys, no network calls: the HTTP adapter is tested with a
fake transport, the CLI backends with a fake runner.
"""

import json
import unittest

from hiremeorelse.llm import (
    CLI_TOS_WARNING,
    BudgetCapExceeded,
    CliBackendNotOptedIn,
    CliLlmClient,
    CostLedger,
    HttpOpenAICompatibleClient,
    LLMError,
    LLMResponse,
    build_llm_client,
)


def fake_transport_ok(url, payload, headers):
    body = json.dumps(
        {
            "choices": [{"message": {"content": "tailored bullet"}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50},
        }
    ).encode()
    return body


def fake_transport_bad_json(url, payload, headers):
    return b"not json"


class TestHttpAdapter(unittest.TestCase):
    def test_complete_returns_text_and_usage(self):
        client = HttpOpenAICompatibleClient(
            "openai", "model-x", api_key="fake-key-for-test-only",
            ledger=CostLedger(daily_budget_usd=5.0), rate_per_1k_usd=0.01,
            transport=fake_transport_ok,
        )
        resp = client.complete("Tailor this CV.", purpose="tailoring")
        self.assertEqual(resp.text, "tailored bullet")
        self.assertEqual((resp.prompt_tokens, resp.completion_tokens), (100, 50))
        self.assertAlmostEqual(resp.cost_usd, 0.0015)
        self.assertFalse(resp.cost_unknown)

    def test_cost_accounting_accumulates(self):
        ledger = CostLedger(daily_budget_usd=5.0)
        client = HttpOpenAICompatibleClient(
            "openai", "model-x", api_key="fake", ledger=ledger,
            rate_per_1k_usd=0.01, transport=fake_transport_ok,
        )
        client.complete("one")
        client.complete("two")
        self.assertAlmostEqual(ledger.spent_today_usd, 0.003)
        self.assertEqual(len(ledger.records), 2)

    def test_budget_cap_hard_stop_makes_no_call(self):
        calls = []
        ledger = CostLedger(daily_budget_usd=0.001)
        client = HttpOpenAICompatibleClient(
            "openai", "model-x", api_key="fake", ledger=ledger,
            rate_per_1k_usd=1.0,
            transport=lambda *a: calls.append(a) or fake_transport_ok(*a),
        )
        # Estimated cost for max_tokens=1024 at $1/1k = $1.024 > $0.001 cap.
        with self.assertRaises(BudgetCapExceeded):
            client.complete("hello")
        self.assertEqual(calls, [])

    def test_budget_cap_blocks_after_spending(self):
        ledger = CostLedger(daily_budget_usd=0.002)
        ledger.spent_today_usd = 0.0019
        client = HttpOpenAICompatibleClient(
            "openai", "model-x", api_key="fake", ledger=ledger,
            rate_per_1k_usd=0.01, transport=fake_transport_ok,
        )
        with self.assertRaises(BudgetCapExceeded):
            client.complete("hello", max_tokens=100)

    def test_empty_prompt_rejected(self):
        client = HttpOpenAICompatibleClient(
            "ollama", "model-x", api_key="", transport=fake_transport_ok
        )
        with self.assertRaises(LLMError):
            client.complete("   ")

    def test_malformed_response_raises(self):
        client = HttpOpenAICompatibleClient(
            "openai", "model-x", api_key="fake", transport=fake_transport_bad_json
        )
        with self.assertRaises(LLMError):
            client.complete("hello")

    def test_model_required_never_hardcoded(self):
        with self.assertRaises(LLMError):
            HttpOpenAICompatibleClient("openai", "", api_key="fake")

    def test_api_key_required_for_remote_providers(self):
        with self.assertRaises(LLMError):
            HttpOpenAICompatibleClient("openai", "model-x", api_key="")

    def test_ollama_needs_no_key(self):
        client = HttpOpenAICompatibleClient(
            "ollama", "model-x", api_key="", transport=fake_transport_ok
        )
        self.assertEqual(client.complete("hi").text, "tailored bullet")

    def test_api_backend_has_no_warning(self):
        client = HttpOpenAICompatibleClient(
            "openai", "model-x", api_key="fake", transport=fake_transport_ok
        )
        self.assertEqual(client.warning, "")

    def test_interface_shape(self):
        resp = LLMResponse(text="x", model="m", provider="openai")
        self.assertTrue(hasattr(resp, "cost_usd") and hasattr(resp, "prompt_tokens"))


class TestCliBackend(unittest.TestCase):
    def test_warning_text_present_and_explicit(self):
        for word in ("WARNING", "Account-suspension", "opt-in", "paid account"):
            self.assertIn(word, CLI_TOS_WARNING)

    def test_opt_in_required(self):
        with self.assertRaises(CliBackendNotOptedIn):
            CliLlmClient("claude")
        with self.assertRaises(CliBackendNotOptedIn):
            CliLlmClient("codex", opt_in=False)

    def test_opted_in_client_exposes_warning(self):
        client = CliLlmClient("claude", opt_in=True, runner=lambda argv, p: "done")
        self.assertEqual(client.warning, CLI_TOS_WARNING)
        self.assertTrue(client.warning)

    def test_all_four_backends_construct(self):
        for backend in ("claude", "codex", "gemini", "copilot"):
            client = CliLlmClient(backend, opt_in=True, runner=lambda argv, p: "ok")
            self.assertEqual(client.complete("hi").text, "ok")
            self.assertTrue(client.complete("hi").cost_unknown)

    def test_unknown_backend_rejected(self):
        with self.assertRaises(LLMError):
            CliLlmClient("grok", opt_in=True)

    def test_cli_cost_is_unknown_never_counted(self):
        client = CliLlmClient("gemini", opt_in=True, runner=lambda argv, p: "out")
        resp = client.complete("hi")
        self.assertEqual(resp.cost_usd, 0.0)
        self.assertTrue(resp.cost_unknown)

    def test_cli_runner_receives_prompt(self):
        seen = {}
        def runner(argv, prompt):
            seen["argv"] = argv
            seen["prompt"] = prompt
            return "result"
        CliLlmClient("codex", opt_in=True, runner=runner).complete("my prompt")
        self.assertEqual(seen["prompt"], "my prompt")
        self.assertIn("codex", seen["argv"][0])


class TestBuildLlmClient(unittest.TestCase):
    """Review fix (7 Dec 2026): the daily budget cap existed only in
    tests — nothing in production read Preferences.llm_budget_usd_per_day
    and a directly built client defaulted to an infinite budget."""

    def _prefs(self, provider="openai", model="gpt-4o-mini", budget=5.0):
        from hiremeorelse.config import Preferences

        return Preferences(
            roles=["Software Engineer"], locations=["Remote"],
            llm_provider=provider, llm_model=model,
            llm_budget_usd_per_day=budget,
        )

    def test_factory_wires_the_preference_budget(self):
        client = build_llm_client(
            self._prefs(), api_key="k-test", transport=fake_transport_ok,
            rate_per_1k_usd=1.0)
        self.assertEqual(client.ledger.daily_budget_usd, 5.0)
        self.assertNotEqual(client.ledger.daily_budget_usd, float("inf"))

    def test_factory_budget_hard_stop_makes_no_call(self):
        seen = []
        client = build_llm_client(
            self._prefs(budget=0.01), api_key="k-test",
            transport=lambda *a: seen.append(a) or fake_transport_ok(*a),
            rate_per_1k_usd=1.0)
        client.ledger.spent_today_usd = 0.01
        with self.assertRaises(BudgetCapExceeded):
            client.complete("hello")
        self.assertEqual(seen, [])

    def test_factory_cli_needs_opt_in_and_counts_calls(self):
        with self.assertRaises(CliBackendNotOptedIn):
            build_llm_client(self._prefs(provider="claude", model="claude"))
        client = build_llm_client(
            self._prefs(provider="claude", model="claude"), opt_in_cli=True)
        self.assertIsInstance(client, CliLlmClient)
        self.assertEqual(client.calls_today, 0)

    def test_cli_call_cap_enforced(self):
        client = CliLlmClient(
            "codex", opt_in=True, runner=lambda argv, p: "ok",
            max_calls_per_day=1)
        client.complete("one")
        self.assertEqual(client.calls_today, 1)
        with self.assertRaises(BudgetCapExceeded):
            client.complete("two")

    def test_factory_refuses_unconfigured_provider(self):
        with self.assertRaises(LLMError):
            build_llm_client(self._prefs(provider="", model=""))

    def test_factory_requires_a_rate_for_metered_providers(self):
        # Without a rate the estimated cost of every call is $0 and the
        # budget can never trip — the factory refuses to build a client
        # whose cap is unenforceable. Local backends are free, so ollama
        # alone may omit it.
        with self.assertRaises(LLMError):
            build_llm_client(self._prefs(), api_key="k-test")
        ollama = build_llm_client(
            self._prefs(provider="ollama", model="llama3"),
            transport=fake_transport_ok)
        self.assertEqual(ollama.ledger.daily_budget_usd, 5.0)


if __name__ == "__main__":
    unittest.main()
