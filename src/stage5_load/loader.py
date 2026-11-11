"""Stage 5 loader: writes the FHIR set to HAPI, reads it back, and proves the copy is identical.

What it does: (1) sends everything in one transaction using PUT with fixed IDs,
(2) reads every resource back, (3) checks the server holds exactly what we sent,
(4) lets Stage 4 reconcile the server's copy against the X12.

Where it sits: Stage 5 of 9 (load).

In: a `FhirSet` and a `HapiClient`. Out: a `FhirSet` read back from the server.

Rerunnable: PUT with a fixed ID replaces the resource if it exists, so running
twice leaves the same resources, not duplicates.

Talks to: client.py, src/models/fhir_set.py, src/stage4_reconcile (called by build.py).

Table of contents
  SECTION 1: Imports
  SECTION 2: Loading
  SECTION 3: Reading back and comparing
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from src.models.fhir_set import FhirSet
from src.stage5_load.client import FhirServerError, HapiClient


# =============================================================================
# SECTION 2: Loading
# =============================================================================
def load_fhir(client: HapiClient, fhir: FhirSet) -> int:
    """Send every resource to the server in one transaction. Returns how many entries succeeded.

    Raises FhirServerError if any entry did not return a 200 or 201 status.
    """
    result = client.post_transaction(fhir.resources)
    entries = result.get("entry", [])
    bad = [e["response"]["status"] for e in entries if not e["response"]["status"].startswith(("200", "201"))]
    if bad or len(entries) != len(fhir.resources):
        raise FhirServerError(f"transaction answered {len(entries)} entries for {len(fhir.resources)} resources; bad statuses: {bad}")
    return len(entries)


# =============================================================================
# SECTION 3: Reading back and comparing
# =============================================================================
def read_back(client: HapiClient, resource_types: list[str]) -> FhirSet:
    """Read every resource of the given types from the server (all pages)."""
    found: list[dict] = []
    for rtype in resource_types:
        found += client.search(rtype)
    return FhirSet(resources=found)


def compare_sets(sent: FhirSet, got: FhirSet) -> list[str]:
    """Return problems if the server's resources differ from what we sent (empty list = identical).

    Compares the set of (type, id) pairs and each resource's content after
    removing the `meta` block, which the server adds (version number, timestamp).
    """
    problems: list[str] = []
    sent_by = {(r["resourceType"], r["id"]): r for r in sent.resources}
    got_by = {(r["resourceType"], r["id"]): r for r in got.resources}
    for key in sorted(sent_by.keys() - got_by.keys()):
        problems.append(f"missing on server: {key[0]}/{key[1]}")
    for key in sorted(got_by.keys() - sent_by.keys()):
        problems.append(f"extra on server (not in this build): {key[0]}/{key[1]}")
    for key in sorted(sent_by.keys() & got_by.keys()):
        server_copy = {k: v for k, v in got_by[key].items() if k != "meta"}
        if _normalize(server_copy) != _normalize(sent_by[key]):
            problems.append(f"content differs: {key[0]}/{key[1]}")
    return problems


def _normalize(node):
    """Make numbers comparable: the server may return 320.0 as 320. Floats that are whole become ints."""
    if isinstance(node, dict):
        return {k: _normalize(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_normalize(v) for v in node]
    if isinstance(node, float) and node == int(node):
        return int(node)
    return node
