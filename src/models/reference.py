"""Pydantic models and loader for the plain-language reference files (reference/*.yaml).

What it does: reads reference/adjustment_codes.yaml and reference/glossary.yaml
and checks their shape, so the agent's lookup tools (Stage 8) can trust them.

Where it sits: Phase 1 data, used by Stage 8 of 9 (agent tools:
explain_adjustment_code and lookup_term).

In: the two YAML files. Out: `AdjustmentReference` and `Glossary` objects.

Talks to: reference/adjustment_codes.yaml, reference/glossary.yaml, and
tests/models/test_reference.py (which checks every code used in
scenarios/members.yaml is explained).

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: Adjustment code models
  SECTION 3: Glossary models
  SECTION 4: Loaders
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
from pathlib import Path

import yaml  # PyYAML: reads the YAML files into dicts and lists
from pydantic import BaseModel, ConfigDict, Field

# Folder holding the reference files. Change only if the folder moves.
REFERENCE_DIR = Path(__file__).resolve().parents[2] / "reference"

_STRICT = ConfigDict(extra="forbid")  # a typo in a YAML key is an error, not silently ignored


# =============================================================================
# SECTION 2: Adjustment code models
# =============================================================================
class GroupCodeInfo(BaseModel):
    """Plain-language meaning of a group code (CO, PR, OA): WHO the adjusted money belongs to."""

    model_config = _STRICT
    name: str
    plain_explanation: str
    member_note: str  # a safe sentence the agent can reuse: states what the record lists, no promises


class CodeInfo(BaseModel):
    """Plain-language meaning of one CARC (Claim Adjustment Reason Code), the number saying WHY money moved."""

    model_config = _STRICT
    short_name: str
    plain_explanation: str
    usual_group: str = Field(pattern=r"^(CO|PR|OA)$")  # the group code this reason usually appears with
    possible_error_check: str  # what to compare in the member's record if they think it is wrong


class AdjustmentReference(BaseModel):
    """The whole adjustment_codes.yaml file."""

    model_config = _STRICT
    group_codes: dict[str, GroupCodeInfo]
    codes: dict[str, CodeInfo]


# =============================================================================
# SECTION 3: Glossary models
# =============================================================================
class GlossaryTerm(BaseModel):
    """One insurance word explained from scratch: definition, example, and other ways to say it."""

    model_config = _STRICT
    term: str
    aliases: list[str]  # other phrasings a member might type, so lookup can find the term
    definition: str
    example: str


class Glossary(BaseModel):
    """The whole glossary.yaml file."""

    model_config = _STRICT
    terms: list[GlossaryTerm]

    def find(self, word: str) -> GlossaryTerm | None:
        """Find a term by its name or an alias, ignoring case. Returns None if unknown.

        Example: glossary.find("Co-Pay") -> the copay entry.
        """
        needle = word.strip().lower()
        for t in self.terms:
            if needle == t.term.lower() or needle in (a.lower() for a in t.aliases):
                return t
        return None


# =============================================================================
# SECTION 4: Loaders
# =============================================================================
def load_adjustment_reference(path: Path = REFERENCE_DIR / "adjustment_codes.yaml") -> AdjustmentReference:
    """Read and validate reference/adjustment_codes.yaml."""
    return AdjustmentReference.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def load_glossary(path: Path = REFERENCE_DIR / "glossary.yaml") -> Glossary:
    """Read and validate reference/glossary.yaml."""
    return Glossary.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
