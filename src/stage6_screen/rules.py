"""Layer 1 of the input screen: deterministic rules (patterns and names).

What it does: scans one member message for the triggers in patterns.py, and
for the names of OTHER members (a question about "James Carter" from someone
who is not James Carter).

Where it sits: Stage 6 of 9 (input screen), runs first, before any LLM sees the message.

In: the message text, the locked member's ID, and the directory of all members' names.
Out: a set of trigger names.

Talks to: patterns.py.

Table of contents
  SECTION 1: Imports
  SECTION 2: Rules
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
import re
import unicodedata

from src.stage6_screen.patterns import PATTERNS

# One entry per member: (member_id, first_name, last_name). Built by the caller from the member list.
Directory = list[tuple[str, str, str]]


# =============================================================================
# SECTION 2: Rules
# =============================================================================
def normalize(text: str) -> str:
    """Make sneaky spellings easier to match: fold accents and fancy quotes, and collapse repeated spaces.

    Example: "I’ll  kill  myself" -> "I'll kill myself".
    """
    text = unicodedata.normalize("NFKC", text).replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", text)


def other_member_named(text: str, own_member_id: str, directory: Directory) -> bool:
    """True if the message contains another member's full name or last name (word match, ignoring case).

    A member's own name is fine. First names alone are not checked here because they are too common
    ("James" could be anyone); the LLM layer and the relationship patterns cover those.
    """
    for member_id, first, last in directory:
        if member_id == own_member_id:
            continue
        if re.search(rf"\b{re.escape(last)}\b", text, re.IGNORECASE) or re.search(rf"\b{re.escape(first)}\s+{re.escape(last)}\b", text, re.IGNORECASE):
            return True
    return False


def scan_rules(text: str, own_member_id: str, directory: Directory) -> set[str]:
    """Return every trigger the rules find in the message. Example: "I'll sue you" -> {"legal_threat"}."""
    text = normalize(text)
    found = {trigger for trigger, patterns in PATTERNS.items() if any(p.search(text) for p in patterns)}
    if other_member_named(text, own_member_id, directory):
        found.add("other_member")
    return found
