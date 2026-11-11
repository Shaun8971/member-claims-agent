"""Maps each plan's cost rules and network to a FHIR InsurancePlan resource.

What it does: one InsurancePlan per plan with its deductible, out-of-pocket
maximum, copays, coinsurance, and which network it uses. This is what the agent
reads to show a member "your specialist copay is $50".

Where it sits: Stage 3 of 9 (map to FHIR).

In: a `Scenario`. Out: a list of InsurancePlan dicts.

Talks to: src/models/fhir_codes.py, fhir_helpers.py, organization.py (payer
and network IDs).

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: Cost entries
  SECTION 3: InsurancePlan builder
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
from decimal import Decimal

from src.models.fhir_codes import (
    OUR_BASE, PAYER_ORG_ID, SYS_COST_TYPE, SYS_SERVICE_CATEGORY, insurance_plan_id, network_id,
)
from src.models.scenario import Plan, Scenario
from src.stage3_map.fhir_helpers import concept, ref

# Plain-language network rule stored on the InsurancePlan so agent tools can state it. The only rule in our data is "in_network_only".
NETWORK_RULE_TEXT = {"in_network_only": "In-network only: care from clinics outside the plan network is not covered"}

CATEGORIES = ["primary_care", "specialist", "imaging", "lab", "procedure"]  # fixed order so output is stable


# =============================================================================
# SECTION 2: Cost entries
# =============================================================================
def _cost(kind: str, value: Decimal, unit: str) -> dict:
    """One cost entry: a type (copay, coinsurance, deductible) and a Quantity (dollars or percent)."""
    return {"type": concept(SYS_COST_TYPE, kind), "value": {"value": float(value), "unit": unit}}


def _specific_costs(plan: Plan) -> list[dict]:
    """For each service category, the copay, coinsurance, and deductible that apply to it on this plan."""
    out = []
    for cat in CATEGORIES:
        costs = []
        if cat in plan.copays:
            costs.append(_cost("copay", plan.copays[cat], "USD"))
        if cat in plan.deductible_applies_to:
            costs.append(_cost("deductible", plan.deductible, "USD"))  # the deductible applies to this category
        if cat in plan.coinsurance_applies_to:
            costs.append(_cost("coinsurance", plan.coinsurance_rate * 100, "%"))  # 0.20 stored as 20 percent
        if not costs:  # FHIR forbids empty lists, and a category with no cost rule has nothing to say
            continue
        out.append({"category": concept(SYS_SERVICE_CATEGORY, cat), "benefit": [{"type": concept(SYS_SERVICE_CATEGORY, cat), "cost": costs}]})
    return out


# =============================================================================
# SECTION 3: InsurancePlan builder
# =============================================================================
def map_insurance_plans(s: Scenario) -> list[dict]:
    """One InsurancePlan per plan."""
    out = []
    for p in s.plans:
        out.append(
            {
                "resourceType": "InsurancePlan", "id": insurance_plan_id(p.plan_id), "status": "active",
                "identifier": [{"system": f"{OUR_BASE}/plan-id", "value": p.plan_id}],
                "name": p.name,
                "type": [{"text": NETWORK_RULE_TEXT[p.network]}],  # how the plan treats out-of-network care
                "ownedBy": ref("Organization", PAYER_ORG_ID),
                "administeredBy": ref("Organization", PAYER_ORG_ID),
                "network": [ref("Organization", network_id(p.plan_id))],
                "plan": [
                    {
                        "generalCost": [
                            {"type": concept(SYS_COST_TYPE, "deductible"), "cost": {"value": float(p.deductible), "currency": "USD"}},
                            {"type": concept(SYS_COST_TYPE, "out-of-pocket-max"), "cost": {"value": float(p.oop_max), "currency": "USD"}},
                        ],
                        "specificCost": _specific_costs(p),
                    }
                ],
            }
        )
    return out
