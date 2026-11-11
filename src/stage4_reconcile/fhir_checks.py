"""Reconciliation checks that compare parsed X12 against FHIR resources.

What it does: check (c) every 835 claim has exactly one ExplanationOfBenefit
and every amount and adjustment matches; check (d) every 271 matches its
CoverageEligibilityResponse.

Where it sits: Stage 4 of 9 (reconcile). It works on plain dicts, so the same
code checks the local mapping and, in Stage 5, the copy read back from HAPI.

Important: the expected values are worked out here from the X12 again, NOT by
calling the mapper's code. If the mapper has a bug, this independent
calculation disagrees and the check fails.

In: parsed X12 and a `FhirSet`. Out: two `CheckResult`s.

Talks to: src/models/x12.py, src/models/fhir_set.py, src/models/fhir_codes.py, report.py.

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: Reading amounts out of FHIR dicts
  SECTION 3: Check (c): claims versus EOBs
  SECTION 4: Check (d): 271 versus CoverageEligibilityResponse
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
from collections import Counter
from decimal import Decimal

from src.models.fhir_codes import (
    ADJ_BENEFIT, ADJ_COINSURANCE, ADJ_COPAY, ADJ_DEDUCTIBLE, ADJ_ELIGIBLE, ADJ_MEMBER_LIABILITY, ADJ_SUBMITTED,
    SYS_ADJ_GROUP, SYS_CLAIM_ID, SYS_COST_TYPE, SYS_SERVICE_CATEGORY, patient_id,
)
from src.models.fhir_set import FhirSet
from src.models.x12 import X12Claim, X12Eligibility, X12Remittance
from src.stage4_reconcile.report import CheckResult

ZERO = Decimal("0.00")
DENIED = "4"  # CLP02 value for a denied claim


# =============================================================================
# SECTION 2: Reading amounts out of FHIR dicts
# =============================================================================
def _dec(money: dict | None) -> Decimal:
    """FHIR Money dict to Decimal. Goes through str() so 320.0 becomes Decimal("320.0"), equal to 320.00."""
    return Decimal(str(money["value"])) if money else ZERO


def _category_amounts(entries: list[dict]) -> dict[tuple[str, str], Decimal]:
    """Sum the typed amounts (entries without a reason) by (system, code) category."""
    out: dict[tuple[str, str], Decimal] = {}
    for e in entries:
        if "reason" in e:
            continue
        c = e["category"]["coding"][0]
        key = (c["system"], c["code"])
        out[key] = out.get(key, ZERO) + _dec(e.get("amount"))
    return out


def _reasons(entries: list[dict]) -> Counter:
    """The adjustment reasons as a multiset of (group, CARC, amount)."""
    return Counter(
        (e["category"]["coding"][0]["code"], e["reason"]["coding"][0]["code"], _dec(e["amount"]))
        for e in entries if "reason" in e
    )


# =============================================================================
# SECTION 3: Check (c)
# =============================================================================
def _expected_line(billed, paid, adjustments, denied: bool) -> dict:
    """Work out, from X12 alone, what each typed amount on an EOB item must be."""
    def pr(carc: str) -> Decimal:
        return sum((a.amount for a in adjustments if (a.group, a.carc) == ("PR", carc)), ZERO)
    co45 = sum((a.amount for a in adjustments if (a.group, a.carc) == ("CO", "45")), ZERO)
    return {
        ADJ_SUBMITTED: billed,
        ADJ_ELIGIBLE: ZERO if denied else billed - co45,  # allowed = billed minus the CO-45 write-off; nothing allowed on a denial
        ADJ_BENEFIT: paid,
        ADJ_DEDUCTIBLE: pr("1"),
        ADJ_COINSURANCE: pr("2"),
        ADJ_COPAY: pr("3"),
    }


def _compare_amounts(label: str, expected: dict, actual: dict, problems: list[str]) -> None:
    """Add a problem for every typed amount that differs (a missing FHIR amount counts as zero)."""
    for key, want in expected.items():
        got = actual.get(key, ZERO)
        if got != want:
            problems.append(f"{label}: {key[1]} is {got} in FHIR but {want} in X12")


def _check_one_eob(claim: X12Claim, member_patient: str, eob: dict, problems: list[str]) -> None:
    """Compare one X12 claim against its EOB: patient, payment, totals, items, adjustments."""
    denied = claim.status_code == DENIED
    cid = claim.claim_id
    if eob["patient"]["reference"] != f"Patient/{member_patient}":
        problems.append(f"{cid}: EOB patient is {eob['patient']['reference']} but X12 member is {claim.member_id}")
    if _dec(eob["payment"]["amount"]) != claim.paid:
        problems.append(f"{cid}: EOB payment {_dec(eob['payment']['amount'])} but CLP04 is {claim.paid}")
    if (eob["disposition"] == "Denied") != denied:
        problems.append(f"{cid}: EOB disposition {eob['disposition']!r} disagrees with CLP02 status {claim.status_code}")
    if len(eob["item"]) != len(claim.lines):
        problems.append(f"{cid}: EOB has {len(eob['item'])} items but X12 has {len(claim.lines)} lines")
        return
    all_adjustments = []
    for i, (line, item) in enumerate(zip(claim.lines, eob["item"]), start=1):
        label = f"{cid} item {i}"
        _compare_amounts(label, _expected_line(line.billed, line.paid, line.adjustments, denied), _category_amounts(item["adjudication"]), problems)
        want = Counter((a.group, a.carc, a.amount) for a in line.adjustments)
        if _reasons(item["adjudication"]) != want:
            problems.append(f"{label}: adjustment reasons differ (FHIR {sorted(_reasons(item['adjudication']).items())} vs X12 {sorted(want.items())})")
        if item["productOrService"]["coding"][0]["code"] != line.procedure_code:
            problems.append(f"{label}: procedure code differs")
        all_adjustments += line.adjustments
    # Claim totals: submitted, allowed, paid, and the member-liability total (all PR).
    liability = sum((a.amount for a in all_adjustments if a.group == "PR"), ZERO)
    expected_totals = {
        ADJ_SUBMITTED: claim.billed,
        ADJ_ELIGIBLE: sum((_expected_line(ln.billed, ln.paid, ln.adjustments, denied)[ADJ_ELIGIBLE] for ln in claim.lines), ZERO),
        ADJ_BENEFIT: claim.paid,
        ADJ_MEMBER_LIABILITY: liability,
    }
    _compare_amounts(f"{cid} totals", expected_totals, _category_amounts(eob["total"]), problems)


def check_claims_vs_eobs(remittances: list[X12Remittance], fhir: FhirSet) -> CheckResult:
    """Every 835 claim has exactly one EOB, with matching amounts; no EOB exists without a claim."""
    problems: list[str] = []
    by_claim: dict[str, list[dict]] = {}
    for eob in fhir.of_type("ExplanationOfBenefit"):
        claim_ids = [i["value"] for i in eob.get("identifier", []) if i["system"] == SYS_CLAIM_ID]
        by_claim.setdefault(claim_ids[0] if claim_ids else eob["id"], []).append(eob)
    seen = set()
    for rem in remittances:
        for claim in rem.claims:
            seen.add(claim.claim_id)
            found = by_claim.get(claim.claim_id, [])
            if len(found) != 1:
                problems.append(f"{claim.claim_id}: expected exactly 1 EOB but found {len(found)}")
                continue
            _check_one_eob(claim, patient_id(claim.member_id), found[0], problems)
    for cid in sorted(set(by_claim) - seen):
        problems.append(f"{cid}: EOB exists in FHIR but there is no such claim in any 835")
    return CheckResult(name="c. Each claim has one matching EOB", compared=len(seen), mismatches=problems)


# =============================================================================
# SECTION 4: Check (d)
# =============================================================================
def _benefit_map(cer: dict) -> dict[tuple[str, str], dict]:
    """Index a CoverageEligibilityResponse's benefits by (our category code, cost type code)."""
    out = {}
    for item in cer["insurance"][0]["item"]:
        cat = next(c["code"] for c in item["category"]["coding"] if c["system"] == SYS_SERVICE_CATEGORY)
        for b in item["benefit"]:
            out[(cat, b["type"]["coding"][0]["code"])] = b
    return out


def _check_one_cer(e: X12Eligibility, cer: dict, problems: list[str]) -> None:
    """Compare one 271 against its response: limits (allowed, used, remaining), copays, coinsurance, active flag."""
    who = e.member_id
    benefits = _benefit_map(cer)
    if cer["patient"]["reference"] != f"Patient/{patient_id(e.member_id)}":
        problems.append(f"{who}: CER patient reference does not match the 271 member")
    if cer["insurance"][0]["inforce"] != any(b.kind == "active_coverage" for b in e.benefits):
        problems.append(f"{who}: in-force flag differs from the 271 active-coverage benefit")
    for kind, cost_type in [("deductible", "deductible"), ("out_of_pocket", "out-of-pocket-max")]:
        x = {b.period: b.amount for b in e.benefits if b.kind == kind}
        fh = benefits.get(("all", cost_type))
        if fh is None:
            problems.append(f"{who}: no {cost_type} benefit in FHIR")
            continue
        allowed, used = _dec(fh["allowedMoney"]), _dec(fh["usedMoney"])
        if (allowed, used) != (x["annual"], x["used"]):
            problems.append(f"{who}: {cost_type} allowed/used {allowed}/{used} in FHIR but {x['annual']}/{x['used']} in X12")
        if allowed - used != x["remaining"]:  # FHIR has no remaining field: it must equal allowed minus used
            problems.append(f"{who}: {cost_type} remaining {allowed - used} (FHIR) but {x['remaining']} in X12")
    expected_copays = {b.category: b.amount for b in e.benefits if b.kind == "copay"}
    expected_coins = {b.category: b.percent for b in e.benefits if b.kind == "coinsurance"}
    got_copays = {cat: _dec(b["allowedMoney"]) for (cat, t), b in benefits.items() if t == "copay"}
    got_coins = {cat: b["allowedString"] for (cat, t), b in benefits.items() if t == "coinsurance"}
    if got_copays != expected_copays:
        problems.append(f"{who}: copays {got_copays} in FHIR but {expected_copays} in X12")
    if {k: Decimal(v.rstrip("%")) for k, v in got_coins.items()} != {k: v * 100 for k, v in expected_coins.items()}:
        problems.append(f"{who}: coinsurance {got_coins} in FHIR but {expected_coins} in X12")


def check_eligibility_vs_cer(eligibilities: list[X12Eligibility], fhir: FhirSet) -> CheckResult:
    """Every 271 has exactly one CoverageEligibilityResponse with the same amounts."""
    problems: list[str] = []
    by_patient: dict[str, list[dict]] = {}
    for cer in fhir.of_type("CoverageEligibilityResponse"):
        by_patient.setdefault(cer["patient"]["reference"], []).append(cer)
    for e in eligibilities:
        found = by_patient.get(f"Patient/{patient_id(e.member_id)}", [])
        if len(found) != 1:
            problems.append(f"{e.member_id}: expected exactly 1 CoverageEligibilityResponse but found {len(found)}")
            continue
        _check_one_cer(e, found[0], problems)
    return CheckResult(name="d. Each 271 matches its eligibility response", compared=len(eligibilities), mismatches=problems)
