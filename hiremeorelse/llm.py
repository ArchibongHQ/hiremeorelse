"""LLM adapter (Plan v2.0 §2 D9).

One interface, ``LLMClient.complete()``. Two backend families:

1. API-key providers (MVP default): Anthropic, OpenAI, Google, OpenRouter,
   Ollama. Implemented here as a thin adapter over a generic
   OpenAI-compatible HTTP client (stdlib urllib only). No LiteLLM package
   is installed in this environment, so there is no LiteLLM import; the
   adapter speaks the same chat-completions shape LiteLLM normalises to,
   and a LiteLLM-backed client can be dropped in later behind the same
   interface. No model IDs are hardcoded: the model is always supplied
   by config. No API key ever appears in code — it is passed in by the
   caller (from the OS keychain / Secure Vault at runtime, from env vars
   in dev) and never logged.

2. CLI-subscription backends (MVP, D9 amended): the user's own logged-in
   Claude Code / Codex / Gemini / Copilot CLI, shelled out to via
   subprocess. OPT-IN ONLY, never the default, and selecting one always
   surfaces CLI_TOS_WARNING. See the warning text for why.

Cost accounting: every call records prompt/completion tokens and a USD
cost (from the provider's usage response, or a caller-supplied per-token
rate). A daily budget cap is a HARD STOP: once spent + next call's
estimated cost would exceed the cap, complete() raises
BudgetCapExceeded and makes no network call.
"""

from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# CLI-subscription warning (D9 amended). Shown whenever a CLI backend is
# selected, in the UI and in logs. Do not soften or remove this text.
# ---------------------------------------------------------------------------
CLI_TOS_WARNING = (
    "WARNING: This backend routes your consumer CLI subscription "
    "(Claude Code, Codex, Gemini CLI or Copilot CLI) through its command-line "
    "tool. Providers do not officially bless re-exposing a consumer "
    "subscription this way. Account-suspension risk and opaque usage caps "
    "land on YOUR paid account. Use only if you accept that risk. "
    "This backend is opt-in only and is never the default."
)

# Base URLs only — no model IDs (D9: never hardcode model IDs).
PROVIDER_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "google": "https://generativelanguage.googleapis.com/v1beta/openai",
    "openrouter": "https://openrouter.ai/api/v1",
    "ollama": "http://localhost:11434/v1",
}

CLI_BACKENDS = ("claude", "codex", "gemini", "copilot")
CLI_COMMANDS = {
    "claude": ["claude", "-p"],
    "codex": ["codex", "exec"],
    "gemini": ["gemini", "-p"],
    "copilot": ["copilot", "-p"],
}


class LLMError(Exception):
    """A failed LLM call (network, provider error, malformed response)."""


class BudgetCapExceeded(LLMError):
    """Daily budget cap reached: hard stop, no call is made."""


class CliBackendNotOptedIn(LLMError):
    """A CLI-subscription backend was selected without explicit opt-in."""


@dataclass
class LLMResponse:
    text: str
    model: str
    provider: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    cost_unknown: bool = False  # True for CLI backends: no token/cost data


@dataclass
class CostLedger:
    """In-memory spend tracker; the durable record is the costs table (db.py).

    ``spent_today_usd`` is the source of truth for the hard stop; callers
    persist each record to SQLite as well.
    """

    daily_budget_usd: float
    spent_today_usd: float = 0.0
    records: list[LLMResponse] = field(default_factory=list)

    def check_budget(self, estimated_cost_usd: float = 0.0) -> None:
        if self.spent_today_usd + estimated_cost_usd > self.daily_budget_usd:
            raise BudgetCapExceeded(
                f"daily LLM budget ${self.daily_budget_usd:.2f} would be exceeded "
                f"(spent ${self.spent_today_usd:.2f}, "
                f"estimated +${estimated_cost_usd:.2f})"
            )

    def record(self, response: LLMResponse) -> None:
        self.spent_today_usd += response.cost_usd
        self.records.append(response)


class LLMClient(ABC):
    """The single interface every backend implements."""

    provider: str = ""
    model: str = ""

    @abstractmethod
    def complete(self, prompt: str, *, purpose: str = "", max_tokens: int = 1024) -> LLMResponse:
        """Return the model's completion for ``prompt``."""

    @property
    def warning(self) -> str:
        """Empty for API backends; the ToS warning for CLI backends."""
        return ""


def _estimate_cost(prompt_tokens: int, completion_tokens: int, rate_per_1k: float) -> float:
    return (prompt_tokens + completion_tokens) / 1000.0 * rate_per_1k


class HttpOpenAICompatibleClient(LLMClient):
    """API-key backend over any OpenAI-compatible chat-completions endpoint.

    ``api_key`` is passed in by the caller (keychain / env var), never read
    from a file here and never logged. ``transport`` is injectable so tests
    run with zero network calls.
    """

    def __init__(
        self,
        provider: str,
        model: str,
        api_key: str,
        ledger: CostLedger | None = None,
        base_url: str | None = None,
        rate_per_1k_usd: float = 0.0,
        transport=None,
    ) -> None:
        if provider not in PROVIDER_BASE_URLS and base_url is None:
            raise LLMError(f"unknown provider {provider!r}; pass base_url explicitly")
        if not model:
            raise LLMError("model must be supplied; model IDs are never hardcoded")
        if provider != "ollama" and not api_key:
            raise LLMError("api_key is required for non-local providers")
        self.provider = provider
        self.model = model
        self._api_key = api_key
        self.base_url = base_url or PROVIDER_BASE_URLS[provider]
        self.rate_per_1k_usd = rate_per_1k_usd
        self.ledger = ledger or CostLedger(daily_budget_usd=float("inf"))
        self._transport = transport or self._default_transport

    def _default_transport(self, url: str, payload: bytes, headers: dict) -> bytes:
        req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            raise LLMError(f"provider HTTP {exc.code}: {exc.read()[:200]!r}") from exc
        except urllib.error.URLError as exc:
            raise LLMError(f"provider unreachable: {exc}") from exc

    def complete(self, prompt: str, *, purpose: str = "", max_tokens: int = 1024) -> LLMResponse:
        if not prompt or not prompt.strip():
            raise LLMError("prompt must not be empty")
        # Hard stop before any network call: estimate with the max tokens.
        self.ledger.check_budget(estimated_cost_usd=_estimate_cost(max_tokens, 0, self.rate_per_1k_usd))
        payload = json.dumps(
            {"model": self.model, "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens}
        ).encode()
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self._api_key}"}
        raw = self._transport(f"{self.base_url}/chat/completions", payload, headers)
        try:
            data = json.loads(raw)
            text = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
            prompt_tokens = int(usage.get("prompt_tokens", 0))
            completion_tokens = int(usage.get("completion_tokens", 0))
        except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise LLMError(f"malformed provider response: {exc}") from exc
        response = LLMResponse(
            text=text,
            model=self.model,
            provider=self.provider,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=_estimate_cost(prompt_tokens, completion_tokens, self.rate_per_1k_usd),
        )
        self.ledger.record(response)
        return response


class CliLlmClient(LLMClient):
    """CLI-subscription backend: shells out to the user's own logged-in CLI.

    Opt-in only: constructing without ``opt_in=True`` raises
    CliBackendNotOptedIn. ``warning`` always returns CLI_TOS_WARNING.
    No token counts or USD cost are available from a CLI, so responses
    carry cost_unknown=True and cost_usd=0.0 — they are never counted
    against the API budget ledger.
    """

    def __init__(self, backend: str, model: str = "", *, opt_in: bool = False, runner=None,
                 max_calls_per_day: int | None = None) -> None:
        if backend not in CLI_BACKENDS:
            raise LLMError(f"unknown CLI backend {backend!r}; expected one of {CLI_BACKENDS}")
        if not opt_in:
            raise CliBackendNotOptedIn(
                "CLI-subscription backend requires explicit opt-in. " + CLI_TOS_WARNING
            )
        self.provider = f"cli-{backend}"
        self.backend = backend
        self.model = model or backend
        self._runner = runner or self._default_runner
        # Review fix (7 Dec 2026): CLI calls were entirely uncounted and
        # uncapped. Calls are now counted, and an optional daily cap can
        # be enforced — None (the default) means uncapped, because a
        # consumer subscription has no USD meter; the cap is opt-in.
        self.calls_today = 0
        self.max_calls_per_day = max_calls_per_day

    @property
    def warning(self) -> str:
        return CLI_TOS_WARNING

    def _default_runner(self, argv: list[str], prompt: str) -> str:
        try:
            proc = subprocess.run(
                argv, input=prompt, capture_output=True, text=True, timeout=300
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise LLMError(f"CLI backend {self.backend} failed to run: {exc}") from exc
        if proc.returncode != 0:
            raise LLMError(f"CLI backend {self.backend} exited {proc.returncode}: {proc.stderr[:200]}")
        return proc.stdout

    def complete(self, prompt: str, *, purpose: str = "", max_tokens: int = 1024) -> LLMResponse:
        if not prompt or not prompt.strip():
            raise LLMError("prompt must not be empty")
        if (self.max_calls_per_day is not None
                and self.calls_today >= self.max_calls_per_day):
            raise BudgetCapExceeded(
                f"daily CLI call cap ({self.max_calls_per_day}) reached for "
                f"{self.backend}"
            )
        argv = [*CLI_COMMANDS[self.backend], prompt]
        text = self._runner(argv, prompt)
        self.calls_today += 1
        return LLMResponse(
            text=text, model=self.model, provider=self.provider, cost_usd=0.0, cost_unknown=True
        )


# ---------------------------------------------------------------------------
# Factory: build the configured client from Preferences (review fix, 7 Dec 2026)
# ---------------------------------------------------------------------------
def build_llm_client(prefs, *, opt_in_cli: bool = False,
                     api_key: str | None = None, transport=None,
                     rate_per_1k_usd: float | None = None) -> LLMClient:
    """Build the LLM client the user's Settings describe.

    Before this factory, nothing in production read
    ``Preferences.llm_budget_usd_per_day`` — the daily cap existed only
    in tests, and a directly constructed HTTP client defaulted to an
    infinite budget. Every client built here carries a CostLedger capped
    at the preference, so the hard stop is enforced on every call; CLI
    backends still need their explicit opt-in.

    ``rate_per_1k_usd`` is required for metered providers: without a
    rate the estimated cost of every call is $0 and the budget can never
    trip. Model prices move monthly, so no rate is hardcoded here — the
    caller supplies the model's current rate (e.g. from the provider's
    pricing page or the models.dev registry). Local backends (ollama)
    are free, so they alone may omit it.
    """
    import os

    provider = prefs.llm_provider
    model = prefs.llm_model
    if not provider:
        raise LLMError("no LLM provider configured (set llm_provider + llm_model)")
    if not model:
        raise LLMError("model must be supplied; model IDs are never hardcoded")
    if provider in CLI_BACKENDS:
        return CliLlmClient(provider, model=model, opt_in=opt_in_cli)
    if rate_per_1k_usd is None and provider != "ollama":
        raise LLMError(
            "rate_per_1k_usd is required: without the model's current "
            "rate the daily budget cannot be enforced"
        )
    key = api_key if api_key is not None else os.environ.get(
        "HIREMEORELSE_LLM_API_KEY", "")
    ledger = CostLedger(daily_budget_usd=float(prefs.llm_budget_usd_per_day))
    return HttpOpenAICompatibleClient(
        provider, model, key, ledger=ledger, transport=transport,
        rate_per_1k_usd=rate_per_1k_usd or 0.0)
