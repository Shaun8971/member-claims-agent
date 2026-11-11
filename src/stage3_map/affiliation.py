"""Maps "this clinic is in this plan's network" to FHIR OrganizationAffiliation resources.

What it does: one OrganizationAffiliation for every (clinic, plan) pair where
the clinic is in network. It also carries the clinic's services text and phone,
which is what the agent's find_provider tool reads (Stage 8).

Where it sits: Stage 3 of 9 (map to FHIR), provider directory part 3.
Plan-Net (the Da Vinci provider directory profile) uses this resource for
network membership. A clinic NOT in a plan's network simply has no resource
for that plan, so "not in network" means "no affiliation".

In: a `Scenario`. Out: a list of OrganizationAffiliation dicts.

Talks to: src/models/fhir_codes.py, fhir_helpers.py, organization.py and
location.py (the resources it points at).

Table of contents
  SECTION 1: Imports
  SECTION 2: Affiliation builder
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from src.models.fhir_codes import PAYER_ORG_ID, affiliation_id, clinic_org_id, location_id, network_id
from src.models.scenario import Scenario
from src.stage3_map.fhir_helpers import phone, ref


# =============================================================================
# SECTION 2: Affiliation builder
# =============================================================================
def map_affiliations(s: Scenario) -> list[dict]:
    """One OrganizationAffiliation per in-network (clinic, plan) pair."""
    out = []
    for clinic in s.clinics:
        for plan_id in clinic.in_network_for:
            out.append(
                {
                    "resourceType": "OrganizationAffiliation", "id": affiliation_id(clinic.clinic_id, plan_id), "active": True,
                    "organization": ref("Organization", PAYER_ORG_ID),  # the payer whose network it is
                    "participatingOrganization": ref("Organization", clinic_org_id(clinic.clinic_id)),  # the clinic
                    "network": [ref("Organization", network_id(plan_id))],  # which plan network
                    "location": [ref("Location", location_id(clinic.clinic_id))],
                    "specialty": [{"text": clinic.services}],  # plain-text services, e.g. "MRI, X-ray and labs"
                    "telecom": [phone(clinic.phone)],
                }
            )
    return out
