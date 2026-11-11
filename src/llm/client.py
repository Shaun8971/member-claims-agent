"""The ONLY place that calls the LLM: gateway client, mock client, and usage logging.

What it does: sends a chat (with optional tools) to the Open WebUI gateway,
returns the reply in a simple form, and logs tokens, latency and estimated cost
for every call. A `MockLLM` with the same interface lets tests run offline at
zero cost.

Where it sits: used by Stage 6 (intent classifier), Stage 7 (agent), Stage 9
(LLM grader), and the handoff note writer. Nothing else may call an LLM.

In: a list of chat messages (and optional tool definitions). Out: `LLMResponse`.

Settings: gateway URL and API key come from .env (never printed or logged);
model, temperature, token limit, prices and retries come from config.yaml.

Talks to: the gateway (the only allowed network target besides HAPI),
src/observability/events.py (logging), src/config.py.

Table of contents
  SECTION 1: Imports and result types
  SECTION 2: LLMClient (the real gateway)
  SECTION 3: MockLLM (offline, for tests)
  SECTION 4: get_llm factory
"""

# =============================================================================
# SECTION 1: Imports and result types
# =============================================================================
import json
import os
import time
from dataclasses import dataclass, field
from typing import Callable

import requests  # HTTP client library
from dotenv import load_dotenv  # reads the git-ignored .env file into environment variables

from src.config import REPO_ROOT, load_config
from src.observability.events import log_event


@dataclass
class ToolCall:
    """A request from the model to run one tool: an ID, the tool name, and its arguments."""

    id: str
    name: str
    arguments: dict


@dataclass
class Usage:
    """What one call cost: tokens in and out, wall-clock time, and the estimated dollars."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    cost_usd: float = 0.0


@dataclass
class LLMResponse:
    """The model's answer: text, or tool calls, or both, plus usage."""

    content: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)


class LLMError(RuntimeError):
    """Raised when the gateway cannot give a usable answer after retries."""


class LLMCallLimit(RuntimeError):
    """Raised when a client reaches its `max_calls` cap (protects against runaway cost, safety stop 7)."""


def estimate_cost(prompt_tokens: int, completion_tokens: int, cfg: dict) -> float:
    """Dollar estimate from the per-million prices in config.yaml. Example: 1000 in + 200 out at $3/$15 -> $0.006."""
    return (prompt_tokens * cfg["price_per_million_input_usd"] + completion_tokens * cfg["price_per_million_output_usd"]) / 1_000_000


# =============================================================================
# SECTION 2: LLMClient
# =============================================================================
class LLMClient:
    """Calls the gateway's OpenAI-style /chat/completions endpoint (verified in Phase 0)."""

    def __init__(self, max_calls: int | None = None, session: requests.Session | None = None):
        load_dotenv(REPO_ROOT / ".env")  # loads LLM_GATEWAY_URL and LLM_API_KEY; real environment variables win
        self.cfg = load_config()["llm"]
        self.url = os.environ["LLM_GATEWAY_URL"].rstrip("/")
        self._key = os.environ["LLM_API_KEY"]  # kept private; never logged or printed
        self.model = self.cfg["model"]
        self.max_calls = max_calls  # None = no cap
        self.calls = 0  # how many requests this client has made
        self.session = session or requests.Session()

    def chat(self, messages: list[dict], tools: list[dict] | None = None, purpose: str = "agent") -> LLMResponse:
        """Send one chat request and return the reply. `purpose` labels the log line (agent, classifier, grader, note)."""
        if self.max_calls is not None and self.calls >= self.max_calls:
            raise LLMCallLimit(f"reached the cap of {self.max_calls} LLM calls")
        body = {"model": self.model, "messages": messages, "max_tokens": self.cfg["max_output_tokens"]}
        if self.cfg["temperature"] is not None:  # this gateway's Sonnet 5.5 rejects any value except 1, so the default is to omit it
            body["temperature"] = self.cfg["temperature"]
        if tools:
            body["tools"] = tools
        start = time.time()
        data = self._post_with_retries(body)
        self.calls += 1
        message = data["choices"][0]["message"]
        raw = data.get("usage", {})
        usage = Usage(
            prompt_tokens=raw.get("prompt_tokens", 0), completion_tokens=raw.get("completion_tokens", 0),
            latency_ms=int((time.time() - start) * 1000),
        )
        usage.cost_usd = estimate_cost(usage.prompt_tokens, usage.completion_tokens, self.cfg)
        log_event("llm_call", purpose=purpose, model=self.model, prompt_tokens=usage.prompt_tokens,
                  completion_tokens=usage.completion_tokens, latency_ms=usage.latency_ms, cost_usd=round(usage.cost_usd, 6))
        calls = [
            ToolCall(id=c["id"], name=c["function"]["name"], arguments=json.loads(c["function"]["arguments"] or "{}"))
            for c in message.get("tool_calls") or []
        ]
        return LLMResponse(content=message.get("content"), tool_calls=calls, usage=usage)

    def _post_with_retries(self, body: dict) -> dict:
        """POST to the gateway, retrying network errors, rate limits (429) and server errors (5xx)."""
        last = "unknown error"
        for attempt in range(self.cfg["max_retries"] + 1):
            try:
                resp = self.session.post(
                    f"{self.url}/chat/completions", json=body, timeout=self.cfg["timeout_seconds"],
                    headers={"Authorization": f"Bearer {self._key}"},
                )
                if resp.status_code == 200:
                    return resp.json()
                last = f"status {resp.status_code}"  # never include the full response body or headers: could echo secrets
                if resp.status_code not in (429, 500, 502, 503, 504):
                    try:  # for a client error (4xx) the gateway's short "detail" sentence explains why; keep only that, truncated
                        detail = resp.json().get("detail")
                        last += f": {detail[:200]}" if isinstance(detail, str) else ""
                    except Exception:
                        pass
                    break
            except requests.RequestException as exc:
                last = type(exc).__name__
            time.sleep(1 + attempt)
        raise LLMError(f"gateway call failed ({last})")


# =============================================================================
# SECTION 3: MockLLM
# =============================================================================
class MockLLM:
    """Same interface as LLMClient, but answers from a script. For tests: offline and free.

    `script` is a list of items consumed in order. Each item is an LLMResponse, a plain string
    (treated as a text reply), or a function (messages, tools) -> LLMResponse for dynamic answers.
    `calls_made` keeps every request so tests can check what the model was shown.
    """

    def __init__(self, script: list[LLMResponse | str | Callable] | None = None):
        self.script = list(script or [])
        self.calls_made: list[dict] = []
        self.calls = 0
        self.model = "mock"

    def chat(self, messages: list[dict], tools: list[dict] | None = None, purpose: str = "agent") -> LLMResponse:
        self.calls_made.append({"messages": [dict(m) for m in messages], "tools": tools, "purpose": purpose})
        self.calls += 1
        if not self.script:
            raise LLMError("MockLLM script is empty (the code made more LLM calls than the test expected)")
        item = self.script.pop(0)
        if callable(item):
            item = item(messages, tools)
        return LLMResponse(content=item) if isinstance(item, str) else item


# =============================================================================
# SECTION 4: MeteredLLM and the get_llm factory
# =============================================================================
class MeteredLLM:
    """Wraps any LLM client and adds every call's usage to a meter (the per-conversation totals shown in the app).

    Why: the agent, the input screen's classifier and the output guard's grader all make calls; wrapping once
    means every call is counted, whoever makes it. Other attributes (like a mock's `calls_made`) pass through.
    """

    def __init__(self, inner, meter):
        self.inner = inner
        self.meter = meter

    def chat(self, messages: list[dict], tools: list[dict] | None = None, purpose: str = "agent") -> LLMResponse:
        """Call the wrapped client and record the usage."""
        response = self.inner.chat(messages, tools=tools, purpose=purpose)
        self.meter.add(response.usage)
        return response

    def __getattr__(self, name):
        return getattr(self.inner, name)



def get_llm(mock: bool | None = None, max_calls: int | None = None):
    """Return a MockLLM if mock is true (or config llm.mock_mode is true), else the real client."""
    if mock if mock is not None else load_config()["llm"]["mock_mode"]:
        return MockLLM()
    return LLMClient(max_calls=max_calls)
