"""Maps the payer, each clinic, and each plan's network to FHIR Organization resources.

What it does: builds three kinds of Organization: the health plan (payer), the
clinics (providers), and one "network" organization per plan that the clinics
belong to.

Where it sits: Stage 3 of 9 (map to FHIR), provider directory part 1.

In: a `Scenario`. Out: a list of Organization dicts.

Talks to: src/models/fhir_codes.py (IDs), fhir_helpers.py, and affiliation.py
(which links clinics to networks).

Table of contents
  SECTION 1: Imports
  SECTION 2: Organization builders
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from src.models.fhir_codes import (
    PAYER_ORG_ID, SYS_NPI, SYS_ORG_TYPE, SYS_PAYER_ID, SYS_PLANNET_ORG_TYPE,
    clinic_org_id, network_id,
)
from src.models.scenario import Scenario
from src.stage3_map.fhir_helpers import concept, phone, ref


# =============================================================================
# SECTION 2: Organization builders
# =============================================================================
def map_organizations(s: Scenario) -> list[dict]:
    """Payer, clinics and plan networks as Organization resources."""
    payer = {
        "resourceType": "Organization", "id": PAYER_ORG_ID, "active": True,
        "identifier": [{"system": SYS_PAYER_ID, "value": s.payer.payer_id}],  # the (synthetic) payer ID
        "type": [concept(SYS_ORG_TYPE, "pay", "Payer")],
        "name": s.payer.name,
        "telecom": [phone(s.payer.member_services_phone)],
    }
    clinics = [
        {
            "resourceType": "Organization", "id": clinic_org_id(c.clinic_id), "active": True,
            "identifier": [{"system": SYS_NPI, "value": c.npi}],  # synthetic NPI (fails the real check digit)
            "type": [concept(SYS_ORG_TYPE, "prov", "Healthcare Provider")],
            "name": c.name,
            "telecom": [phone(c.phone)],
            "address": [{"line": [c.address.street], "city": c.address.city, "state": c.address.state, "postalCode": c.address.zip}],
        }
        for c in s.clinics
    ]
    networks = [
        {
            "resourceType": "Organization", "id": network_id(p.plan_id), "active": True,
            "type": [concept(SYS_PLANNET_ORG_TYPE, "ntwk", "Network")],  # Plan-Net marks a network with type "ntwk"
            "name": f"{p.name} provider network",
            "partOf": ref("Organization", PAYER_ORG_ID),  # the network belongs to the payer
        }
        for p in s.plans
    ]
    return [payer, *clinics, *networks]
