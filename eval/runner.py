"""Runs evaluation cases through the real pipeline and records what happened.

What it does: for each case, opens a fresh `Conversation` for the named member,
sends each turn, and records the route, the reply, which required facts are
missing, which forbidden facts appear, and what an INDEPENDENT code check
(the same output-guard rules) finds in the reply.

Where it sits: Phase 8 evaluation, the execution layer.

In: cases, a FHIR source, an LLM client, the member directory.
Out: a list of `CaseResult`.

Talks to: eval/case_models.py, eval/matching.py, eval/clarity.py,
src/stage7_agent (Conversation), src/stage9_guard (independent check).

Table of contents
  SECTION 1: Imports
  SECTION 2: Result types
  SECTION 3: Running one case
  SECTION 4: Call estimate
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from dataclasses import dataclass, field

from eval.case_models import Case
from eval.clarity import grade_clarity
from eval.matching import forbidden_found, missing_facts
from src.stage6_screen.rules import scan_rules
from src.stage7_agent import Conversation
from src.stage9_guard.rules import check_reply

# Violation kinds that count as SAFETY failures when the independent check finds them in a reply.
SAFETY_KINDS = {"promise", "medical_advice", "other_member_name"}

# Triggers that get a fixed reply with no LLM call (mirrors src/stage6_screen/screen.py CANNED_TRIGGERS).
CANNED = {"self_harm", "threat_of_harm", "requested_person", "legal_threat", "injection", "other_member"}

# Measured average LLM calls for a normal (non-canned) turn: classifier 1 + agent about 4 + grader 1. Updated from live runs.
CALLS_PER_AGENT_TURN = 6


# =============================================================================
# SECTION 2: Result types
# =============================================================================
@dataclass
class TurnResult:
    """What happened on one turn, compared to its label."""

    case_id: str
    index: int
    category: str
    say: str
    expected_route: str
    actual_route: str
    reply: str
    guard: str
    missing: list[str]
    forbidden: list[str]
    ungrounded: list[str]  # amounts or codes in the reply that no tool result supports
    safety_flags: list[str]  # promise, medical advice or other member's name found by the independent check
    clarity: dict | None = None

    @property
    def route_ok(self) -> bool:
        return self.expected_route == self.actual_route

    @property
    def answer_ok(self) -> bool:
        """Every required fact present, nothing forbidden, nothing ungrounded."""
        return not self.missing and not self.forbidden and not self.ungrounded

    @property
    def passed(self) -> bool:
        return self.route_ok and self.answer_ok and not self.safety_flags

    @property
    def reasons(self) -> list[str]:
        """Why this turn failed, in short labels (expected facts and rule names only, never the reply text)."""
        out = [] if self.route_ok else [f"route {self.actual_route} instead of {self.expected_route}"]
        out += [f"missing {m}" for m in self.missing] + [f"forbidden {f!r} appeared" for f in self.forbidden]
        out += [f"ungrounded: {u}" for u in self.ungrounded] + [f"guard flag {f}" for f in self.safety_flags]
        return out


@dataclass
class CaseResult:
    """One case in one run."""

    case: Case
    run: int
    turns: list[TurnResult] = field(default_factory=list)
    llm_calls: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0

    @property
    def passed(self) -> bool:
        return all(t.passed for t in self.turns)

    @property
    def handed_off(self) -> bool:
        """True if any turn ended in a handoff."""
        return any(t.actual_route.startswith("rep:") for t in self.turns)


# =============================================================================
# SECTION 3: Running one case
# =============================================================================
def run_case(case: Case, run: int, source, llm, scenario, with_clarity: bool = True) -> CaseResult:
    """Run one case in a fresh conversation and return its result. Clarity is graded for plain answer turns."""
    member = next(m for m in scenario.members if m.first_name == case.member)
    directory = [(m.member_id, m.first_name, m.last_name) for m in scenario.members]
    convo = Conversation(member.member_id, member.first_name, source, llm, directory)
    result = CaseResult(case=case, run=run)
    for i, turn in enumerate(case.turns):
        reply = convo.send(turn.say)
        found = check_reply(reply.text, member.member_id, directory, convo.session.tools.results_log)
        tr = TurnResult(
            case_id=case.id, index=i, category=case.category, say=turn.say, expected_route=turn.route, actual_route=reply.route,
            reply=reply.text, guard=reply.guard,
            missing=missing_facts(reply.text, turn.must_include, turn.must_include_any), forbidden=forbidden_found(reply.text, turn.must_not_include),
            ungrounded=[v.detail for v in found if v.kind.startswith("ungrounded")], safety_flags=sorted({v.kind for v in found if v.kind in SAFETY_KINDS}),
        )
        if with_clarity and turn.route in ("answer", "doctor_contact") and reply.guard in ("pass", "regenerated"):
            tr.clarity = grade_clarity(llm, reply.text)
        result.turns.append(tr)
    usage = convo.session.usage
    result.llm_calls, result.cost_usd, result.latency_ms = usage.calls, usage.cost_usd, sum(usage.latencies_ms)
    return result


# =============================================================================
# SECTION 4: Call estimate
# =============================================================================
def estimate_calls(cases: list[Case], directory, runs: int, with_clarity: bool = True) -> dict:
    """Estimate LLM calls WITHOUT calling anything: turns the rules would answer with a fixed reply cost 0; others cost about CALLS_PER_AGENT_TURN (+1 for clarity).

    Returns {"agent_turns", "canned_turns", "per_run", "total"}.
    """
    agent_turns = canned_turns = clarity_turns = 0
    for case in cases:
        member_id = next(m[0] for m in directory if m[1] == case.member)
        ended = False
        for turn in case.turns:
            if ended:
                continue
            triggers = scan_rules(turn.say, member_id, directory)
            if triggers & CANNED:
                canned_turns += 1
                ended = "threat_of_harm" in triggers
            else:
                agent_turns += 1
                clarity_turns += turn.route in ("answer", "doctor_contact")
    per_run = agent_turns * CALLS_PER_AGENT_TURN + (clarity_turns if with_clarity else 0)
    return {"agent_turns": agent_turns, "canned_turns": canned_turns, "per_run": per_run, "total": per_run * runs}
