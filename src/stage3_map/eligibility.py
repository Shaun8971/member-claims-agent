"""Maps each parsed 271 to a FHIR CoverageEligibilityResponse.

What it does: one CoverageEligibilityResponse per member holding the deductible
and out-of-pocket (allowed and used), copays, and coinsurance, which is how the
agent knows "you have used $1,150 of your $3,000 deductible".

Where it sits: Stage 3 of 9 (map to FHIR). The input is the PARSED X12.

In: parsed 271 results. Out: a list of CoverageEligibilityResponse dicts.

Where the numbers live (FHIR paths):
  insurance[0].item[]           one entry per service category (our own code tags it)
  insurance[0].item[].benefit[] type + allowedMoney + usedMoney
  FHIR has no "remaining" field; remaining = allowed minus used.

The first item is the plan-wide one (category "all": deductible and
out-of-pocket). Then one item per copay or coinsurance category. Our own
service-category code keeps "primary care" and "specialist" apart, because
X12 gives both the same service type number (98).

Talks to: src/models/x12.py (input), src/models/fhir_codes.py, fhir_helpers.py.

Table of contents
  SECTION 1: Imports
  SECTION 2: Items
  SECTION 3: The resource
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from src.models.fhir_codes import (
    PAYER_ORG_ID, SYS_COST_TYPE, SYS_MEMBER_ID, SYS_SERVICE_CATEGORY, SYS_X12_SERVICE_TYPE,
    coverage_id, eligibility_id, patient_id,
)
from src.models.x12 import X12Benefit, X12Eligibility
from src.stage3_map.fhir_helpers import coding, concept, money, ref


# =============================================================================
# SECTION 2: Items
# =============================================================================
def _category(service_type: str, our_category: str) -> dict:
    """item.category: the X12 service type number plus our own category name."""
    return {"coding": [coding(SYS_X12_SERVICE_TYPE, service_type), coding(SYS_SERVICE_CATEGORY, our_category)]}


def _limit(kind: str, benefits: list[X12Benefit]) -> dict | None:
    """Deductible or out-of-pocket as one benefit entry with allowed (yearly) and used amounts."""
    by_period = {b.period: b.amount for b in benefits if b.kind == kind}
    if "annual" not in by_period or "used" not in by_period:
        return None
    return {
        "type": concept(SYS_COST_TYPE, "deductible" if kind == "deductible" else "out-of-pocket-max"),
        "allowedMoney": money(by_period["annual"]),
        "usedMoney": money(by_period["used"]),
    }


def _items(benefits: list[X12Benefit]) -> list[dict]:
    """The plan-wide limits item, then one item per copay or coinsurance category."""
    limits = [b for b in (_limit("deductible", benefits), _limit("out_of_pocket", benefits)) if b]
    items = [{"category": _category("30", "all"), "benefit": limits}]
    for b in benefits:
        if b.kind == "copay":
            benefit = {"type": concept(SYS_COST_TYPE, "copay"), "allowedMoney": money(b.amount)}
        elif b.kind == "coinsurance":
            benefit = {"type": concept(SYS_COST_TYPE, "coinsurance"), "allowedString": f"{(b.percent * 100).normalize():f}%"}  # 0.20 -> "20%"
        else:
            continue
        items.append({"category": _category(b.service_type, b.category or "all"), "benefit": [benefit]})
    return items


# =============================================================================
# SECTION 3: The resource
# =============================================================================
def map_eligibility(eligibilities: list[X12Eligibility], created: str) -> list[dict]:
    """One CoverageEligibilityResponse per 271. `created` is the answer date as YYYY-MM-DD."""
    return [
        {
            "resourceType": "CoverageEligibilityResponse", "id": eligibility_id(e.member_id),
            "status": "active", "purpose": ["benefits"],
            "patient": ref("Patient", patient_id(e.member_id)),
            "created": created,
            # R4 requires a link to the original request; we have no request resource, so we point at it by identifier only.
            "request": {"identifier": {"system": SYS_MEMBER_ID, "value": e.member_id}},
            "outcome": "complete",
            "insurer": ref("Organization", PAYER_ORG_ID),
            "insurance": [
                {
                    "coverage": ref("Coverage", coverage_id(e.member_id)),
                    "inforce": any(b.kind == "active_coverage" for b in e.benefits),
                    "benefitPeriod": {"start": e.plan_start.isoformat(), "end": e.plan_end.isoformat()},
                    "item": _items(e.benefits),
                }
            ],
        }
        for e in eligibilities
    ]
