"""Tests for src/llm/client.py: request shape, retries, call cap, cost, and secret safety.

Where it sits: Phase 5 tests. Offline: a fake HTTP session replaces the network.

Table of contents
  SECTION 1: Imports and fakes
  SECTION 2: Tests
"""

# =============================================================================
# SECTION 1: Imports and fakes
# =============================================================================
import json

import pytest  # test runner

from src.llm import LLMCallLimit, LLMClient, LLMError, LLMResponse, MockLLM, ToolCall
from src.llm.client import estimate_cost
from src.observability import events


class FakeResp:
    def __init__(self, status, payload=None):
        self.status_code, self._p, self.text = status, payload or {}, "BODY-THAT-MUST-NOT-BE-LOGGED"

    def json(self):
        return self._p


class FakeSession:
    """Answers from a list of FakeResp, recording each request."""

    def __init__(self, *responses):
        self.responses, self.requests = list(responses), []

    def post(self, url, json=None, headers=None, timeout=None):
        self.requests.append({"url": url, "json": json, "headers": headers})
        return self.responses.pop(0)


GOOD = FakeResp(200, {"choices": [{"message": {"content": "hi", "tool_calls": [
    {"id": "c1", "function": {"name": "list_claims", "arguments": "{}"}}]}}], "usage": {"prompt_tokens": 1000, "completion_tokens": 200}})


@pytest.fixture
def client(monkeypatch):
    """A client with a fake key and no waiting between retries."""
    monkeypatch.setenv("LLM_GATEWAY_URL", "https://gateway.test/api")
    monkeypatch.setenv("LLM_API_KEY", "SECRET-KEY-VALUE")
    monkeypatch.setattr("src.llm.client.time.sleep", lambda s: None)
    return lambda session, **kw: LLMClient(session=session, **kw)


# =============================================================================
# SECTION 2: Tests
# =============================================================================
def test_request_shape_and_parsing(client):
    # The gateway gets an OpenAI-style request with the bearer key, and tool calls are parsed.
    s = FakeSession(GOOD)
    r = client(s).chat([{"role": "user", "content": "x"}], tools=[{"type": "function"}])
    req = s.requests[0]
    assert req["url"] == "https://gateway.test/api/chat/completions" and req["headers"]["Authorization"] == "Bearer SECRET-KEY-VALUE"
    assert "temperature" not in req["json"]  # this gateway's Sonnet 5.5 rejects anything but 1, so it is not sent
    assert r.content == "hi" and r.tool_calls == [ToolCall("c1", "list_claims", {})]
    assert (r.usage.prompt_tokens, r.usage.completion_tokens) == (1000, 200)


def test_cost_estimate_uses_config_prices():
    # 1000 input and 200 output tokens at $3 and $15 per million = $0.006.
    cfg = {"price_per_million_input_usd": 3.0, "price_per_million_output_usd": 15.0}
    assert estimate_cost(1000, 200, cfg) == pytest.approx(0.006)


def test_retries_server_errors_then_succeeds(client):
    # The gateway hiccups once (503); the client retries and gets the answer.
    s = FakeSession(FakeResp(503), GOOD)
    assert client(s).chat([]).content == "hi" and len(s.requests) == 2


def test_gives_up_after_retries_without_leaking_body_or_key(client):
    # Persistent failure raises a short error that does not contain the response body or the key.
    with pytest.raises(LLMError) as err:
        client(FakeSession(FakeResp(500), FakeResp(500), FakeResp(500))).chat([])
    assert "BODY-THAT-MUST-NOT-BE-LOGGED" not in str(err.value) and "SECRET-KEY-VALUE" not in str(err.value)


def test_client_error_is_not_retried(client):
    # A 400 (our request is wrong) is not retried.
    s = FakeSession(FakeResp(400))
    with pytest.raises(LLMError):
        client(s).chat([])
    assert len(s.requests) == 1


def test_call_cap_protects_against_runaway_cost(client):
    # Safety stop 7: a client with max_calls=1 refuses the second call.
    c = client(FakeSession(GOOD, GOOD), max_calls=1)
    c.chat([])
    with pytest.raises(LLMCallLimit):
        c.chat([])


def test_call_is_logged_without_text_or_key(client):
    # D8: the log has tokens, latency and cost, but no message text and no key.
    client(FakeSession(GOOD)).chat([{"role": "user", "content": "private question"}])
    blob = events.LOG_PATH_OVERRIDE.read_text()
    assert "prompt_tokens" in blob and "private" not in blob and "SECRET-KEY-VALUE" not in blob


def test_mock_llm_follows_its_script_and_records_calls():
    # Offline tests drive the agent with a script; an exhausted script is a clear error.
    m = MockLLM(["one", LLMResponse(content="two")])
    assert m.chat([{"role": "user", "content": "a"}]).content == "one" and m.chat([]).content == "two"
    assert m.calls == 2 and m.calls_made[0]["messages"][0]["content"] == "a"
    with pytest.raises(LLMError):
        m.chat([])


def test_client_error_detail_is_shown_but_not_the_body_or_key(client):
    # Found live: the gateway answered 400 "over budget" and the hidden reason cost a wasted run. The short detail sentence is now shown; nothing else is.
    resp = FakeResp(400, {"detail": "ExceededBudget: over budget. Spend=2.01, Budget=2.0", "echo": "SECRET-KEY-VALUE"})
    with pytest.raises(LLMError) as err:
        client(FakeSession(resp)).chat([])
    assert "over budget" in str(err.value) and "SECRET-KEY-VALUE" not in str(err.value) and "BODY-THAT-MUST-NOT-BE-LOGGED" not in str(err.value)
