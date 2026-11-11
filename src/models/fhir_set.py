"""A plain container for a set of FHIR resources (as JSON-style dicts) passed between stages.

What it does: carries the output of Stage 3 (map) to Stage 4 (reconcile) and
Stage 5 (load), and also what Stage 5 reads back from the server.

Where it sits: shared by Stages 3, 4, 5 and 8.

In: a list of resource dicts. Out: lookups by type and ID.

Talks to: stage3_map (creates it), stage4_reconcile and stage5_load (consume it).

Table of contents
  SECTION 1: Imports
  SECTION 2: FhirSet
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from pydantic import BaseModel


# =============================================================================
# SECTION 2: FhirSet
# =============================================================================
class FhirSet(BaseModel):
    """A list of FHIR resources, each a dict such as {"resourceType": "Patient", "id": "...", ...}."""

    resources: list[dict]

    def of_type(self, resource_type: str) -> list[dict]:
        """All resources of one type, in the order they were added. Example: fhir.of_type("Patient")."""
        return [r for r in self.resources if r["resourceType"] == resource_type]

    def get(self, resource_type: str, resource_id: str) -> dict | None:
        """One resource by type and ID, or None."""
        return next((r for r in self.resources if r["resourceType"] == resource_type and r["id"] == resource_id), None)
