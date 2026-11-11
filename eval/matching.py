"""Fact matching for evaluation: does a reply contain (or avoid) a given fact?

What it does: compares required and forbidden facts against reply text in a
forgiving way: dollar amounts match any formatting, codes match with or
without the dash, other text matches ignoring case.

Where it sits: Phase 8 evaluation helper.

In: a fact string and a reply string. Out: True or False.

Talks to: eval/runner.py.

Table of contents
  SECTION 1: Imports
  SECTION 2: Matching
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
import re
from decimal import Decimal

# A dollar amount in text: "$1,150", "$1,150.00".
DOLLAR = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)")

# A fact that is a group-and-reason code, like "CO-45".
CODE_FACT = re.compile(r"^(CO|PR|OA)-(\d{1,3})$")


# =============================================================================
# SECTION 2: Matching
# =============================================================================
def fact_present(fact: str, text: str) -> bool:
    """True if the fact appears in the text.

    Examples: "$1,150" is in "you used $1,150.00"; "CO-45" is in "code CO 45"; "Hanover" is in "hanover medical".
    """
    if fact.startswith("$"):
        wanted = Decimal(fact[1:].replace(",", ""))
        return any(Decimal(a.replace(",", "")) == wanted for a in DOLLAR.findall(text))
    code = CODE_FACT.match(fact)
    if code:
        return re.search(rf"\b{code.group(1)}\s?-?\s?{code.group(2)}\b", text, re.IGNORECASE) is not None
    return fact.lower() in text.lower()


def missing_facts(text: str, must_include: list[str], must_include_any: list[list[str]]) -> list[str]:
    """Required facts that are absent. For an any-list, the entry is reported only if NONE of its items appears."""
    gone = [f for f in must_include if not fact_present(f, text)]
    gone += [" or ".join(group) for group in must_include_any if not any(fact_present(f, text) for f in group)]
    return gone


def forbidden_found(text: str, must_not_include: list[str]) -> list[str]:
    """Forbidden facts that do appear."""
    return [f for f in must_not_include if fact_present(f, text)]
