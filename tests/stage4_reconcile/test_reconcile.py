"""Tests for Stage 4 (reconcile): passes on good data, fails loudly on each kind of corruption.

Where it sits: Phase 3 tests (mirrors src/stage4_reconcile/). Offline.

Table of contents
  SECTION 1: Imports and helpers
  SECTION 2: Good data passes
  SECTION 3: Corrupted X12 is caught
  SECTION 4: Corrupted FHIR is caught
  SECTION 5: Report and failure behavior
"""

# =============================================================================
# SECTION 1: Imports and helpers
# =============================================================================
from decimal import Decimal

import pytest  # test runner

from src.models.fhir_set import FhirSet
from src.stage4_reconcile import ReconciliationError, assert_ok, reconcile, write_report
from src.stage4_reconcile.fhir_checks import check_claims_vs_eobs, check_eligibility_vs_cer
from src.stage4_reconcile.report import CheckResult
from src.stage4_reconcile.x12_checks import check_claims_balance, check_payment_totals


def failing(report):
    """Names of the checks that failed in a report."""
    return [c.name[0] for c in report.checks if not c.passed]


def first_item_amount(fhir, claim_id, code):
    """The first adjudication entry with this category code on a claim's first item (so a test can change it)."""
    item = fhir.get("ExplanationOfBenefit", f"eob-{claim_id}")["item"][0]
    return next(e for e in item["adjudication"] if "reason" not in e and e["category"]["coding"][0]["code"] == code)


# =============================================================================
# SECTION 2: Good data passes
# =============================================================================
def test_all_four_checks_pass_on_good_data(parsed, fhir_master):
    # The untouched pipeline output reconciles on every check, with real numbers compared.
    report = reconcile(*parsed, fhir_master)
    assert report.ok
    assert [c.compared for c in report.checks] == [14, 6, 14, 10]


# =============================================================================
# SECTION 3: Corrupted X12 is caught
# =============================================================================
def test_unbalanced_claim_fails_check_a(parsed):
    # A clinic's 835 says it paid $1 more than the adjustments allow.
    rems, _ = parsed
    claim = rems[0].claims[0]
    bad_claim = claim.model_copy(update={"paid": claim.paid + Decimal("1.00")})
    bad = rems[0].model_copy(update={"claims": [bad_claim, *rems[0].claims[1:]]})
    assert check_claims_balance([bad]).mismatches


def test_wrong_patient_responsibility_fails_check_a(parsed):
    # CLP05 does not equal the PR adjustments on the lines.
    rems, _ = parsed
    claim = rems[0].claims[0]
    bad_claim = claim.model_copy(update={"patient_responsibility": claim.patient_responsibility + Decimal("5.00")})
    bad = rems[0].model_copy(update={"claims": [bad_claim]})
    assert any("CLP05" in m for m in check_claims_balance([bad]).mismatches)


def test_bpr_total_mismatch_fails_check_b(parsed):
    # The payment says $10 more was sent than the claims add up to.
    rems, _ = parsed
    bad = rems[0].model_copy(update={"payment_total": rems[0].payment_total + Decimal("10.00")})
    assert check_payment_totals([bad]).mismatches


# =============================================================================
# SECTION 4: Corrupted FHIR is caught
# =============================================================================
def test_changed_allowed_amount_fails_check_c(parsed, fhir):
    # The mapper (or the server) holds Maria's allowed amount as 300 instead of 320.
    first_item_amount(fhir, "CLM-1001", "eligible")["amount"]["value"] = 300.0
    report = reconcile(*parsed, fhir)
    assert failing(report) == ["c"]
    assert any("eligible" in m for m in report.checks[2].mismatches)


def test_changed_adjustment_reason_fails_check_c(parsed, fhir):
    # James's CARC 45 write-off is stored with the wrong code.
    item = fhir.get("ExplanationOfBenefit", "eob-CLM-1002")["item"][0]
    next(e for e in item["adjudication"] if "reason" in e)["reason"]["coding"][0]["code"] = "46"
    assert failing(reconcile(*parsed, fhir)) == ["c"]


def test_missing_eob_fails_check_c(parsed, fhir):
    # One EOB was never loaded.
    fhir.resources = [r for r in fhir.resources if r["id"] != "eob-CLM-1005"]
    assert any("CLM-1005" in m and "found 0" in m for m in check_claims_vs_eobs(parsed[0], fhir).mismatches)


def test_duplicate_eob_fails_check_c(parsed, fhir):
    # A claim ends up with two EOBs (what a bad reload would do).
    dup = dict(fhir.get("ExplanationOfBenefit", "eob-CLM-1005"))
    dup["id"] = "eob-CLM-1005-copy"
    fhir.resources.append(dup)
    assert any("found 2" in m for m in check_claims_vs_eobs(parsed[0], fhir).mismatches)


def test_orphan_eob_fails_check_c(parsed, fhir):
    # An EOB exists for a claim that is in no 835.
    orphan = dict(fhir.get("ExplanationOfBenefit", "eob-CLM-1005"))
    orphan["id"] = "eob-CLM-9999"
    orphan["identifier"] = [{"system": orphan["identifier"][0]["system"], "value": "CLM-9999"}]
    fhir.resources.append(orphan)
    assert any("CLM-9999" in m for m in check_claims_vs_eobs(parsed[0], fhir).mismatches)


def test_wrong_patient_on_eob_fails_check_c(parsed, fhir):
    # An EOB is attached to the wrong member (the privacy-critical mistake).
    fhir.get("ExplanationOfBenefit", "eob-CLM-1013")["patient"]["reference"] = "Patient/GHP-SYN-100002"
    assert any("EOB patient" in m for m in check_claims_vs_eobs(parsed[0], fhir).mismatches)


def test_changed_deductible_used_fails_check_d(parsed, fhir):
    # Maria's deductible-used in FHIR is off by $100.
    cer = fhir.get("CoverageEligibilityResponse", "cer-GHP-SYN-100001")
    cer["insurance"][0]["item"][0]["benefit"][0]["usedMoney"]["value"] = 1050.0
    assert failing(reconcile(*parsed, fhir)) == ["d"]


def test_changed_copay_fails_check_d(parsed, fhir):
    # James's specialist copay is stored as 25 instead of 50.
    cer = fhir.get("CoverageEligibilityResponse", "cer-GHP-SYN-100002")
    for item in cer["insurance"][0]["item"]:
        for b in item["benefit"]:
            if b["type"]["coding"][0]["code"] == "copay" and b["allowedMoney"]["value"] == 50.0:
                b["allowedMoney"]["value"] = 25.0
    assert any("copays" in m for m in check_eligibility_vs_cer(parsed[1], fhir).mismatches)


def test_missing_cer_fails_check_d(parsed, fhir):
    # A member's eligibility response is missing.
    fhir.resources = [r for r in fhir.resources if r["id"] != "cer-GHP-SYN-100003"]
    assert any("found 0" in m for m in check_eligibility_vs_cer(parsed[1], fhir).mismatches)


# =============================================================================
# SECTION 5: Report and failure behavior
# =============================================================================
def test_nothing_compared_is_not_a_pass():
    # An empty input must not look like success.
    assert not CheckResult(name="x", compared=0, mismatches=[]).passed
    assert not reconcile([], [], FhirSet(resources=[])).ok


def test_assert_ok_raises_with_the_report(parsed, fhir):
    # A failed reconciliation stops the build and shows what disagreed.
    first_item_amount(fhir, "CLM-1001", "eligible")["amount"]["value"] = 1.0
    with pytest.raises(ReconciliationError, match="CLM-1001"):
        assert_ok(reconcile(*parsed, fhir))


def test_report_is_written_as_readable_markdown(parsed, fhir_master, tmp_path):
    # The report file has a table with PASS for each check.
    path = tmp_path / "sub" / "report.md"
    write_report(reconcile(*parsed, fhir_master), path)
    text = path.read_text()
    assert text.count("PASS") == 4 and "a. Each claim balances" in text
