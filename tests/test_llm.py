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


if __name__ == "__main__":
    unittest.main()
