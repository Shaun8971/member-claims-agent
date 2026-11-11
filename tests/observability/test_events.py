"""Tests for src/observability/events.py: the log must never carry message text (D8).

Where it sits: Phase 5 tests. Offline.

Table of contents
  SECTION 1: Imports
  SECTION 2: Tests
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
import pytest  # test runner

from src.observability.events import log_event, read_events


# =============================================================================
# SECTION 2: Tests
# =============================================================================
def test_event_is_written_with_identifiers_and_numbers():
    # A tool call is logged with its name, claim IDs and an ok flag.
    log_event("tool_called", tool="get_claim_details", claim_ids=["CLM-1001"], ok=True, latency_ms=12)
    (e,) = read_events()
    assert e["kind"] == "tool_called" and e["claim_ids"] == ["CLM-1001"] and "ts" in e


def test_free_text_field_name_is_refused():
    # Someone tries to log what the member said: refused by field name.
    with pytest.raises(ValueError, match="not allowed in logs"):
        log_event("message", text="Why was my claim denied?")


def test_sentence_in_an_allowed_field_is_refused():
    # Someone sneaks a sentence into an allowed field: refused because it is not a short label.
    with pytest.raises(ValueError, match="free text"):
        log_event("routing", route="the member asked about a denial for his MRI")


def test_member_text_never_reaches_the_log_through_the_agent(scenario, fhir_master):
    # End to end: after a whole mock conversation, no word of the member's message or the reply is in the log file.
    from src.llm import LLMResponse, MockLLM
    from src.stage7_agent import AgentSession
    from src.stage8_tools import InMemorySource
    llm = MockLLM([LLMResponse(content="Your visit was on Oct 15.")])
    s = AgentSession("GHP-SYN-100009", "Priya", InMemorySource(fhir_master), llm)
    s.respond("unmistakable-secret-phrase about my knee")
    from src.observability import events
    log_text = events.LOG_PATH_OVERRIDE.read_text() if events.LOG_PATH_OVERRIDE.exists() else ""
    assert "unmistakable" not in log_text and "knee" not in log_text and "Oct 15" not in log_text
