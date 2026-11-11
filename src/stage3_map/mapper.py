"""Stage 3 entry point: turns scenario data plus parsed X12 into a complete set of FHIR resources.

What it does: calls every resource module and returns one `FhirSet`. It also
checks that every reference points at a resource that exists.

Where it sits: Stage 3 of 9 (map to FHIR).

In: a `Scenario` (directory and members), parsed 835 remittances, parsed 271 results.
Out: a `FhirSet` of Patient, Coverage, InsurancePlan, Organization, Location,
OrganizationAffiliation, ExplanationOfBenefit and CoverageEligibilityResponse.

Talks to: every module in src/stage3_map/, src/models/fhir_set.py.

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: map_to_fhir
  SECTION 3: Reference check
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
from src.models.fhir_set import FhirSet
from src.models.scenario import Scenario
from src.models.x12 import X12Eligibility, X12Remittance
from src.stage3_map.affiliation import map_affiliations
from src.stage3_map.coverage import map_coverages
from src.stage3_map.eligibility import map_eligibility
from src.stage3_map.eob import map_eobs
from src.stage3_map.insurance_plan import map_insurance_plans
from src.stage3_map.location import map_locations
from src.stage3_map.organization import map_organizations
from src.stage3_map.patient import map_patients
from src.stage3_map.validate import validate_resources

# Date stamped on every CoverageEligibilityResponse (matches the 271 file date). Fixed so reruns are identical.
ELIGIBILITY_CREATED = "2026-11-01"


# =============================================================================
# SECTION 2: map_to_fhir
# =============================================================================
def map_to_fhir(s: Scenario, remittances: list[X12Remittance], eligibilities: list[X12Eligibility]) -> FhirSet:
    """Build every FHIR resource and validate them. Raises ValueError listing all problems."""
    fhir = FhirSet(
        resources=[
            *map_organizations(s), *map_locations(s), *map_affiliations(s), *map_insurance_plans(s),
            *map_patients(s), *map_coverages(s),
            *map_eobs(s, remittances), *map_eligibility(eligibilities, ELIGIBILITY_CREATED),
        ]
    )
    problems = validate_resources(fhir) + dangling_references(fhir)
    if problems:
        raise ValueError("FHIR mapping problems:\n  " + "\n  ".join(problems))
    return fhir


# =============================================================================
# SECTION 3: Reference check
# =============================================================================
def dangling_references(fhir: FhirSet) -> list[str]:
    """Find every {"reference": "Type/id"} that points at a resource we did not create."""
    known = {f"{r['resourceType']}/{r['id']}" for r in fhir.resources}
    problems = []

    def walk(node, owner: str) -> None:
        if isinstance(node, dict):
            target = node.get("reference")
            if isinstance(target, str) and target not in known:
                problems.append(f"{owner} points at missing {target}")
            for value in node.values():
                walk(value, owner)
        elif isinstance(node, list):
            for value in node:
                walk(value, owner)

    for r in fhir.resources:
        walk(r, f"{r['resourceType']}/{r['id']}")
    return problems
