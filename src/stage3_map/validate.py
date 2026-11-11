"""Structural validation of FHIR resources using the fhir.resources library.

What it does: loads each resource dict into the matching FHIR data class, which
refuses unknown fields, wrong types, missing required fields and bad codes
formats. This catches mapping mistakes before anything reaches the server.

Where it sits: Stage 3 of 9 (map to FHIR), the last step. Note: the library
models FHIR R4B (4.3.0), a close sibling of R4 (4.0.1, our server). For the
resources we use the two are the same shape; logged in docs/decisions.md.

In: a `FhirSet`. Out: nothing on success, a list of problems otherwise.

Talks to: src/models/fhir_set.py.

Table of contents
  SECTION 1: Imports
  SECTION 2: validate_resources
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
import importlib  # lets us pick the right fhir.resources class by resource name

from src.models.fhir_set import FhirSet


# =============================================================================
# SECTION 2: validate_resources
# =============================================================================
def validate_resources(fhir: FhirSet) -> list[str]:
    """Return a list of structural problems (empty list = every resource is valid).

    Example problem: "ExplanationOfBenefit/eob-CLM-1001: item.0.sequence: ..."
    """
    problems: list[str] = []
    for resource in fhir.resources:
        rtype = resource["resourceType"]
        module = importlib.import_module(f"fhir.resources.R4B.{rtype.lower()}")  # e.g. R4B.patient
        try:
            getattr(module, rtype).model_validate(resource)
        except Exception as exc:  # pydantic ValidationError; keep first lines of the message
            first = str(exc).strip().splitlines()[:3]
            problems.append(f"{rtype}/{resource.get('id')}: {' | '.join(first)}")
    problems += [f"{r['resourceType']}/{r['id']}: contains an empty list or object (FHIR forbids it; servers drop it)" for r in fhir.resources if _has_empty(r)]
    ids = [(r["resourceType"], r["id"]) for r in fhir.resources]
    problems += [f"duplicate resource {t}/{i}" for t, i in {x for x in ids if ids.count(x) > 1}]
    return problems


def _has_empty(node) -> bool:
    """True if any list or dict inside the resource is empty. FHIR JSON never allows [] or {}."""
    if isinstance(node, dict):
        return not node or any(_has_empty(v) for v in node.values())
    if isinstance(node, list):
        return not node or any(_has_empty(v) for v in node)
    return False
