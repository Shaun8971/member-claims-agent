"""Live test: the tools give the same answers from the real HAPI server as from the in-memory copy.

Where it sits: Phase 5 tests. Needs hapi-payer running with data loaded (python -m src.build); skips itself otherwise.

Table of contents
  SECTION 1: Imports
  SECTION 2: Test
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
import pytest  # test runner

from src.stage5_load import HapiClient
from src.stage8_tools import HapiSource, InMemorySource, MemberTools


def _loaded() -> bool:
    try:
        return HapiClient().read("Patient", "GHP-SYN-100001") is not None
    except Exception:
        return False


# =============================================================================
# SECTION 2: Test
# =============================================================================
@pytest.mark.integration
@pytest.mark.skipif(not _loaded(), reason="hapi-payer is not running or has no data (run python -m src.build)")
def test_tools_over_hapi_match_in_memory_and_keep_the_lock(fhir_master):
    # Every read tool returns identical data over HTTP and in memory, and the lock holds on the real server too.
    live, local = MemberTools("GHP-SYN-100008", HapiSource()), MemberTools("GHP-SYN-100008", InMemorySource(fhir_master))
    for name, args in [("get_member_profile", {}), ("get_plan_benefits", {}), ("get_accumulators", {}), ("list_claims", {}),
                       ("get_claim_details", {"claim_id": "CLM-1010"}), ("find_provider", {"name_or_service": "lab"})]:
        assert live.call(name, args) == local.call(name, args), name
    assert live.call("get_claim_details", {"claim_id": "CLM-1013"}) == {"error": "No claim with that ID was found on your account."}
