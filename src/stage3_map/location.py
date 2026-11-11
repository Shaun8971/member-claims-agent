"""Maps each clinic's address and phone to a FHIR Location resource.

What it does: one Location per clinic, so a member can be told where to go.

Where it sits: Stage 3 of 9 (map to FHIR), provider directory part 2.

In: a `Scenario`. Out: a list of Location dicts.

Talks to: src/models/fhir_codes.py, fhir_helpers.py, organization.py (the
Location points back at its clinic Organization).

Table of contents
  SECTION 1: Imports
  SECTION 2: Location builder
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from src.models.fhir_codes import clinic_org_id, location_id
from src.models.scenario import Scenario
from src.stage3_map.fhir_helpers import phone, ref


# =============================================================================
# SECTION 2: Location builder
# =============================================================================
def map_locations(s: Scenario) -> list[dict]:
    """One Location per clinic."""
    return [
        {
            "resourceType": "Location", "id": location_id(c.clinic_id), "status": "active",
            "name": c.name,
            "telecom": [phone(c.phone)],
            "address": {"line": [c.address.street], "city": c.address.city, "state": c.address.state, "postalCode": c.address.zip},
            "managingOrganization": ref("Organization", clinic_org_id(c.clinic_id)),  # the clinic runs this site
        }
        for c in s.clinics
    ]
