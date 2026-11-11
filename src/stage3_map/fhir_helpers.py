"""Tiny builders for common FHIR pieces (references, money, codings) used by every mapper module.

What it does: keeps the mapper modules short and consistent.

Where it sits: Stage 3 of 9 (map to FHIR), helper layer.

In: plain values. Out: small dicts in FHIR JSON shape.

Talks to: every other module in src/stage3_map/.

Table of contents
  SECTION 1: Imports
  SECTION 2: Helpers
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from decimal import Decimal


# =============================================================================
# SECTION 2: Helpers
# =============================================================================
def ref(resource_type: str, resource_id: str, display: str | None = None) -> dict:
    """A FHIR Reference: a pointer to another resource. Example: ref("Patient", "p1") -> {"reference": "Patient/p1"}."""
    out = {"reference": f"{resource_type}/{resource_id}"}
    if display:
        out["display"] = display
    return out


def money(value: Decimal) -> dict:
    """A FHIR Money value in US dollars. The number is written as a JSON number (float of a 2-decimal Decimal is exact enough for cents)."""
    return {"value": float(value), "currency": "USD"}


def coding(system: str, code: str, display: str | None = None) -> dict:
    """One coded value: {system, code, optional display}."""
    out = {"system": system, "code": code}
    if display:
        out["display"] = display
    return out


def concept(system: str, code: str, text: str | None = None) -> dict:
    """A CodeableConcept with one coding and optional human text."""
    out = {"coding": [coding(system, code)]}
    if text:
        out["text"] = text
    return out


def phone(number: str) -> dict:
    """A phone ContactPoint. Example: phone("603-555-0111") -> {"system": "phone", "value": "603-555-0111", "use": "work"}."""
    return {"system": "phone", "value": number, "use": "work"}
