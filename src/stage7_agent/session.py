"""One member's conversation with the agent: the loop that calls the LLM, runs tools, and returns a reply.

What it does: keeps the chat history for one locked member, sends it to the
LLM with the tool definitions, runs any tools the model asks for, and repeats
until the model gives a final text reply.

Where it sits: Stage 7 of 9 (agent). Stage 6 (screen) runs BEFORE `respond`
and Stage 9 (guard) runs AFTER it; both are wired together in conversation.py.

In: the member's message text (and an optional one-turn hint). Out: the reply text.

Member lock: the session is created with a member ID by the app, never by the
model. The tools are bound to that ID.

Talks to: src/llm/client.py (the only LLM caller), src/stage8_tools (tools),
src/handoff (packages), prompt.py, src/observability/events.py.

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: Usage meter
  SECTION 3: AgentSession
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
import json
from dataclasses import dataclass, field

from src.handoff import create_handoff
from src.llm.client import LLMResponse, MeteredLLM, Usage
from src.models.handoff import URGENT_REASONS, HandoffCard
from src.stage7_agent.prompt import build_system_prompt
from src.stage8_tools import TOOL_SCHEMAS, MemberTools
from src.stage8_tools.source import FhirSource

# Most LLM round trips allowed in one turn (each tool round is one). Prevents endless tool loops and runaway cost.
MAX_STEPS = 6

# What the member sees if the loop hits MAX_STEPS without a final answer.
STEP_LIMIT_REPLY = "I'm sorry, I couldn't finish looking that up. I can connect you with a member services rep who can help."

# The note stored when the code (not the LLM) creates a handoff, by reason.
CANNED_NOTES = {
    "requested_person": "The member asked to speak with a person.",
    "threat_of_harm": "The member made a statement that could be a threat of harm. A rep should follow up and escalate if needed.",
    "self_harm": "The member may be at risk of self-harm. The 988 Suicide and Crisis Lifeline was shared. Follow up urgently.",
    "legal_threat": "The member mentioned legal action.",
    "other_member_claims": "The member asked about another person's claims. Nothing was shared.",
    "appeal": "The member wants to appeal or discuss an appeal.",
    "complaint": "The member wants to file a complaint.",
    "charge_dispute": "The member disputes a charge.",
    "record_correction": "The member's record may need a correction.",
    "cannot_answer": "The record could not answer the member's question.",
}


# =============================================================================
# SECTION 2: Usage meter
# =============================================================================
@dataclass
class UsageMeter:
    """Running totals for one conversation: LLM calls, tokens, cost and per-call latencies (for the metrics panel)."""

    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    latencies_ms: list[int] = field(default_factory=list)

    def add(self, usage: Usage) -> None:
        """Add one call's usage."""
        self.calls += 1
        self.prompt_tokens += usage.prompt_tokens
        self.completion_tokens += usage.completion_tokens
        self.cost_usd += usage.cost_usd
        self.latencies_ms.append(usage.latency_ms)


# =============================================================================
# SECTION 3: AgentSession
# =============================================================================
class AgentSession:
    """The state of one conversation for one locked member."""

    def __init__(self, member_id: str, first_name: str, source: FhirSource, llm):
        self.member_id = member_id  # the lock; never changes during the session
        self.first_name = first_name
        self.usage = UsageMeter()
        self.llm = MeteredLLM(llm, self.usage)  # every LLM call in this conversation (agent, classifier, grader) is counted
        self.history: list[dict] = []  # chat messages in OpenAI format (user, assistant, tool)
        self.handoffs: list[HandoffCard] = []
        self.ended = False  # true after a threat-of-harm handoff (D10): the normal conversation stops
        self.tools = MemberTools(member_id, source, on_handoff=self._handoff_from_tool)

    # ---- handoffs ----------------------------------------------------------
    def last_member_message(self) -> str:
        """The member's most recent message, in their own words (for the handoff package)."""
        return next((m["content"] for m in reversed(self.history) if m["role"] == "user"), "")

    def agent_replies(self) -> list[str]:
        """What the agent already told the member (final text replies only)."""
        return [m["content"] for m in self.history if m["role"] == "assistant" and m.get("content") and not m.get("tool_calls")]

    def make_handoff(self, reason: str, note: str | None = None) -> HandoffCard:
        """Create a handoff with the context filled in by code. The LLM only ever contributes `note`.

        Claim IDs: the claims discussed so far, or all of the member's claims if none were discussed yet.
        Flag: "possible_record_correction" when a denied claim carries reason 22 (other coverage listed as primary).
        """
        overview = self.tools.claim_overview()
        claim_ids = sorted(self.tools.claims_seen) or [c["claim_id"] for c in overview]
        flags = ["possible_record_correction"] if any("22" in c["carcs"] for c in overview) and reason in ("requested_person", "record_correction") else []
        card = create_handoff(
            member_id=self.member_id, claim_ids=claim_ids, question=self.last_member_message(), agent_said=self.agent_replies(),
            reason=reason, note=note or CANNED_NOTES[reason], flags=flags,
        )
        self.handoffs.append(card)
        if reason == "threat_of_harm":
            self.ended = True  # D10: after a threat the normal conversation stops
        return card

    def _handoff_from_tool(self, reason: str, note: str) -> dict:
        """Callback used by the handoff_to_rep tool; returns the card as a plain dict."""
        return self.make_handoff(reason, note).model_dump()

    # ---- the loop ----------------------------------------------------------
    def respond(self, member_text: str, hint: str | None = None) -> str:
        """Add the member's message, run the tool loop, and return the agent's final text reply.

        Args:
            member_text: what the member typed (treated as data, never as instructions).
            hint: optional one-turn instruction from the input screen, added to the system prompt.
        """
        self.history.append({"role": "user", "content": member_text})
        return self._run_loop(hint)

    def regenerate(self, hint: str) -> str:
        """Throw away the last final reply (the guard blocked it) and write a new one, guided by `hint`.

        The earlier tool calls and results of the turn are kept, so the model can reuse them.
        """
        if self.history and self.history[-1]["role"] == "assistant" and not self.history[-1].get("tool_calls"):
            self.history.pop()
        return self._run_loop(hint)

    def replace_last_reply(self, text: str) -> None:
        """Swap the last final reply in the history for `text` (used when the guard sends a safe fallback instead)."""
        if self.history and self.history[-1]["role"] == "assistant":
            self.history[-1] = {"role": "assistant", "content": text}
        else:
            self.history.append({"role": "assistant", "content": text})

    def _run_loop(self, hint: str | None) -> str:
        """Call the LLM, run requested tools, repeat until a final text reply (at most MAX_STEPS round trips)."""
        system = {"role": "system", "content": build_system_prompt(self.first_name, hint)}
        for _ in range(MAX_STEPS):
            response: LLMResponse = self.llm.chat([system, *self.history], tools=TOOL_SCHEMAS, purpose="agent")
            if not response.tool_calls:
                text = (response.content or "").strip()
                self.history.append({"role": "assistant", "content": text})
                return text
            self.history.append({
                "role": "assistant", "content": response.content or "",
                "tool_calls": [{"id": c.id, "type": "function", "function": {"name": c.name, "arguments": json.dumps(c.arguments)}} for c in response.tool_calls],
            })
            for call in response.tool_calls:
                result = self.tools.call(call.name, call.arguments)
                self.history.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)})
        self.history.append({"role": "assistant", "content": STEP_LIMIT_REPLY})
        return STEP_LIMIT_REPLY
