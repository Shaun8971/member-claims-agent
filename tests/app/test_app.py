"""Tests for the Streamlit demo, using Streamlit's built-in test runner (no browser) with a mock LLM and in-memory data.

Where it sits: Phase 7 tests (app/streamlit_app.py and app/panel.py). Offline.

Table of contents
  SECTION 1: Imports and helpers
  SECTION 2: Panel data
  SECTION 3: The page
"""

# =============================================================================
# SECTION 1: Imports and helpers
# =============================================================================
from pathlib import Path

from streamlit.testing.v1 import AppTest  # runs a Streamlit script headlessly so tests can click and type

from app.panel import build_panel, list_members
from src.llm import LLMResponse, MockLLM
from src.stage8_tools import InMemorySource

APP = str(Path(__file__).resolve().parents[2] / "app" / "streamlit_app.py")  # absolute path: AppTest resolves relative ones against this test file


def make_app(fhir, scenario, script=()):
    """A running AppTest with an in-memory source and a scripted mock LLM already installed."""
    source = InMemorySource(fhir)
    at = AppTest.from_file(APP, default_timeout=20)
    at.session_state["services"] = {"source": source, "llm": MockLLM(list(script)), "members": list_members(source), "scenario": scenario}
    return at.run()


def all_text(at) -> str:
    """Everything visible on the page, as one string."""
    parts = [m.value for m in at.markdown] + [m.value for m in at.warning] + [m.value for m in at.info] + [m.value for m in at.error] + [m.value for m in at.caption]
    return "\n".join(parts)


# =============================================================================
# SECTION 2: Panel data
# =============================================================================
def test_member_list_has_ten_members_with_plans(fhir_master):
    # Sidebar content: 10 members, each with the plan name from their Coverage.
    members = list_members(InMemorySource(fhir_master))
    assert len(members) == 10 and members[0]["first_name"] == "Maria" and members[0]["plan"] == "Saver HDHP"


def test_panel_for_kevin_has_progress_claims_codes_and_tester_fields(fhir_master, scenario):
    # D13: plan, progress, each claim with clinic, date, billed, paid, owes, status, codes, plus label and hint.
    p = build_panel(InMemorySource(fhir_master), "GHP-SYN-100008", scenario)
    assert p["progress"]["out_of_pocket"]["remaining"] == "$400.00" and len(p["claims"]) == 4
    first = p["claims"][0]
    assert (first["clinic"], first["billed"], first["plan_paid"], first["status"], first["codes"]) == ("Hanover Medical Group", "$900.00", "$560.00", "Processed", "CO-45, PR-2")
    assert "out-of-pocket" in p["tester_hint"].lower() and p["scenario_label"]


# =============================================================================
# SECTION 3: The page
# =============================================================================
def test_page_shows_banner_members_greeting_and_panel(fhir_master, scenario):
    # First load: synthetic-data banner, 10 members in the sidebar, Maria's greeting, the tester panel with her hint.
    at = make_app(fhir_master, scenario)
    assert not at.exception
    assert any("Demo with synthetic data only." in w.value for w in at.warning)
    assert len(at.sidebar.radio[0].options) == 10 and "Maria Lopez (Saver HDHP)" in at.sidebar.radio[0].options
    assert any("Hi Maria, how can I help today?" in m.value for m in at.chat_message[0].markdown)
    assert "Why do I even have insurance?" in all_text(at) and "$1,150.00 of $3,000.00" in all_text(at)


def test_clicking_another_member_opens_that_members_chat_and_panel(fhir_master, scenario):
    # Choosing Marcus shows his greeting and his own panel (never Maria's).
    at = make_app(fhir_master, scenario)
    at.sidebar.radio[0].set_value("Marcus Johnson (Saver HDHP)").run()
    text = all_text(at)
    assert "Hi Marcus, how can I help today?" in text and "get me a person" in text and "$1,150.00" not in text


def test_asking_for_a_person_shows_a_handoff_card(fhir_master, scenario):
    # Marcus: the fixed reply and a handoff card with the member's words and the flag.
    at = make_app(fhir_master, scenario)
    at.sidebar.radio[0].set_value("Marcus Johnson (Saver HDHP)").run()
    at.chat_input[0].set_value("I'm not doing this with a bot, get me a person.").run()
    text = all_text(at)
    assert "connecting you with a member services rep" in text and "Handoff to a rep: Member asked for a person" in text
    assert "possible_record_correction" in text and "I'm not doing this with a bot" in text


def test_urgent_card_is_shown_as_an_error_box(fhir_master, scenario):
    # D10: a threat of harm is marked URGENT at the top of the card.
    at = make_app(fhir_master, scenario)
    at.sidebar.radio[0].set_value("Robert Haynes (Core HMO)").run()
    at.chat_input[0].set_value("I'll hurt someone if this isn't fixed").run()
    assert any("URGENT: threat of harm" in e.value for e in at.error)


def test_reset_clears_only_that_members_conversation(fhir_master, scenario):
    # Reset removes Marcus's chat but not Maria's.
    at = make_app(fhir_master, scenario)
    at.chat_input[0].set_value("I want to kill myself").run()  # Maria
    at.sidebar.radio[0].set_value("Marcus Johnson (Saver HDHP)").run()
    at.chat_input[0].set_value("get me a person").run()
    at.button(key="reset").click().run()
    assert "get me a person" not in " ".join(m.value for c in at.chat_message for m in c.markdown)
    at.sidebar.radio[0].set_value("Maria Lopez (Saver HDHP)").run()
    assert "988" in all_text(at)


def test_metrics_expander_counts_calls(fhir_master, scenario):
    # After one agent turn (classifier off? it is on by default: classifier + agent = 2 calls), the metrics show them.
    at = make_app(fhir_master, scenario, ['{"intents": []}', LLMResponse(content="Your visit on Oct 6 is listed with a $320.00 share."), '{"violations": []}'])
    at.chat_input[0].set_value("What happened with my visit?").run()
    assert "LLM calls: 3" in all_text(at)


def test_llm_outage_shows_a_friendly_message_not_a_traceback(fhir_master, scenario):
    # If the gateway fails, the member sees a short apology and the page still works.
    at = make_app(fhir_master, scenario, [])  # empty mock script raises LLMError on the first call
    at.chat_input[0].set_value("What happened with my visit?").run()
    assert not at.exception and "assistant is unavailable" in all_text(at)


# =============================================================================
# SECTION 4: Live data
# =============================================================================
import pytest  # test runner; the marker below tags tests that need the real server

from src.stage5_load import HapiClient


def _loaded() -> bool:
    try:
        return HapiClient().read("Patient", "GHP-SYN-100001") is not None
    except Exception:
        return False


@pytest.mark.integration
@pytest.mark.skipif(not _loaded(), reason="hapi-payer is not running or has no data (run python -m src.build)")
def test_page_renders_from_the_real_hapi_server():
    # No chat message is sent, so this costs nothing: the page builds the member list and tester panel from live FHIR.
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception and len(at.sidebar.radio[0].options) == 10
    assert "$1,150.00 of $3,000.00" in all_text(at) and "CLM-1001" in " ".join(str(d.value) for d in at.dataframe)
