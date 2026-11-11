"""Shared pytest fixtures: the whole pipeline through Stage 3, built once per test run.

Where it sits: test support for Phases 3 onward. Offline, no network.

Table of contents
  SECTION 1: Imports
  SECTION 2: Fixtures
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
import copy

import pytest  # test runner; fixtures give tests ready-made objects

import src.handoff.builder as handoff_builder
import src.observability.events as events
from src.models.fhir_set import FhirSet
from src.models.scenario_loader import load_scenario
from src.stage1_generate.run import generate_x12
from src.stage2_parse import parse_271, parse_835
from src.stage3_map import map_to_fhir


# =============================================================================
# SECTION 2: Fixtures
# =============================================================================
@pytest.fixture(scope="session")
def scenario():
    """The validated synthetic scenario."""
    return load_scenario()


@pytest.fixture(scope="session")
def parsed(scenario):
    """(remittances, eligibilities): all generated X12 parsed back, i.e. exactly what Stage 3 receives."""
    files = generate_x12(scenario)
    rems = [r for n, t in sorted(files.items()) if n.startswith("835_") for r in parse_835(t)]
    els = [e for n, t in sorted(files.items()) if n.startswith("271_") for e in parse_271(t)]
    return rems, els


@pytest.fixture(scope="session")
def fhir_master(scenario, parsed):
    """The mapped FHIR set. Treat as read-only; use the `fhir` fixture when a test wants to change something."""
    return map_to_fhir(scenario, *parsed)


@pytest.fixture
def fhir(fhir_master):
    """A private deep copy of the FHIR set that a test may corrupt freely."""
    return FhirSet(resources=copy.deepcopy(fhir_master.resources))


@pytest.fixture(autouse=True)
def isolate_outputs(tmp_path, monkeypatch):
    """Send logs and the handoff queue to a temp folder for EVERY test, so tests never write into data/ or leave real-looking handoffs."""
    monkeypatch.setattr(events, "LOG_PATH_OVERRIDE", tmp_path / "events.jsonl")
    monkeypatch.setattr(handoff_builder, "QUEUE_PATH_OVERRIDE", tmp_path / "queue.jsonl")
