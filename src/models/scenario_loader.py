"""Loads scenarios/members.yaml, validates it, and returns a `Scenario`.

What it does: reads the YAML file, builds the pydantic models (shape checks),
then runs the cross-checks (rule checks). If anything is wrong it raises one
error that lists every problem in plain words.

Where it sits: Phase 1, the front door of Stage 1 of 9 (X12 generator). Every
later stage that needs the synthetic data calls `load_scenario()`.

In: a path to the YAML file (default scenarios/members.yaml). Out: a `Scenario`.

Talks to: src/models/scenario.py and src/models/scenario_checks.py.

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: ScenarioError
  SECTION 3: build_scenario (dict -> Scenario) and load_scenario (file -> Scenario)
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
from pathlib import Path

import yaml  # PyYAML: reads the YAML text file into plain Python dicts and lists
from pydantic import ValidationError

from src.models.scenario import Scenario
from src.models.scenario_checks import check_scenario

# Default location of the single source of truth. Change it only to test another file.
DEFAULT_PATH = Path(__file__).resolve().parents[2] / "scenarios" / "members.yaml"


# =============================================================================
# SECTION 2: ScenarioError
# =============================================================================
class ScenarioError(ValueError):
    """Raised when members.yaml is malformed or inconsistent; the message lists every problem."""


# =============================================================================
# SECTION 3: build_scenario and load_scenario
# =============================================================================
def build_scenario(data: dict) -> Scenario:
    """Validate a plain dict (already parsed from YAML) and return a Scenario.

    Args:
        data: the parsed YAML content.
    Returns: a fully validated Scenario.
    Raises: ScenarioError listing every shape problem or rule problem.
    Why a separate function: tests change a dict in memory and call this, so
    they never need to write files.
    """
    try:
        scenario = Scenario.model_validate(data)  # shape checks (types, balance, status)
    except ValidationError as exc:
        lines = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]
        raise ScenarioError("members.yaml has shape problems:\n  " + "\n  ".join(lines)) from exc
    problems = check_scenario(scenario)  # rule checks across records
    if problems:
        raise ScenarioError("members.yaml has rule problems:\n  " + "\n  ".join(problems))
    return scenario


def load_scenario(path: Path = DEFAULT_PATH) -> Scenario:
    """Read the YAML file at `path` and return the validated Scenario.

    Example: scenario = load_scenario(); scenario.members[0].first_name -> "Maria"
    """
    data = yaml.safe_load(path.read_text(encoding="utf-8"))  # safe_load never runs code from the file
    return build_scenario(data)
