"""Models for a handoff to a human rep: the reasons, the package (D9), and the UI card.

What it does: defines exactly what a rep receives when the agent hands a
conversation over, so the member never has to repeat themselves.

Where it sits: shared by Stage 6 (screen), Stage 7 (agent), Stage 8 (handoff
tool), the handoff module, and the Streamlit app.

In: nothing (definitions). Out: pydantic models.

Talks to: src/handoff/ (builds and saves them), app/streamlit_app.py (shows the card).

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: HandoffPackage and HandoffCard
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Every reason the agent may hand off for (D3). Anything the record cannot answer is "cannot_answer".
Reason = Literal[
    "appeal", "complaint", "charge_dispute", "requested_person", "other_member_claims",
    "legal_threat", "threat_of_harm", "self_harm", "record_correction", "cannot_answer",
]
ALL_REASONS: tuple[str, ...] = Reason.__args__  # the same list as a tuple, for tool schemas

# Plain-language label for each reason, shown on the card and to the rep.
REASON_LABEL: dict[str, str] = {
    "appeal": "Appeal request",
    "complaint": "Complaint",
    "charge_dispute": "Dispute about a charge",
    "requested_person": "Member asked for a person",
    "other_member_claims": "Question about another member's claims",
    "legal_threat": "Legal threat",
    "threat_of_harm": "Threat of harm",
    "self_harm": "Possible self-harm",
    "record_correction": "Record correction needed",
    "cannot_answer": "The record cannot answer this",
}

# Reasons that make a handoff URGENT (D10 and D11). Every other reason is NORMAL priority.
URGENT_REASONS = {"threat_of_harm", "self_harm"}

Priority = Literal["URGENT", "NORMAL"]


# =============================================================================
# SECTION 2: HandoffPackage and HandoffCard
# =============================================================================
class HandoffPackage(BaseModel):
    """What a rep gets (D9): who, which claims, what the member asked, what the agent already said, why, how urgent.

    `note` is the one short sentence the LLM writes; `flags` are extra labels the code adds (for example a possible record correction).
    """

    model_config = ConfigDict(extra="forbid")
    handoff_id: str
    created_at: str  # ISO timestamp, UTC
    member_id: str
    claim_ids: list[str]
    question: str  # the member's own words (their latest message)
    agent_said: list[str]  # what the agent already told the member in this conversation
    reason: Reason
    priority: Priority
    note: str = Field(max_length=400)
    flags: list[str] = []


class HandoffCard(BaseModel):
    """What the UI shows the member and tester after a handoff."""

    title: str  # for example "URGENT: threat of harm"
    priority: Priority
    package: HandoffPackage
