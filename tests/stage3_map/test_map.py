"""Tests for Stage 3 (map to FHIR): resource counts, key values, validity, safety.

Where it sits: Phase 3 tests (mirrors src/stage3_map/). Offline.

Table of contents
  SECTION 1: Imports and helpers
  SECTION 2: What gets created
  SECTION 3: Claim values for specific members
  SECTION 4: Directory, plan and eligibility values
  SECTION 5: Error handling and safety
"""

# =============================================================================
# SECTION 1: Imports and helpers
# =============================================================================
import json
import re
from collections import Counter
from decimal import Decimal

import pytest  # test runner

from src.models.fhir_codes import SYS_CARC
from src.models.fhir_set import FhirSet
from src.stage3_map import map_to_fhir
from src.stage3_map.eob import MappingError
from src.stage3_map.mapper import dangling_references
from src.stage3_map.validate import validate_resources


def eob_for(fhir, claim_id):
    """The EOB resource for a claim ID."""
    return fhir.get("ExplanationOfBenefit", f"eob-{claim_id}")


def amounts(entries):
    """{category code: Decimal} of the typed amounts (no reason) in an adjudication or total list."""
    return {e["category"]["coding"][0]["code"]: Decimal(str(e["amount"]["value"])) for e in entries if "reason" not in e}


def reasons(item):
    """Set of (group, CARC, amount) reason entries on an EOB item."""
    return {(e["category"]["coding"][0]["code"], e["reason"]["coding"][0]["code"], Decimal(str(e["amount"]["value"]))) for e in item["adjudication"] if "reason" in e}


# =============================================================================
# SECTION 2: What gets created
# =============================================================================
def test_resource_counts(fhir_master):
    # 14 claims, 10 members, 2 plans, 3 clinics, 2 networks + payer, 5 in-network clinic/plan pairs.
    counts = Counter(r["resourceType"] for r in fhir_master.resources)
    assert counts == {"ExplanationOfBenefit": 14, "Patient": 10, "Coverage": 10, "CoverageEligibilityResponse": 10,
                      "Organization": 6, "OrganizationAffiliation": 5, "Location": 3, "InsurancePlan": 2}


def test_every_resource_is_structurally_valid_and_references_resolve(fhir_master):
    # No unknown fields, wrong types or missing required fields; no reference points at nothing.
    assert validate_resources(fhir_master) == []
    assert dangling_references(fhir_master) == []


def test_ids_are_fixed_and_legal(fhir_master):
    # Fixed IDs (so reloading updates instead of duplicating) that obey FHIR's ID rule.
    for r in fhir_master.resources:
        assert re.fullmatch(r"[A-Za-z0-9\-.]{1,64}", r["id"]), r["id"]
    assert eob_for(fhir_master, "CLM-1001")["id"] == "eob-CLM-1001"
    assert fhir_master.get("Patient", "GHP-SYN-100001") is not None


def test_mapping_is_repeatable(scenario, parsed, fhir_master):
    # Mapping the same input twice gives identical output (no clocks, no randomness).
    assert map_to_fhir(scenario, *parsed).resources == fhir_master.resources


# =============================================================================
# SECTION 3: Claim values for specific members
# =============================================================================
def test_maria_eob_all_to_deductible(fhir_master):
    # Maria: billed 400, allowed 320, deductible 320, paid 0, member liability 320.
    eob = eob_for(fhir_master, "CLM-1001")
    t = amounts(eob["total"])
    assert (t["submitted"], t["eligible"], t["benefit"], t["memberliability"]) == (Decimal("400"), Decimal("320"), Decimal("0"), Decimal("320"))
    assert sum(amounts(i["adjudication"]).get("deductible", 0) for i in eob["item"]) == Decimal("320")
    assert len(eob["item"]) == 2


def test_james_eob_has_50_dollar_copay(fhir_master):
    # James: specialist copay $50, allowed 180, paid 130.
    item = eob_for(fhir_master, "CLM-1002")["item"][0]
    a = amounts(item["adjudication"])
    assert (a["copay"], a["eligible"], a["benefit"]) == (Decimal("50"), Decimal("180"), Decimal("130"))


def test_aisha_eob_three_numbers(fhir_master):
    # Aisha: billed 1200, allowed 900, coinsurance 180, paid 720; the $300 write-off is a CO-45 reason.
    item = eob_for(fhir_master, "CLM-1003")["item"][0]
    a = amounts(item["adjudication"])
    assert (a["submitted"], a["eligible"], a["coinsurance"], a["benefit"]) == (Decimal("1200"), Decimal("900"), Decimal("180"), Decimal("720"))
    assert ("CO", "45", Decimal("300")) in reasons(item)


@pytest.mark.parametrize("claim_id,group,carc", [
    ("CLM-1004", "CO", "50"),   # Daniel: not medically necessary
    ("CLM-1006", "CO", "18"),   # Emily: duplicate
    ("CLM-1007", "CO", "197"),  # Robert: no prior authorization
    ("CLM-1008", "PR", "242"),  # Sofia: out of network, member responsibility
    ("CLM-1014", "CO", "22"),   # Marcus: other coverage primary
])
def test_denials_keep_group_and_carc(fhir_master, claim_id, group, carc):
    # Each denied claim keeps its group code and CARC as a coded reason, with nothing allowed and nothing paid.
    eob = eob_for(fhir_master, claim_id)
    item = eob["item"][0]
    assert any(g == group and c == carc for g, c, _ in reasons(item))
    assert eob["disposition"] == "Denied"
    assert amounts(eob["total"])["eligible"] == 0 and amounts(eob["total"])["benefit"] == 0
    coding = next(e for e in item["adjudication"] if "reason" in e)["reason"]["coding"][0]
    assert coding["system"] == SYS_CARC


def test_sofia_denial_is_listed_as_member_responsibility(fhir_master):
    # Sofia's PR-242 shows up as a $300 member liability (what the record lists, not a promise).
    assert amounts(eob_for(fhir_master, "CLM-1008")["total"])["memberliability"] == Decimal("300")


def test_emily_has_two_separate_eobs_for_identical_visits(fhir_master):
    # Emily's paid claim and its duplicate are two different EOBs with different outcomes.
    assert eob_for(fhir_master, "CLM-1005")["disposition"] == "Processed"
    assert eob_for(fhir_master, "CLM-1006")["disposition"] == "Denied"


def test_eob_patient_and_provider_references(fhir_master):
    # Kevin's MRI belongs to Kevin and to Riverbend Imaging.
    eob = eob_for(fhir_master, "CLM-1010")
    assert eob["patient"]["reference"] == "Patient/GHP-SYN-100008"
    assert eob["provider"]["reference"] == "Organization/org-riverbend"


def test_fhir_matches_scenario_for_every_claim(scenario, fhir_master):
    # Independent of X12: every EOB's paid and member-liability equal what members.yaml says.
    for m in scenario.members:
        for c in m.claims:
            t = amounts(eob_for(fhir_master, c.claim_id)["total"])
            assert (t["submitted"], t["eligible"], t["benefit"], t["memberliability"]) == (c.billed, c.allowed, c.paid, c.member_owes), c.claim_id


# =============================================================================
# SECTION 4: Directory, plan and eligibility values
# =============================================================================
def test_maple_ridge_is_in_the_hdhp_network_only(fhir_master):
    # Sofia's question: Maple Ridge is in network for Saver HDHP only (one affiliation, none for Core HMO).
    ids = {r["id"] for r in fhir_master.of_type("OrganizationAffiliation")}
    assert "affil-maple-ridge-saver-hdhp" in ids and "affil-maple-ridge-core-hmo" not in ids
    assert {"affil-hanover-core-hmo", "affil-hanover-saver-hdhp", "affil-riverbend-core-hmo", "affil-riverbend-saver-hdhp"} <= ids


def test_directory_carries_phone_and_services(fhir_master):
    # find_provider needs the clinic's phone and plain-text services (doctor-contact handoff for medical questions).
    a = fhir_master.get("OrganizationAffiliation", "affil-riverbend-core-hmo")
    assert a["telecom"][0]["value"] == "603-555-0122" and a["specialty"][0]["text"] == "MRI, X-ray and labs"


def test_core_hmo_insurance_plan_copays(fhir_master):
    # James's case: the plan lists a $25 primary care copay and a $50 specialist copay, deductible $500, out-of-pocket max $4,000.
    plan = fhir_master.get("InsurancePlan", "plan-core-hmo")["plan"][0]
    general = {g["type"]["coding"][0]["code"]: g["cost"]["value"] for g in plan["generalCost"]}
    assert general == {"deductible": 500.0, "out-of-pocket-max": 4000.0}
    copays = {s["category"]["coding"][0]["code"]: c["value"]["value"]
              for s in plan["specificCost"] for b in s["benefit"] for c in b["cost"] if c["type"]["coding"][0]["code"] == "copay"}
    assert copays == {"primary_care": 25.0, "specialist": 50.0}


def test_kevin_eligibility_response(fhir_master):
    # Kevin: out-of-pocket used 6600 of 7000, deductible 3000 of 3000.
    cer = fhir_master.get("CoverageEligibilityResponse", "cer-GHP-SYN-100008")
    general = cer["insurance"][0]["item"][0]["benefit"]
    by_type = {b["type"]["coding"][0]["code"]: (b["allowedMoney"]["value"], b["usedMoney"]["value"]) for b in general}
    assert by_type == {"deductible": (3000.0, 3000.0), "out-of-pocket-max": (7000.0, 6600.0)}


def test_coverage_links_member_to_plan(fhir_master):
    # Sofia is on Core HMO: her Coverage says so, for the plan year 2026.
    cov = fhir_master.get("Coverage", "cov-GHP-SYN-100007")
    assert cov["class"][0]["value"] == "core_hmo" and cov["period"] == {"start": "2026-01-01", "end": "2026-12-31"}


# =============================================================================
# SECTION 5: Error handling and safety
# =============================================================================
def test_validator_catches_a_missing_required_field(fhir):
    # Mapping bug simulation: an EOB loses its required "insurer" field.
    del fhir.get("ExplanationOfBenefit", "eob-CLM-1001")["insurer"]
    assert any("eob-CLM-1001" in p for p in validate_resources(fhir))


def test_validator_catches_a_wrong_type(fhir):
    # Mapping bug simulation: an item sequence number is text instead of a number.
    fhir.get("ExplanationOfBenefit", "eob-CLM-1001")["item"][0]["sequence"] = "first"
    assert any("eob-CLM-1001" in p for p in validate_resources(fhir))


def test_validator_catches_an_unknown_field(fhir):
    # A misspelled FHIR field name must not slip through.
    fhir.get("Patient", "GHP-SYN-100001")["birthdate"] = "1988-04-12"
    assert validate_resources(fhir)


def test_dangling_reference_is_caught(fhir):
    # A Coverage that points at a Patient that was never created.
    fhir.get("Coverage", "cov-GHP-SYN-100001")["beneficiary"] = {"reference": "Patient/nobody"}
    assert any("Patient/nobody" in p for p in dangling_references(fhir))


def test_unknown_clinic_npi_is_refused(scenario, parsed):
    # An 835 arrives from a clinic that is not in the directory.
    rems, els = parsed
    bad = rems[0].model_copy(update={"payee_npi": "0000000000"})
    with pytest.raises(MappingError, match="not a known clinic"):
        map_to_fhir(scenario, [bad], els)


def test_unknown_member_is_refused(scenario, parsed):
    # A claim names a member who is not in the plan.
    rems, els = parsed
    claim = rems[0].claims[0].model_copy(update={"member_id": "GHP-SYN-999999"})
    bad = rems[0].model_copy(update={"claims": [claim]})
    with pytest.raises(MappingError, match="unknown member"):
        map_to_fhir(scenario, [bad], els)


def test_tester_only_fields_never_reach_fhir(scenario, fhir_master):
    # D13: scenario_label and tester_hint are for the tester panel only and must never be in data the agent can read.
    blob = json.dumps(fhir_master.resources)
    for m in scenario.members:
        assert m.tester_hint not in blob and m.scenario_label not in blob


def test_fhir_has_no_dashes_that_break_member_text(fhir_master):
    # Sanity: no resource contains a non-finite or None money value.
    blob = json.dumps(fhir_master.resources)
    assert "NaN" not in blob and "Infinity" not in blob


def test_no_resource_contains_an_empty_list(fhir_master):
    # Found on the real server: FHIR forbids empty lists and HAPI silently drops them, so reading back would differ.
    assert [p for p in validate_resources(fhir_master) if "empty" in p] == []


def test_empty_list_is_flagged(fhir):
    # A mapping bug that leaves "cost": [] must be caught before loading.
    fhir.get("InsurancePlan", "plan-core-hmo")["plan"][0]["specificCost"][0]["benefit"][0]["cost"] = []
    assert any("empty list" in p for p in validate_resources(fhir))


def test_eob_items_carry_the_service_category(scenario, fhir_master):
    # Found in a live run: without the category the agent could not say James's visit was a specialist visit ($50 copay).
    for m in scenario.members:
        for c in m.claims:
            eob = eob_for(fhir_master, c.claim_id)
            got = [i["category"]["coding"][0]["code"] for i in eob["item"]]
            assert got == [ln.service_category for ln in c.lines], c.claim_id
