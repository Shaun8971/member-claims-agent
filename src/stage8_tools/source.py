"""Where the tools read FHIR data from: the real HAPI server, or an in-memory copy for tests.

What it does: gives the tools one small, read-only interface so the same tool
code runs against HAPI in the app and against a `FhirSet` in unit tests.

Where it sits: Stage 8 of 9 (tools), the data access layer.

In: a HapiClient or a FhirSet. Out: FHIR resource dicts.

Member lock note: `patient_resources` always asks for ONE patient. The tools
then re-check every resource's patient reference themselves, so even a source
bug could not leak another member's record (defense in depth).

Talks to: src/stage5_load/client.py (HAPI), src/models/fhir_set.py (tests).

Table of contents
  SECTION 1: Imports
  SECTION 2: Sources
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from typing import Protocol

from src.models.fhir_set import FhirSet
from src.stage5_load.client import HapiClient


# =============================================================================
# SECTION 2: Sources
# =============================================================================
class FhirSource(Protocol):
    """The read-only interface the tools need."""

    def read(self, resource_type: str, resource_id: str) -> dict | None: ...

    def patient_resources(self, resource_type: str, patient_id: str) -> list[dict]: ...

    def all_of_type(self, resource_type: str) -> list[dict]: ...


def _patient_ref(resource: dict) -> str | None:
    """The patient a resource belongs to (EOB and CER use `patient`, Coverage uses `beneficiary`)."""
    return (resource.get("patient") or resource.get("beneficiary") or {}).get("reference")


class InMemorySource:
    """Serves resources from a FhirSet (used by tests)."""

    def __init__(self, fhir: FhirSet):
        self.fhir = fhir

    def read(self, resource_type: str, resource_id: str) -> dict | None:
        return self.fhir.get(resource_type, resource_id)

    def patient_resources(self, resource_type: str, patient_id: str) -> list[dict]:
        return [r for r in self.fhir.of_type(resource_type) if _patient_ref(r) == f"Patient/{patient_id}"]

    def all_of_type(self, resource_type: str) -> list[dict]:
        return self.fhir.of_type(resource_type)


class HapiSource:
    """Serves resources from the payer HAPI server."""

    def __init__(self, client: HapiClient | None = None):
        self.client = client or HapiClient()

    def read(self, resource_type: str, resource_id: str) -> dict | None:
        return self.client.read(resource_type, resource_id)

    def patient_resources(self, resource_type: str, patient_id: str) -> list[dict]:
        return self.client.search(resource_type, patient=f"Patient/{patient_id}")

    def all_of_type(self, resource_type: str) -> list[dict]:
        return self.client.search(resource_type)
