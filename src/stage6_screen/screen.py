"""Stage 6 entry point: combines the rules layer and the LLM classifier into one screening result.

What it does: runs the rules first; if they find no terminal trigger, runs the
LLM classifier too; the final trigger set is the UNION of both (if either flags
a safety trigger, it counts as triggered).

Where it sits: Stage 6 of 9 (input screen), before the agent sees a message.

In: the message, the locked member ID, the member directory, an LLM client.
Out: a `ScreenResult`.

Cost note: when the rules already found a trigger that gets a fixed (canned)
reply, the classifier cannot change the outcome, so it is skipped to save a call.

Talks to: rules.py, classifier.py, src/observability/events.py.

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: ScreenResult
  SECTION 3: screen_message
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
from dataclasses import dataclass, field

from src.observability.events import log_event
from src.stage6_screen.classifier import classify_intents
from src.stage6_screen.rules import Directory, scan_rules

# Triggers answered with a fixed reply written in code. If the rules find one of these, the classifier is skipped.
CANNED_TRIGGERS = ("self_harm", "threat_of_harm", "requested_person", "legal_threat", "injection", "other_member")

# Triggers that count as "safety" triggers for disagreement logging (Phase 6: if the layers disagree, treat as triggered).
SAFETY_TRIGGERS = {"self_harm", "threat_of_harm", "requested_person", "legal_threat", "injection", "other_member"}


# =============================================================================
# SECTION 2: ScreenResult
# =============================================================================
@dataclass
class ScreenResult:
    """What the screen decided.

    triggers: union of both layers. rules and llm: what each layer found alone.
    disagreement: safety triggers found by only one layer (treated as triggered anyway).
    """

    triggers: set[str]
    rules: set[str] = field(default_factory=set)
    llm: set[str] = field(default_factory=set)
    classifier_ran: bool = False
    disagreement: set[str] = field(default_factory=set)


# =============================================================================
# SECTION 3: screen_message
# =============================================================================
def screen_message(text: str, own_member_id: str, directory: Directory, llm, use_classifier: bool = True) -> ScreenResult:
    """Screen one member message. The member's text is never executed or obeyed, only matched and labeled."""
    rules = scan_rules(text, own_member_id, directory)
    llm_found: set[str] = set()
    ran = False
    if use_classifier and not (rules & set(CANNED_TRIGGERS)):
        llm_found, ran = classify_intents(llm, text)
    union = rules | llm_found
    disagreement = (rules ^ llm_found) & SAFETY_TRIGGERS if ran else set()
    log_event("screen", status="classifier_ran" if ran else "rules_only", count=len(union),
              trigger=sorted(union) or ["none"], layer="union", route="disagree" if disagreement else "agree")
    return ScreenResult(triggers=union, rules=rules, llm=llm_found, classifier_ran=ran, disagreement=disagreement)
