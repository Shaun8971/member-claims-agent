"""Maps each parsed 835 claim to a FHIR ExplanationOfBenefit (EOB).

What it does: builds one EOB per claim. The EOB is the claim as a member sees
it: what was billed, what the plan allowed, what it paid, what the member
owes and why, with every adjustment kept as group code plus CARC.

Where it sits: Stage 3 of 9 (map to FHIR). The input is the PARSED X12 (not
members.yaml), so Stage 4 can prove the translation lost nothing.

In: parsed 835 remittances and the `Scenario` (to find member plan and clinic by ID).
Out: a list of ExplanationOfBenefit dicts.

Where the money lives (FHIR paths):
  ExplanationOfBenefit.item[].adjudication[]  per-service-line money breakdown
  ExplanationOfBenefit.total[]                claim totals
  ExplanationOfBenefit.payment                what was paid and when

Follows the CARIN Blue Button style where practical; simplifications are
listed in docs/decisions.md.

Talks to: src/models/x12.py (input), src/models/fhir_codes.py, fhir_helpers.py.

Table of contents
  SECTION 1: Imports
  SECTION 2: Money helpers for one line
  SECTION 3: Items and totals
  SECTION 4: The EOB resource
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from decimal import Decimal

from src.models.fhir_codes import (
    ADJ_BENEFIT, ADJ_ELIGIBLE, ADJ_MEMBER_LIABILITY, ADJ_SUBMITTED, PAYER_ORG_ID, PR_CARC_TO_CATEGORY,
    SYS_ADJ_GROUP, SYS_CARC, SYS_CLAIM_ID, SYS_CLAIM_TYPE, SYS_CPT, SYS_PAYER_CLAIM, SYS_SERVICE_CATEGORY,
    clinic_org_id, coverage_id, eob_id, patient_id,
)
from src.models.scenario import Scenario
from src.models.x12 import X12Claim, X12Remittance, X12ServiceLine
from src.stage3_map.fhir_helpers import coding, concept, money, ref

ZERO = Decimal("0.00")
DENIED_STATUS = "4"  # CLP02 value for a denied claim


class MappingError(ValueError):
    """Raised when an X12 value cannot be tied to a known member or clinic."""


# =============================================================================
# SECTION 2: Money helpers for one line
# =============================================================================
def _amount(category: tuple[str, str], value: Decimal) -> dict:
    """An adjudication entry: category (what kind of amount) plus the dollar value."""
    return {"category": {"coding": [coding(*category)]}, "amount": money(value)}


def _allowed(line: X12ServiceLine, denied: bool) -> Decimal:
    """Allowed amount of a line: billed minus the CO-45 write-off; zero when the claim is denied."""
    if denied:
        return ZERO
    return line.billed - sum((a.amount for a in line.adjustments if (a.group, a.carc) == ("CO", "45")), ZERO)


def _member_liability(adjustments) -> Decimal:
    """Sum of every PR (patient responsibility) adjustment."""
    return sum((a.amount for a in adjustments if a.group == "PR"), ZERO)


# =============================================================================
# SECTION 3: Items and totals
# =============================================================================
def _item(seq: int, line: X12ServiceLine, denied: bool, category: str | None) -> dict:
    """One EOB item for one SVC line, with submitted/eligible/benefit, PR amounts, and every adjustment reason."""
    adjudication = [_amount(ADJ_SUBMITTED, line.billed), _amount(ADJ_ELIGIBLE, _allowed(line, denied)), _amount(ADJ_BENEFIT, line.paid)]
    for adj in line.adjustments:
        if adj.group == "PR" and adj.carc in PR_CARC_TO_CATEGORY:  # PR-1 deductible, PR-2 coinsurance, PR-3 copay
            adjudication.append(_amount(PR_CARC_TO_CATEGORY[adj.carc], adj.amount))
    for adj in line.adjustments:  # the reason entries: group in category, CARC in reason
        adjudication.append(
            {
                "category": {"coding": [coding(SYS_ADJ_GROUP, adj.group)]},
                "reason": {"coding": [coding(SYS_CARC, adj.carc)]},
                "amount": money(adj.amount),
            }
        )
    item = {
        "sequence": seq,
        "productOrService": {"coding": [coding(SYS_CPT, line.procedure_code)]},  # procedure code by number only
        "adjudication": adjudication,
    }
    if line.service_date:
        item["servicedDate"] = line.service_date.isoformat()
    if category:  # which plan rule bucket the service falls in (primary care, specialist, ...). X12 does not carry it, so it comes from the scenario.
        item["category"] = concept(SYS_SERVICE_CATEGORY, category)
    return item


def _totals(claim: X12Claim, denied: bool) -> list[dict]:
    """Claim-level totals: submitted, eligible, benefit, memberliability."""
    allowed = sum((_allowed(ln, denied) for ln in claim.lines), ZERO)
    liability = sum((_member_liability(ln.adjustments) for ln in claim.lines), ZERO)
    return [_amount(c, v) for c, v in [(ADJ_SUBMITTED, claim.billed), (ADJ_ELIGIBLE, allowed), (ADJ_BENEFIT, claim.paid), (ADJ_MEMBER_LIABILITY, liability)]]


# =============================================================================
# SECTION 4: The EOB resource
# =============================================================================
def map_eobs(s: Scenario, remittances: list[X12Remittance]) -> list[dict]:
    """One ExplanationOfBenefit per claim across all remittances.

    Raises MappingError if a claim's member ID or the payment's clinic NPI is unknown.
    """
    members = {m.member_id: m for m in s.members}
    categories = {(c.claim_id, i): ln.service_category for m in s.members for c in m.claims for i, ln in enumerate(c.lines)}
    clinics = {c.npi: c for c in s.clinics}
    out = []
    for rem in remittances:
        if rem.payee_npi not in clinics:
            raise MappingError(f"835 payee NPI {rem.payee_npi!r} is not a known clinic")
        clinic = clinics[rem.payee_npi]
        for claim in rem.claims:
            if claim.member_id not in members:
                raise MappingError(f"claim {claim.claim_id}: unknown member {claim.member_id!r}")
            denied = claim.status_code == DENIED_STATUS
            eob = {
                "resourceType": "ExplanationOfBenefit", "id": eob_id(claim.claim_id), "status": "active",
                "identifier": [
                    {"system": SYS_CLAIM_ID, "value": claim.claim_id},  # CLP01
                    {"system": SYS_PAYER_CLAIM, "value": claim.payer_claim_number},  # CLP07
                ],
                "type": concept(SYS_CLAIM_TYPE, "professional"),
                "use": "claim",
                "patient": ref("Patient", patient_id(claim.member_id)),
                "created": rem.payment_date.isoformat(),
                "insurer": ref("Organization", PAYER_ORG_ID),
                "provider": ref("Organization", clinic_org_id(clinic.clinic_id)),
                "outcome": "complete",  # the plan finished processing it (a denial is a completed decision)
                "disposition": "Denied" if denied else "Processed",
                "billablePeriod": {"start": claim.service_start.isoformat(), "end": claim.service_end.isoformat()} if claim.service_start else None,
                "insurance": [{"focal": True, "coverage": ref("Coverage", coverage_id(claim.member_id))}],
                "item": [_item(i, ln, denied, categories.get((claim.claim_id, i - 1))) for i, ln in enumerate(claim.lines, start=1)],
                "total": _totals(claim, denied),
                "payment": {"amount": money(claim.paid), "date": rem.payment_date.isoformat()},
            }
            out.append({k: v for k, v in eob.items() if v is not None})  # drop billablePeriod if unknown
    return out
