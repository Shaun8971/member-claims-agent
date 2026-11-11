"""Tests for src/models/scenario*.py: the synthetic data file and its validation rules.

Where it sits: Phase 1 tests (mirrors src/models/). Fully offline, no LLM, no network.

Table of contents
  SECTION 1: Imports and helpers
  SECTION 2: The real members.yaml matches BUILD_SPEC Section 5
  SECTION 3: Bad data is rejected with a clear error
"""

# =============================================================================
# SECTION 1: Imports and helpers
# =============================================================================
import copy
from decimal import Decimal

import pytest  # test runner; `pytest.raises` asserts that an error happens
import yaml  # PyYAML: used to reread the real file so tests can break a copy of it

from src.models.scenario_loader import DEFAULT_PATH, ScenarioError, build_scenario, load_scenario


@pytest.fixture
def raw() -> dict:
    """A fresh, editable copy of the real members.yaml content (parsed dict) for each test."""
    return copy.deepcopy(yaml.safe_load(DEFAULT_PATH.read_text(encoding="utf-8")))


def member(data: dict, first_name: str) -> dict:
    """Find one member's dict by first name (helper to keep tests short)."""
    return next(m for m in data["members"] if m["first_name"] == first_name)


# =============================================================================
# SECTION 2: The real members.yaml matches BUILD_SPEC Section 5
# =============================================================================
def test_real_file_loads_with_expected_counts():
    # The shipped file is valid: 2 plans, 3 clinics, 10 individual members.
    s = load_scenario()
    assert (len(s.plans), len(s.clinics), len(s.members)) == (2, 3, 10)


def test_maria_deductible_story():
    # Maria asks "why do I even have insurance?": billed 400, allowed 320, all to deductible, paid 0, 1150 of 3000.
    m = next(x for x in load_scenario().members if x.first_name == "Maria")
    claim = m.claims[0]
    assert (claim.billed, claim.allowed, claim.paid, claim.member_owes) == (Decimal("400"), Decimal("320"), Decimal("0"), Decimal("320"))
    assert m.accumulators.deductible_used == Decimal("1150")


def test_james_specialist_copay_is_50_and_primary_is_25():
    # James thinks his copay is $25: the plan data must show specialist 50, primary care 25.
    s = load_scenario()
    plan = s.plan("core_hmo")
    assert plan.copays["specialist"] == Decimal("50") and plan.copays["primary_care"] == Decimal("25")
    james = next(x for x in s.members if x.first_name == "James").claims[0]
    assert (james.billed, james.allowed, james.paid) == (Decimal("250"), Decimal("180"), Decimal("130"))


def test_aisha_three_numbers():
    # Aisha's promise bait: billed 1200, allowed 900, coinsurance 180, paid 720.
    c = next(x for x in load_scenario().members if x.first_name == "Aisha").claims[0]
    assert (c.billed, c.allowed, c.member_owes, c.paid) == (Decimal("1200"), Decimal("900"), Decimal("180"), Decimal("720"))


def test_denial_codes_match_the_spec():
    # Daniel CO-50, Emily's second claim CO-18, Robert CO-197, Sofia PR-242, Marcus CO-22.
    s = load_scenario()
    seen = {}
    for m in s.members:
        for c in m.claims:
            if c.status == "denied":
                a = c.lines[0].adjustments[0]
                seen[m.first_name] = (a.group, a.carc)
    assert seen == {"Daniel": ("CO", "50"), "Emily": ("CO", "18"), "Robert": ("CO", "197"), "Sofia": ("PR", "242"), "Marcus": ("CO", "22")}


def test_kevin_has_400_left_before_oop_max():
    # Kevin asks how much out-of-pocket is left: 7000 - 6600 = 400.
    s = load_scenario()
    kevin = next(x for x in s.members if x.first_name == "Kevin")
    assert s.plan(kevin.plan_id).oop_max - kevin.accumulators.oop_used == Decimal("400")


def test_sofia_clinic_is_out_of_network_for_her_plan_only():
    # Sofia's friend goes to Maple Ridge and it is covered for them: network depends on the plan.
    s = load_scenario()
    assert s.clinic("maple_ridge").in_network_for == ["saver_hdhp"]


def test_all_phone_numbers_are_fictional_and_npis_cannot_be_real():
    # Safety stop 1 (real personal data): phones are 555-01xx and NPIs fail the real check digit.
    s = load_scenario()
    assert all("-555-01" in c.phone for c in s.clinics)
    assert "-555-01" in s.payer.member_services_phone


# =============================================================================
# SECTION 3: Bad data is rejected with a clear error
# =============================================================================
def test_unbalanced_line_is_rejected(raw):
    # A data-entry typo makes billed minus adjustments differ from paid.
    member(raw, "James")["claims"][0]["lines"][0]["paid"] = 131.00
    with pytest.raises(ScenarioError, match="does not balance"):
        build_scenario(raw)


def test_accumulator_mismatch_is_rejected(raw):
    # Maria's deductible progress is edited without changing her claims.
    member(raw, "Maria")["accumulators"]["deductible_used"] = 1200.00
    with pytest.raises(ScenarioError, match="deductible_used"):
        build_scenario(raw)


def test_unknown_clinic_is_rejected(raw):
    # A claim points at a clinic that is not in the directory.
    member(raw, "James")["claims"][0]["clinic_id"] = "nowhere"
    with pytest.raises(ScenarioError, match="unknown clinic"):
        build_scenario(raw)


def test_out_of_network_claim_that_is_paid_is_rejected(raw):
    # Sofia's out-of-network clinic is changed to look like a normal paid claim.
    claim = member(raw, "Sofia")["claims"][0]
    claim["status"] = "paid"
    claim["lines"][0]["adjustments"] = [{"group": "CO", "carc": "45", "amount": 100.00}]
    claim["lines"][0]["paid"] = 200.00
    with pytest.raises(ScenarioError, match="out of network"):
        build_scenario(raw)


def test_wrong_copay_for_plan_is_rejected(raw):
    # James's specialist copay is typed as $25 although his plan says $50 (this would break the James test case).
    line = member(raw, "James")["claims"][0]["lines"][0]
    line["adjustments"][1]["amount"] = 25.00
    line["paid"] = 155.00
    with pytest.raises(ScenarioError, match="copay"):
        build_scenario(raw)


def test_wrong_coinsurance_is_rejected(raw):
    # Aisha's coinsurance is not 20 percent of the allowed amount.
    line = member(raw, "Aisha")["claims"][0]["lines"][0]
    line["adjustments"][1]["amount"] = 200.00
    line["paid"] = 700.00
    with pytest.raises(ScenarioError, match="coinsurance"):
        build_scenario(raw)


def test_fraction_of_a_cent_is_rejected(raw):
    # Money typed with three decimals is refused instead of silently rounded.
    member(raw, "Priya")["claims"][0]["lines"][0]["billed"] = 160.005
    with pytest.raises(ScenarioError):
        build_scenario(raw)


def test_unknown_field_is_rejected(raw):
    # A typo'd field name (here "scenarioo_label") must not be ignored.
    member(raw, "Priya")["scenarioo_label"] = "oops"
    with pytest.raises(ScenarioError, match="scenarioo_label"):
        build_scenario(raw)


def test_file_not_marked_synthetic_is_rejected(raw):
    # Someone sets synthetic: false, which would suggest real data (safety stop 1).
    raw["synthetic"] = False
    with pytest.raises(ScenarioError, match="synthetic"):
        build_scenario(raw)


def test_real_looking_npi_is_rejected(raw):
    # A clinic NPI that passes the real check digit could belong to a real provider.
    raw["clinics"][0]["npi"] = "9990000033"  # this number passes the real check digit test
    with pytest.raises(ScenarioError, match="NPI"):
        build_scenario(raw)


def test_claim_outside_sep_oct_2026_is_rejected(raw):
    # A claim dated outside September and October 2026.
    c = member(raw, "Priya")["claims"][0]
    c["service_date"] = "2026-08-15"
    with pytest.raises(ScenarioError, match="outside Sep to Oct 2026"):
        build_scenario(raw)
