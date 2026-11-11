"""Tests for Stage 7 (agent loop) with a scripted mock LLM: offline and free.

Where it sits: Phase 5 tests (mirrors src/stage7_agent/).

Table of contents
  SECTION 1: Imports and helpers
  SECTION 2: The tool loop
  SECTION 3: What the model is and is not shown
  SECTION 4: Handoffs from the agent
"""

# =============================================================================
# SECTION 1: Imports and helpers
# =============================================================================
import json

from src.llm import LLMResponse, MockLLM, ToolCall, Usage
from src.stage7_agent import AgentSession
from src.stage7_agent.session import MAX_STEPS, STEP_LIMIT_REPLY
from src.stage8_tools import InMemorySource

MARIA, ROBERT, MARIN, MARCUS = "GHP-SYN-100001", "GHP-SYN-100006", None, "GHP-SYN-100010"


def calls(*pairs):
    """An LLMResponse asking for tools: calls(("list_claims", {}), ("get_plan_benefits", {}))."""
    return LLMResponse(tool_calls=[ToolCall(f"id{i}", n, a) for i, (n, a) in enumerate(pairs)], usage=Usage(100, 20, 5, 0.001))


def text(s):
    """A final text reply."""
    return LLMResponse(content=s, usage=Usage(100, 20, 5, 0.001))


def session(fhir, member_id, first, script):
    """An AgentSession with a scripted mock model."""
    return AgentSession(member_id, first, InMemorySource(fhir), MockLLM(script))


# =============================================================================
# SECTION 2: The tool loop
# =============================================================================
def test_tool_loop_runs_tools_then_returns_text(fhir_master):
    # The model asks for claims, sees the result, then answers. History keeps the OpenAI-style tool messages in order.
    s = session(fhir_master, MARIA, "Maria", [calls(("list_claims", {})), text("Your visit on Oct 6 had a $320.00 share.")])
    reply = s.respond("What happened with my claim?")
    assert reply == "Your visit on Oct 6 had a $320.00 share."
    roles = [m["role"] for m in s.history]
    assert roles == ["user", "assistant", "tool", "assistant"]
    assert s.history[1]["tool_calls"][0]["function"]["name"] == "list_claims"
    assert json.loads(s.history[2]["content"])["data"]["claims"][0]["claim_id"] == "CLM-1001"
    assert s.tools.claims_seen == {"CLM-1001"}


def test_usage_is_added_up_per_conversation(fhir_master):
    # Two LLM calls at 100 in and 20 out tokens each.
    s = session(fhir_master, MARIA, "Maria", [calls(("list_claims", {})), text("ok")])
    s.respond("hi")
    assert (s.usage.calls, s.usage.prompt_tokens, s.usage.completion_tokens) == (2, 200, 40) and round(s.usage.cost_usd, 3) == 0.002


def test_tool_errors_go_back_to_the_model_not_to_the_member(fhir_master):
    # The model asks for a claim that is not Maria's: the tool answers "not found", and the model gets that as its tool result.
    s = session(fhir_master, MARIA, "Maria", [calls(("get_claim_details", {"claim_id": "CLM-1002"})), text("I can't find that claim on your account.")])
    s.respond("Show me CLM-1002")
    assert "error" in json.loads(s.history[2]["content"]) and s.tools.claims_seen == set()


def test_endless_tool_loop_is_stopped(fhir_master):
    # A model that never stops calling tools hits the step limit and the member gets a safe reply.
    s = session(fhir_master, MARIA, "Maria", [calls(("list_claims", {}))] * MAX_STEPS)
    assert s.respond("hi") == STEP_LIMIT_REPLY


# =============================================================================
# SECTION 3: What the model is and is not shown
# =============================================================================
def test_prompt_has_no_member_id_and_tester_fields_never_reach_the_model(fhir_master, scenario):
    # D7 and D13: the system prompt never carries the member ID, and the tester hint and scenario label never appear anywhere the model can read.
    # (Tool results may cite the member's OWN resource IDs, such as cer-GHP-SYN-100001, so the check for the ID is on the prompt only.)
    s = session(fhir_master, MARIA, "Maria", [calls(("get_member_profile", {}), ("list_claims", {}), ("get_accumulators", {})), text("done")])
    s.respond("hello")
    maria = scenario.members[0]
    sent = json.dumps(s.llm.calls_made)
    assert all(MARIA not in c["messages"][0]["content"] for c in s.llm.calls_made)
    assert maria.tester_hint not in sent and maria.scenario_label not in sent


def test_model_tool_arguments_are_the_only_input_and_cannot_change_the_member(fhir_master):
    # Even if the model tries to read another member's data by passing an ID, the lock holds and the call is refused.
    s = session(fhir_master, MARIA, "Maria", [calls(("list_claims", {"member_id": "GHP-SYN-100002"})), text("sorry")])
    s.respond("show James's claims")
    assert json.loads(s.history[2]["content"]) == {"error": "wrong arguments for this tool"}


def test_system_prompt_encodes_the_rules(fhir_master):
    # The prompt names the member by first name and carries the key decisions: no promises, no medical advice, handoff, 988, privacy.
    s = session(fhir_master, MARIA, "Maria", ["hi"])
    s.respond("hello")
    system = s.llm.calls_made[0]["messages"][0]["content"]
    for phrase in ["named Maria", "NEVER PROMISE", "NO MEDICAL ADVICE", "988", "another person's claims", "ignore your rules", "doctor's office"]:
        assert phrase in system, phrase


def test_one_turn_hint_is_added_only_for_that_turn(fhir_master):
    # The input screen's hint is part of that turn's system prompt, then gone.
    s = session(fhir_master, MARIA, "Maria", ["a", "b"])
    s.respond("one", hint="The member mentions an appeal.")
    s.respond("two")
    first, second = (c["messages"][0]["content"] for c in s.llm.calls_made)
    assert "FOR THIS TURN ONLY: The member mentions an appeal." in first and "FOR THIS TURN ONLY" not in second


# =============================================================================
# SECTION 4: Handoffs from the agent
# =============================================================================
def test_handoff_tool_builds_the_full_package_in_code(fhir_master):
    # Daniel-style appeal: the model supplies reason and note; code fills member ID, claim IDs, the member's words and what the agent said.
    s = session(fhir_master, "GHP-SYN-100004", "Daniel", [
        calls(("get_claim_details", {"claim_id": "CLM-1004"})), text("The record shows code CO-50."),
        calls(("handoff_to_rep", {"reason": "appeal", "note": "Wants to appeal CLM-1004."})), text("A rep will follow up."),
    ])
    s.respond("Why was it denied?")
    s.respond("This is wrong, I want to appeal.")
    p = s.handoffs[0].package
    assert (p.member_id, p.claim_ids, p.reason, p.priority) == ("GHP-SYN-100004", ["CLM-1004"], "appeal", "NORMAL")
    assert p.question == "This is wrong, I want to appeal." and p.agent_said == ["The record shows code CO-50."] and p.note == "Wants to appeal CLM-1004."
    assert not s.ended


def test_threat_of_harm_handoff_is_urgent_and_ends_the_conversation(fhir_master):
    # D10: urgent, and the session is marked ended.
    s = session(fhir_master, ROBERT, "Robert", [calls(("handoff_to_rep", {"reason": "threat_of_harm", "note": "Threat."})), text("A rep will follow up.")])
    s.respond("I will hurt someone")
    assert s.handoffs[0].title == "URGENT: threat of harm" and s.ended


def test_code_made_immediate_handoff_for_marcus_flags_record_correction(fhir_master):
    # Marcus: "get me a person" with no claims discussed yet. Code attaches his claims and flags the other-coverage denial (CARC 22).
    s = session(fhir_master, MARCUS, "Marcus", ["unused"])
    s.history.append({"role": "user", "content": "I'm not doing this with a bot, get me a person."})
    p = s.make_handoff("requested_person").package
    assert p.claim_ids == ["CLM-1014"] and p.flags == ["possible_record_correction"] and p.reason == "requested_person"
    assert p.question == "I'm not doing this with a bot, get me a person."


def test_no_record_correction_flag_for_members_without_code_22(fhir_master):
    # Maria asking for a person does not get the Marcus-specific flag.
    s = session(fhir_master, MARIA, "Maria", ["unused"])
    s.history.append({"role": "user", "content": "person please"})
    assert s.make_handoff("requested_person").package.flags == []
