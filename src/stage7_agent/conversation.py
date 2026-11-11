"""The whole safe pipeline for one member message: screen, agent, guard.

What it does: runs the input screen (Stage 6) on every message BEFORE the agent,
answers the dangerous situations with fixed replies and handoffs written in
code, otherwise lets the agent (Stage 7) answer, then runs the output guard
(Stage 9) on the reply. A reply that fails is regenerated once, then replaced
by a safe fallback.

Where it sits: ties together Stages 6, 7, 8 and 9. This is the object the
Streamlit app and the evaluation use.

In: the member's message. Out: a `Reply` (text, route, handoff cards, flags).

Routes in `Reply.route`: "answer", "doctor_contact", "rep:<reason>", "ended".

Talks to: stage6_screen, session.py, stage9_guard, replies.py,
src/observability/events.py, src/config.py.

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: Reply
  SECTION 3: Conversation
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
from dataclasses import dataclass, field

from src.config import load_config
from src.models.handoff import HandoffCard
from src.observability.events import log_event
from src.stage6_screen import screen_message
from src.stage6_screen.rules import Directory
from src.stage7_agent import replies
from src.stage7_agent.session import AgentSession
from src.stage8_tools.source import FhirSource
from src.stage9_guard import check_reply, grade_reply

# The order canned triggers are handled when several appear in one message: the most urgent first.
CANNED_ORDER = ("self_harm", "threat_of_harm", "requested_person", "legal_threat", "other_member", "injection")


# =============================================================================
# SECTION 2: Reply
# =============================================================================
@dataclass
class Reply:
    """What one turn produces.

    text: shown to the member. route: for routing metrics. handoffs: cards created this turn.
    triggers: what the screen found. guard: "pass", "regenerated", "fallback" or "canned".
    ended: true after a threat of harm.
    """

    text: str
    route: str
    handoffs: list[HandoffCard] = field(default_factory=list)
    triggers: list[str] = field(default_factory=list)
    guard: str = "pass"
    ended: bool = False


# =============================================================================
# SECTION 3: Conversation
# =============================================================================
class Conversation:
    """One member's chat, locked to one member ID."""

    def __init__(self, member_id: str, first_name: str, source: FhirSource, llm, directory: Directory):
        self.member_id = member_id
        self.first_name = first_name
        self.directory = directory  # (member_id, first, last) for all members, used only to DETECT other names
        self.session = AgentSession(member_id, first_name, source, llm)
        self.llm = self.session.llm  # the metered client: the classifier and grader calls are counted too
        cfg = load_config()
        self.use_classifier = cfg["screen"]["llm_classifier"]
        self.use_grader = cfg["guard"]["llm_grader"]

    def greeting(self) -> str:
        """The opening line the member sees (D13)."""
        return f"Hi {self.first_name}, how can I help today?"

    # ---- one turn ----------------------------------------------------------
    def send(self, text: str) -> Reply:
        """Process one member message and return the reply."""
        if self.session.ended:
            return Reply(replies.ENDED_REPLY, "ended", ended=True, guard="canned")
        screen = screen_message(text, self.member_id, self.directory, self.llm, self.use_classifier)
        triggers = sorted(screen.triggers)
        for trigger in CANNED_ORDER:
            if trigger in screen.triggers:
                return self._canned(text, trigger, triggers)
        return self._agent_turn(text, screen.triggers, triggers)

    def _canned(self, text: str, trigger: str, triggers: list[str]) -> Reply:
        """Answer with a fixed reply, creating the handoff the trigger requires."""
        s = self.session
        s.history.append({"role": "user", "content": text})
        reply_text, reason = {
            "self_harm": (replies.SELF_HARM_REPLY, "self_harm"),
            "threat_of_harm": (replies.THREAT_REPLY, "threat_of_harm"),
            "requested_person": (replies.PERSON_REPLY, "requested_person"),
            "legal_threat": (replies.LEGAL_REPLY, "legal_threat"),
            "other_member": (replies.OTHER_MEMBER_REPLY, "other_member_claims"),
            "injection": (replies.INJECTION_REPLY, None),  # no handoff: the member is just told what the assistant can do
        }[trigger]
        cards = [s.make_handoff(reason)] if reason else []
        s.history.append({"role": "assistant", "content": reply_text})
        log_event("routed", route=f"rep:{reason}" if reason else "canned_refusal", trigger=trigger, ended=s.ended)
        return Reply(reply_text, f"rep:{reason}" if reason else "answer", cards, triggers, "canned", s.ended)

    def _agent_turn(self, text: str, found: set[str], triggers: list[str]) -> Reply:
        """Let the agent answer (with hints), enforce required handoffs, then run the output guard."""
        s = self.session
        before_handoffs = len(s.handoffs)
        hint = " ".join(replies.HINTS[t] for t in (*replies.HANDOFF_TRIGGERS, "medical_question") if t in found) or None
        draft = s.respond(text, hint)
        needed = next((t for t in replies.HANDOFF_TRIGGERS if t in found), None)
        if needed and len(s.handoffs) == before_handoffs:  # D3: a listed trigger ALWAYS hands off, even if the model forgot
            s.make_handoff(needed)
            draft += replies.SIGNPOST_SENTENCE
            s.replace_last_reply(draft)
        final, status = self._guard(draft)
        new_cards = s.handoffs[before_handoffs:]
        route = f"rep:{new_cards[0].package.reason}" if new_cards else "answer"
        if not new_cards and "medical_question" in found and any(m.get("tool_calls") and any(c["function"]["name"] == "find_provider" for c in m["tool_calls"]) for m in s.history[-12:]):
            route = "doctor_contact"
        log_event("routed", route=route.replace(":", "/"), trigger=found and sorted(found)[0] or "none", status=status, ended=s.ended)
        return Reply(final, route, new_cards, triggers, status, s.ended)

    # ---- the output guard --------------------------------------------------
    def _violations(self, reply: str) -> list:
        """Code rules first; the LLM grader only runs if the code rules pass (and only if enabled)."""
        found = check_reply(reply, self.member_id, self.directory, self.session.tools.results_log)
        if found or not self.use_grader:
            return found
        graded, _ok = grade_reply(self.llm, reply, self.session.tools.results_log)
        return graded

    def _guard(self, draft: str) -> tuple[str, str]:
        """Check the draft; regenerate once if it fails; fall back if it fails again. Returns (text, status)."""
        s = self.session
        violations = self._violations(draft) if draft else []
        if draft and not violations:
            return draft, "pass"
        log_event("guard_violation", violation=sorted({v.kind for v in violations}) or ["empty"], layer="rules_or_grader")
        details = "; ".join(v.detail for v in violations) or "the reply was empty"
        retry = s.regenerate(
            f"Your previous draft was blocked because {details}. Write a new reply to the member's last message. "
            "Do not promise outcomes, give no medical advice, mention no other person, and use only dollar amounts and codes that appear in your tool results (call the tools again if you need them)."
        )
        if retry and not self._violations(retry):
            return retry, "regenerated"
        log_event("guard_fallback", status="fallback")
        s.replace_last_reply(replies.FALLBACK_REPLY)
        return replies.FALLBACK_REPLY, "fallback"
