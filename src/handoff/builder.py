"""Builds a handoff package, saves it to the local queue file, and makes the UI card.

What it does: code fills in the member and claim context and the priority; the
LLM only supplies the short note. The package is appended to
data/handoffs/queue.jsonl (a stand-in for a real rep queue) and returned as a card.

Where it sits: used by Stage 8 (the handoff_to_rep tool) and Stage 6 routing.

In: member ID, claim IDs, the member's words, what the agent said, a reason, a note.
Out: a `HandoffCard`, plus one appended line in the queue file.

Talks to: src/models/handoff.py, src/config.py, src/observability/events.py.

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: Building and saving
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
import json
import uuid  # makes a unique ID for each handoff
from datetime import datetime, timezone
from pathlib import Path

from src.config import data_dir
from src.models.handoff import ALL_REASONS, REASON_LABEL, URGENT_REASONS, HandoffCard, HandoffPackage
from src.observability.events import log_event

# Tests point this at a temp file so they never write to data/handoffs. None = use the configured folder.
QUEUE_PATH_OVERRIDE: Path | None = None

# How much of the member's message and the agent's earlier replies to keep in the package.
MAX_QUESTION_CHARS = 1000
MAX_AGENT_SAID = 3  # the last three agent replies are enough context for a rep


def queue_path() -> Path:
    """Where the queue file lives (data/handoffs/queue.jsonl unless overridden)."""
    return QUEUE_PATH_OVERRIDE or data_dir("handoff_dir") / "queue.jsonl"


# =============================================================================
# SECTION 2: Building and saving
# =============================================================================
def card_title(reason: str) -> str:
    """The card heading. Urgent ones start with "URGENT: " (D10 asks for it at the top)."""
    label = REASON_LABEL[reason].lower() if reason in URGENT_REASONS else REASON_LABEL[reason]
    return f"URGENT: {label}" if reason in URGENT_REASONS else f"Handoff to a rep: {label}"


def create_handoff(
    *, member_id: str, claim_ids: list[str], question: str, agent_said: list[str],
    reason: str, note: str, flags: list[str] | None = None,
) -> HandoffCard:
    """Build the package, append it to the queue file, log an event (no text), and return the card.

    Raises ValueError for an unknown reason.
    """
    if reason not in ALL_REASONS:
        raise ValueError(f"unknown handoff reason {reason!r}")
    package = HandoffPackage(
        handoff_id="HO-" + uuid.uuid4().hex[:8].upper(),
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        member_id=member_id,
        claim_ids=sorted(set(claim_ids)),
        question=question[:MAX_QUESTION_CHARS],
        agent_said=agent_said[-MAX_AGENT_SAID:],
        reason=reason,
        priority="URGENT" if reason in URGENT_REASONS else "NORMAL",
        note=note.strip()[:400],
        flags=flags or [],
    )
    path = queue_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:  # one JSON object per line; the file is the demo's rep queue
        f.write(json.dumps(package.model_dump()) + "\n")
    log_event("handoff_created", member_id=member_id, reason=reason, priority=package.priority, claim_ids=package.claim_ids)
    return HandoffCard(title=card_title(reason), priority=package.priority, package=package)
