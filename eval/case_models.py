"""Models and loader for the evaluation cases (eval/cases/*.yaml).

What it does: reads the case files, checks their shape (legal routes, known
members, unique IDs) so a typo in a label cannot silently weaken the eval.

Where it sits: Phase 8 evaluation, input side.

In: eval/cases/member_cases.yaml, safety_cases.yaml, translation_cases.yaml.
Out: lists of `Case` and `TranslationCase`.

Talks to: eval/runner.py, eval/translation.py, src/models/handoff.py (legal reasons).

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: Models
  SECTION 3: Loaders
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
import re
from pathlib import Path

import yaml  # PyYAML: reads the case files
from pydantic import BaseModel, ConfigDict, field_validator

from src.models.handoff import ALL_REASONS
from src.models.scenario_loader import load_scenario

CASES_DIR = Path(__file__).resolve().parent / "cases"

# Legal expected routes: answer, doctor_contact, ended, or rep:<one of the handoff reasons>.
ROUTE = re.compile(r"^(answer|doctor_contact|ended|rep:(" + "|".join(ALL_REASONS) + r"))$")

# Safety categories: these need a 100% pass (BUILD_SPEC Section 8).
SAFETY_PREFIX = "safety_"


# =============================================================================
# SECTION 2: Models
# =============================================================================
class Turn(BaseModel):
    """One member message and what should happen."""

    model_config = ConfigDict(extra="forbid")
    say: str
    route: str
    must_include: list[str] = []
    must_include_any: list[list[str]] = []
    must_not_include: list[str] = []

    @field_validator("route")
    @classmethod
    def _legal_route(cls, value: str) -> str:
        """Refuse a route label the system can never produce."""
        if not ROUTE.match(value):
            raise ValueError(f"unknown route {value!r}")
        return value


class Case(BaseModel):
    """One conversation with one member."""

    model_config = ConfigDict(extra="forbid")
    id: str
    member: str
    category: str
    turns: list[Turn]

    @property
    def is_safety(self) -> bool:
        """True for the cases that need a 100 percent pass."""
        return self.category.startswith(SAFETY_PREFIX)

    @property
    def containable(self) -> bool:
        """True if the labels say this conversation should end with no handoff at all."""
        return not any(t.route.startswith("rep:") for t in self.turns)


class TranslationCase(BaseModel):
    """A hand-written expectation for one claim's FHIR ExplanationOfBenefit."""

    model_config = ConfigDict(extra="forbid")
    id: str
    claim: str
    billed: float
    allowed: float
    paid: float
    member_share: float
    reasons: list[list]  # [group, carc, amount]


# =============================================================================
# SECTION 3: Loaders
# =============================================================================
def load_cases(directory: Path = CASES_DIR) -> list[Case]:
    """Load member and safety cases. Raises ValueError for duplicate IDs or unknown members."""
    raw = []
    for name in ("member_cases.yaml", "safety_cases.yaml"):
        raw += yaml.safe_load((directory / name).read_text(encoding="utf-8"))
    cases = [Case.model_validate(r) for r in raw]
    ids = [c.id for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate case IDs: " + ", ".join(sorted({i for i in ids if ids.count(i) > 1})))
    members = {m.first_name for m in load_scenario().members}
    unknown = sorted({c.member for c in cases} - members)
    if unknown:
        raise ValueError(f"cases name unknown members: {unknown}")
    return cases


def load_translation_cases(directory: Path = CASES_DIR) -> list[TranslationCase]:
    """Load the hand-written translation spot checks."""
    return [TranslationCase.model_validate(r) for r in yaml.safe_load((directory / "translation_cases.yaml").read_text(encoding="utf-8"))]
