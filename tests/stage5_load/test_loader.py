"""Tests for Stage 5 (loader): URL safety, bundle shape, error handling, and a live round trip.

Where it sits: Phase 4 tests (mirrors src/stage5_load/). Most are offline with a
fake HTTP session; one "integration" test talks to the real hapi-payer server
and is skipped automatically if it is not running.

Table of contents
  SECTION 1: Imports and fakes
  SECTION 2: Offline tests
  SECTION 3: Live server test
"""

# =============================================================================
# SECTION 1: Imports and fakes
# =============================================================================
import pytest  # test runner; `mark.integration` tags tests that need the real server

from src.models.fhir_set import FhirSet
from src.stage4_reconcile import reconcile
from src.stage5_load import FhirServerError, HapiClient, compare_sets, load_fhir, read_back
from src.stage5_load.client import check_allowed_url


class FakeResponse:
    """Just enough of requests.Response for the client."""

    def __init__(self, payload, status=200):
        self._payload, self.status_code, self.text = payload, status, str(payload)

    def json(self):
        return self._payload


class FakeSession:
    """Records requests and answers like a tiny server. `entry_status` controls the transaction answer."""

    def __init__(self, entry_status="200 OK"):
        self.posted, self.entry_status = [], entry_status

    def post(self, url, json=None, **kw):
        self.posted.append((url, json))
        return FakeResponse({"entry": [{"response": {"status": self.entry_status}} for _ in json["entry"]]})

    def get(self, url, params=None, **kw):
        return FakeResponse({"entry": [{"resource": {"resourceType": "Patient", "id": "p1"}}]})


# =============================================================================
# SECTION 2: Offline tests
# =============================================================================
@pytest.mark.parametrize("url", [
    "http://localhost:8080/fhir",   # the discharge agent's server: must never be touched
    "http://example.com:8081/fhir", # an outside host
    "https://localhost:8081/fhir",  # wrong scheme
])
def test_client_refuses_other_servers(url):
    # Safety stop 2 and 3: the client may only talk to the payer server on port 8081.
    with pytest.raises(ValueError, match="refusing FHIR URL"):
        check_allowed_url(url)


def test_client_accepts_the_payer_server():
    # The configured URL is accepted and a trailing slash is removed.
    assert check_allowed_url("http://localhost:8081/fhir/") == "http://localhost:8081/fhir"
    assert check_allowed_url("http://127.0.0.1:8081/fhir") == "http://127.0.0.1:8081/fhir"


def test_bundle_uses_put_with_fixed_ids(fhir_master):
    # Rerunnable load: every entry is a PUT to Type/id, never a POST that would create duplicates.
    session = FakeSession()
    load_fhir(HapiClient(session=session), fhir_master)
    url, bundle = session.posted[0]
    assert bundle["type"] == "transaction" and len(bundle["entry"]) == 60
    assert all(e["request"]["method"] == "PUT" and e["request"]["url"] == f"{e['resource']['resourceType']}/{e['resource']['id']}" for e in bundle["entry"])


def test_failed_entry_raises(fhir_master):
    # The server accepts the bundle but rejects one entry: the load must not count as success.
    with pytest.raises(FhirServerError):
        load_fhir(HapiClient(session=FakeSession("400 Bad Request")), fhir_master)


def test_compare_detects_missing_extra_and_changed(fhir_master, fhir):
    # Three kinds of drift between what we sent and what the server holds.
    got = FhirSet(resources=[r for r in fhir.resources if r["id"] != "eob-CLM-1001"])
    got.get("Patient", "GHP-SYN-100001")["name"][0]["family"] = "Changed"
    got.resources.append({"resourceType": "Patient", "id": "stranger"})
    text = " ".join(compare_sets(fhir_master, got))
    assert "missing on server: ExplanationOfBenefit/eob-CLM-1001" in text
    assert "content differs: Patient/GHP-SYN-100001" in text and "extra on server" in text


def test_compare_ignores_meta_and_whole_number_floats(fhir_master, fhir):
    # The server adds `meta` and may return 320.0 as 320; neither counts as a difference.
    for r in fhir.resources:
        r["meta"] = {"versionId": "1"}
    assert compare_sets(fhir_master, fhir) == []


def test_read_back_collects_resources():
    # read_back asks for each resource type and gathers the results.
    got = read_back(HapiClient(session=FakeSession()), ["Patient"])
    assert [r["id"] for r in got.resources] == ["p1"]


# =============================================================================
# SECTION 3: Live server test
# =============================================================================
def _server_up() -> bool:
    try:
        return HapiClient().fhir_version() == "4.0.1"
    except Exception:
        return False


@pytest.mark.integration
@pytest.mark.skipif(not _server_up(), reason="hapi-payer is not running on localhost:8081")
def test_live_round_trip_is_identical_and_rerunnable(parsed, fhir_master):
    # Load twice into the real server: same resources both times, read back identical, and reconciles.
    client = HapiClient()
    types = sorted({r["resourceType"] for r in fhir_master.resources})
    load_fhir(client, fhir_master)
    load_fhir(client, fhir_master)  # second run must update, not duplicate
    back = read_back(client, types)
    assert len(back.resources) == len(fhir_master.resources)
    assert compare_sets(fhir_master, back) == []
    assert reconcile(*parsed, back, "HAPI server copy").ok
