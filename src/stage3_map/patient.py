"""Maps each member to a FHIR Patient resource.

What it does: one Patient per member with name, birth date and member ID.

Where it sits: Stage 3 of 9 (map to FHIR).

In: a `Scenario`. Out: a list of Patient dicts.

Talks to: src/models/fhir_codes.py, fhir_helpers.py. coverage.py and eob.py point at these Patients.

Table of contents
  SECTION 1: Imports
  SECTION 2: Patient builder
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from src.models.fhir_codes import SYS_ID_TYPE, SYS_MEMBER_ID, patient_id
from src.models.scenario import Scenario


# =============================================================================
# SECTION 2: Patient builder
# =============================================================================
def map_patients(s: Scenario) -> list[dict]:
    """One Patient per member. Only name, birth date and member ID are known, so only those are filled."""
    return [
        {
            "resourceType": "Patient", "id": patient_id(m.member_id), "active": True,
            "identifier": [
                {
                    "type": {"coding": [{"system": SYS_ID_TYPE, "code": "MB"}]},  # MB = member number
                    "system": SYS_MEMBER_ID, "value": m.member_id,
                }
            ],
            "name": [{"family": m.last_name, "given": [m.first_name]}],
            "birthDate": m.date_of_birth.isoformat(),
        }
        for m in s.members
    ]
