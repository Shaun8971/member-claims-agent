"""A small, read-and-write HTTP client for the payer HAPI FHIR server (and nothing else).

What it does: sends a transaction bundle, searches, reads, and pages through
results on the dedicated `hapi-payer` server.

Where it sits: Stage 5 of 9 (loader). Stage 8 (agent tools) also uses its
read methods through the `FhirSource` adapter.

In: the server URL from config.yaml. Out: FHIR JSON dicts.

Safety: the client REFUSES any URL other than http://localhost:8081 (or the
127.0.0.1 equivalent). Port 8080 belongs to another project's server and must
never be touched (CLAUDE.md safety stop 2 and 3).

Talks to: config.yaml (via src/config.py), the HAPI server, loader.py.

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: URL safety guard
  SECTION 3: HapiClient
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
from urllib.parse import urlparse

import requests  # HTTP client library

from src.config import load_config

# The only host and port this project may talk to for FHIR. Changing these would break safety stop 2.
ALLOWED_HOSTS = {"localhost", "127.0.0.1"}
ALLOWED_PORT = 8081

# Number of resources to ask for per page when searching. HAPI may return fewer; we follow "next" links.
PAGE_SIZE = 100


class FhirServerError(RuntimeError):
    """Raised when the server answers with an error or something unexpected."""


# =============================================================================
# SECTION 2: URL safety guard
# =============================================================================
def check_allowed_url(base_url: str) -> str:
    """Return the URL without a trailing slash, or raise if it is not the payer HAPI server.

    Example: "http://localhost:8081/fhir/" -> "http://localhost:8081/fhir";
             "http://localhost:8080/fhir" -> ValueError (that is another project's server).
    """
    parsed = urlparse(base_url)
    if parsed.scheme != "http" or parsed.hostname not in ALLOWED_HOSTS or parsed.port != ALLOWED_PORT:
        raise ValueError(f"refusing FHIR URL {base_url!r}: only http://localhost:{ALLOWED_PORT} is allowed")
    return base_url.rstrip("/")


# =============================================================================
# SECTION 3: HapiClient
# =============================================================================
class HapiClient:
    """Talks to the payer HAPI server. Pass `session` in tests to avoid real network use."""

    def __init__(self, base_url: str | None = None, session: requests.Session | None = None, timeout: int | None = None):
        cfg = load_config()["fhir"]
        self.base_url = check_allowed_url(base_url or cfg["base_url"])
        self.timeout = timeout or cfg["timeout_seconds"]  # seconds to wait per request
        self.session = session or requests.Session()

    def _get(self, url: str, params: dict | None = None) -> dict:
        resp = self.session.get(url, params=params, headers={"Accept": "application/fhir+json"}, timeout=self.timeout)
        if resp.status_code >= 400:
            raise FhirServerError(f"GET {url} returned {resp.status_code}")
        return resp.json()

    def fhir_version(self) -> str:
        """The server's FHIR version from /metadata (expected "4.0.1")."""
        return self._get(f"{self.base_url}/metadata", {"_summary": "true"})["fhirVersion"]

    def post_transaction(self, resources: list[dict]) -> dict:
        """Send all resources in one transaction bundle using PUT with fixed IDs (so reruns update, not duplicate)."""
        bundle = {
            "resourceType": "Bundle", "type": "transaction",
            "entry": [
                {"resource": r, "request": {"method": "PUT", "url": f"{r['resourceType']}/{r['id']}"}}
                for r in resources
            ],
        }
        resp = self.session.post(self.base_url, json=bundle, headers={"Content-Type": "application/fhir+json"}, timeout=self.timeout)
        if resp.status_code >= 400:
            raise FhirServerError(f"transaction failed with {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    def read(self, resource_type: str, resource_id: str) -> dict | None:
        """Read one resource, or None if it does not exist."""
        resp = self.session.get(f"{self.base_url}/{resource_type}/{resource_id}", headers={"Accept": "application/fhir+json"}, timeout=self.timeout)
        if resp.status_code == 404:
            return None
        if resp.status_code >= 400:
            raise FhirServerError(f"read {resource_type}/{resource_id} returned {resp.status_code}")
        return resp.json()

    def search(self, resource_type: str, **params: str) -> list[dict]:
        """Search and return every matching resource, following paging links. Example: search("Coverage", beneficiary="Patient/x")."""
        page = self._get(f"{self.base_url}/{resource_type}", {"_count": PAGE_SIZE, **params})
        out = [e["resource"] for e in page.get("entry", [])]
        while next_url := next((l["url"] for l in page.get("link", []) if l["relation"] == "next"), None):
            check_allowed_url(next_url.split("/fhir")[0] + "/fhir")  # the server's own paging link must stay on our server
            page = self._get(next_url)
            out += [e["resource"] for e in page.get("entry", [])]
        return out
