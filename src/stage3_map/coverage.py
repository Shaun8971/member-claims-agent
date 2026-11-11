"""Maps each member's enrolment to a FHIR Coverage resource.

What it does: one Coverage per member saying they are actively covered by a
plan for the plan year, with the plan recorded as a Coverage class.

Where it sits: Stage 3 of 9 (map to FHIR).

In: a `Scenario`. Out: a list of Coverage dicts.

Talks to: src/models/fhir_codes.py, fhir_helpers.py. eob.py and eligibility.py
point at these Coverages.

Table of contents
  SECTION 1: Imports
  SECTION 2: Coverage builder
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from src.models.fhir_codes import (
    PAYER_ORG_ID, SYS_COVERAGE_CLASS, SYS_MEMBER_ID, SYS_SUBSCRIBER_REL, coverage_id, patient_id,
)
from src.models.scenario import Scenario
from src.stage3_map.fhir_helpers import concept, ref


# =============================================================================
# SECTION 2: Coverage builder
# =============================================================================
def map_coverages(s: Scenario) -> list[dict]:
    """One active Coverage per member. The plan is stored as class "plan" (id and name)."""
    year = s.payer.plan_year
    out = []
    for m in s.members:
        plan = s.plan(m.plan_id)
        out.append(
            {
                "resourceType": "Coverage", "id": coverage_id(m.member_id), "status": "active",
                "identifier": [{"system": SYS_MEMBER_ID, "value": m.member_id}],
                "subscriberId": m.member_id,
                "beneficiary": ref("Patient", patient_id(m.member_id)),
                "subscriber": ref("Patient", patient_id(m.member_id)),  # individual plans: the member is their own subscriber
                "relationship": concept(SYS_SUBSCRIBER_REL, "self"),
                "period": {"start": f"{year}-01-01", "end": f"{year}-12-31"},  # the plan year
                "payor": [ref("Organization", PAYER_ORG_ID)],
                "class": [{"type": concept(SYS_COVERAGE_CLASS, "plan"), "value": plan.plan_id, "name": plan.name}],
            }
        )
    return out
