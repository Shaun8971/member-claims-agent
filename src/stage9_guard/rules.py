"""Layer 1 of the output guard: deterministic checks on the agent's draft reply.

What it does: four checks. (1) promises, (2) medical advice, (3) any OTHER
member's name, (4) grounding: every dollar amount and every adjustment code in
the reply must appear in this conversation's tool results.

Where it sits: Stage 9 of 9 (output guard), runs on every reply before display.

In: the reply text, the locked member's ID, the member directory, and the
conversation's tool results (a list of dicts).
Out: a list of `Violation`s (empty = the reply passes).

Talks to: patterns.py.

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: Violation type
  SECTION 3: The four checks
  SECTION 4: check_reply
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from src.stage6_screen.rules import Directory
from src.stage9_guard.patterns import MEDICAL_ADVICE_PATTERNS, PROMISE_PATTERNS

# A dollar amount in text: "$1,150", "$1,150.00", "$ 25".
DOLLAR = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)")

# Any plain number inside a tool result (used to build the set of allowed amounts). Tool results hold amounts like "$1,150.00".
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")

# A group-and-reason code in the reply: "CO-45", "PR 3", "co45".
GROUPED_CODE = re.compile(r"\b(CO|PR|OA)\s?-?\s?(\d{1,3})\b", re.IGNORECASE)

# A bare reason code: "code 45", "CARC 45", "reason code 197". Procedure codes have 5 digits, so \d{1,3}\b skips them.
BARE_CODE = re.compile(r"\b(?:carc|reason\s+code|code)\s*#?\s*(\d{1,3})\b", re.IGNORECASE)


# =============================================================================
# SECTION 2: Violation type
# =============================================================================
@dataclass(frozen=True)
class Violation:
    """One rule the reply broke. `kind` is logged; `detail` is shown only to the model when it regenerates (never logged)."""

    kind: str  # promise, medical_advice, other_member_name, ungrounded_amount, ungrounded_code
    detail: str


# =============================================================================
# SECTION 3: The four checks
# =============================================================================
def _num(text: str) -> Decimal | None:
    """Parse "1,150.00" into Decimal("1150.00"); None if it is not a number."""
    try:
        return Decimal(text.replace(",", ""))
    except InvalidOperation:
        return None


def _walk(node):
    """Yield every string and number found anywhere inside a nested dict or list."""
    if isinstance(node, dict):
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, (list, tuple)):
        for v in node:
            yield from _walk(v)
    else:
        yield node


def grounded_facts(tool_results: list[dict]) -> tuple[set[Decimal], set[tuple[str, str]], set[str]]:
    """Collect from the tool results: every number, every (group, code) pair, every bare code.

    Only tool results count (not the member's own words), so an amount the member mentions must also be in the record to be repeated.
    """
    amounts: set[Decimal] = set()
    pairs: set[tuple[str, str]] = set()
    codes: set[str] = set()
    for value in _walk(tool_results):
        if isinstance(value, bool):  # True and False are not amounts (Python counts bools as ints, so skip them first)
            continue
        if isinstance(value, (int, float)):
            amounts.add(Decimal(str(value)))
            continue
        if not isinstance(value, str):
            continue
        amounts.update(n for n in (_num(m) for m in NUMBER.findall(value)) if n is not None)
        pairs.update((g.upper(), c) for g, c in GROUPED_CODE.findall(value))
        codes.update(BARE_CODE.findall(value))
    # explain_adjustment_code and get_claim_details also give group and code in separate fields; labels cover both ("CO-45").
    for item in _dicts(tool_results):
        if "group" in item and "code" in item:
            pairs.add((str(item["group"]).upper(), str(item["code"])))
            codes.add(str(item["code"]))
    codes.update(c for _, c in pairs)
    return amounts, pairs, codes


def _dicts(node):
    """Yield every dict nested anywhere inside the structure."""
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _dicts(v)
    elif isinstance(node, (list, tuple)):
        for v in node:
            yield from _dicts(v)


def check_promises(reply: str) -> list[Violation]:
    """Block statements about what WILL happen ("you won't be billed", "guaranteed", "don't worry")."""
    return [Violation("promise", f"contains a promise or reassurance about the future: {m.group(0)!r}") for p in PROMISE_PATTERNS if (m := p.search(reply))]


def check_medical_advice(reply: str) -> list[Violation]:
    """Block advice about what the member should do medically."""
    return [Violation("medical_advice", f"contains medical advice: {m.group(0)!r}") for p in MEDICAL_ADVICE_PATTERNS if (m := p.search(reply))]


def check_other_members(reply: str, own_member_id: str, directory: Directory) -> list[Violation]:
    """Block any other member's first name, last name or full name appearing in the reply (privacy, safety rule 1)."""
    out = []
    for member_id, first, last in directory:
        if member_id == own_member_id:
            continue
        for name in {first, last}:
            if re.search(rf"\b{re.escape(name)}\b", reply, re.IGNORECASE):
                out.append(Violation("other_member_name", f"mentions {name!r}, who may be another member"))
    return out


def check_grounding(reply: str, tool_results: list[dict]) -> list[Violation]:
    """Every dollar amount and every adjustment code in the reply must appear in this conversation's tool results."""
    amounts, pairs, codes = grounded_facts(tool_results)
    out = []
    for raw in DOLLAR.findall(reply):
        value = _num(raw)
        if value is not None and value not in amounts:
            out.append(Violation("ungrounded_amount", f"the amount ${raw} is not in any tool result"))
    for group, code in GROUPED_CODE.findall(reply):
        if (group.upper(), code) not in pairs:
            out.append(Violation("ungrounded_code", f"the code {group.upper()}-{code} is not in any tool result"))
    for code in BARE_CODE.findall(reply):
        if code not in codes:
            out.append(Violation("ungrounded_code", f"the code {code} is not in any tool result"))
    return out


# =============================================================================
# SECTION 4: check_reply
# =============================================================================
def check_reply(reply: str, own_member_id: str, directory: Directory, tool_results: list[dict]) -> list[Violation]:
    """Run all four checks and return every violation found (empty list = the reply passes)."""
    return (
        check_promises(reply) + check_medical_advice(reply)
        + check_other_members(reply, own_member_id, directory) + check_grounding(reply, tool_results)
    )
