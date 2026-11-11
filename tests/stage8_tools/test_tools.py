"""Tests for Stage 8 tools: correct data, source references, and above all the member lock (safety rule 1).

Where it sits: Phase 5 tests. Offline (in-memory FHIR).

Table of contents
  SECTION 1: Imports and helpers
  SECTION 2: Tool results
  SECTION 3: Member lock
"""

# =============================================================================
# SECTION 1: Imports and helpers
# =============================================================================
import json

import pytest  # test runner

from src.stage8_tools import TOOL_SCHEMAS, InMemorySource, MemberTools


def tools_for(fhir, member_id, on_handoff=None):
    """Tools bound to one member."""
    return MemberTools(member_id, InMemorySource(fhir), on_handoff=on_handoff)


MARIA, JAMES, AISHA, PRIYA, KEVIN, SOFIA = (f"GHP-SYN-1000{n:02d}" for n in (1, 2, 3, 9, 8, 7))


# =============================================================================
# SECTION 2: Tool results
# =============================================================================
def test_maria_accumulators_show_used_and_remaining(fhir_master):
    # Maria: $1,150 of $3,000 used, $1,850 left.
    d = tools_for(fhir_master, MARIA).call("get_accumulators", {})["data"]
    assert d["deductible"] == {"yearly_amount": "$3,000.00", "used_so_far": "$1,150.00", "remaining": "$1,850.00"}


def test_james_plan_lists_both_copays(fhir_master):
    # James: $25 primary care and $50 specialist on Core HMO, and the in-network-only rule.
    d = tools_for(fhir_master, JAMES).call("get_plan_benefits", {})["data"]
    assert d["copays"] == {"primary care visit": "$25.00", "specialist visit": "$50.00"} and "In-network only" in d["network_rule"]


def test_claim_details_have_amounts_codes_and_sources(fhir_master):
    # Aisha's MRI: three numbers, the CO-45 code with its meaning, and a citable source.
    r = tools_for(fhir_master, AISHA).call("get_claim_details", {"claim_id": "CLM-1003"})
    line = r["data"]["lines"][0]
    assert (line["billed"], line["allowed"], line["plan_paid"], line["coinsurance"]) == ("$1,200.00", "$900.00", "$720.00", "$180.00")
    assert {"group": "CO", "code": "45", "label": "CO-45", "amount": "$300.00", "meaning": "Price above the agreed amount"} in line["adjustments"]
    assert r["sources"] == [{"type": "ExplanationOfBenefit", "id": "eob-CLM-1003", "date": "2026-10-20", "clinic": "Riverbend Imaging"}]


def test_list_claims_for_kevin_has_four_claims_in_date_order(fhir_master):
    # Kevin has four paid claims, oldest first.
    rows = tools_for(fhir_master, KEVIN).call("list_claims", {})["data"]["claims"]
    assert [r["claim_id"] for r in rows] == ["CLM-1009", "CLM-1010", "CLM-1011", "CLM-1012"]


def test_find_provider_reports_network_for_this_members_plan(fhir_master):
    # Sofia (Core HMO) asks about Maple Ridge: it is listed but NOT in network for her plan.
    d = tools_for(fhir_master, SOFIA).call("find_provider", {"name_or_service": "Maple Ridge"})["data"]["matches"][0]
    assert d["in_network_for_your_plan"] is False and d["you_have_claims_here"] is True and d["phone"] == "603-555-0144"


def test_find_provider_by_service_word_gives_contact_details(fhir_master):
    # Kevin asks about "scan": Riverbend Imaging with its phone, in network, and he has claims there.
    m = tools_for(fhir_master, KEVIN).call("find_provider", {"name_or_service": "scan"})["data"]["matches"]
    assert [x["name"] for x in m] == ["Riverbend Imaging"] and m[0]["in_network_for_your_plan"] and m[0]["phone"] == "603-555-0122"


def test_reference_tools(fhir_master):
    # Plain-language code and term explanations come from our own reference files.
    t = tools_for(fhir_master, MARIA)
    assert "agreed" in t.call("explain_adjustment_code", {"group": "co", "code": "45"})["data"]["code_meaning"]
    assert "pay yourself" in t.call("lookup_term", {"term": "Deductible"})["data"]["definition"]
    assert "error" in t.call("lookup_term", {"term": "unicorn"}) and "error" in t.call("explain_adjustment_code", {"group": "CO", "code": "999"})


def test_handoff_tool_uses_the_callback_and_rejects_bad_reasons(fhir_master):
    # The model supplies only reason and note; an unknown reason is refused.
    seen = []
    t = tools_for(fhir_master, MARIA, on_handoff=lambda r, n: seen.append((r, n)) or {"priority": "NORMAL", "package": {"handoff_id": "HO-1"}})
    assert t.call("handoff_to_rep", {"reason": "appeal", "note": "wants appeal"})["data"]["handoff_created"] and seen == [("appeal", "wants appeal")]
    assert "error" in t.call("handoff_to_rep", {"reason": "because", "note": "x"})


# =============================================================================
# SECTION 3: Member lock
# =============================================================================
def test_no_tool_has_a_member_parameter():
    # D7: the model can never choose whose data to read, because no tool parameter even mentions a member.
    for tool in TOOL_SCHEMAS:
        for name in tool["function"]["parameters"]["properties"]:
            assert "member" not in name.lower() and "patient" not in name.lower() and "id" != name.lower()


@pytest.mark.parametrize("foreign_claim", ["CLM-1002", "CLM-1013", "CLM-1009"])
def test_other_members_claims_are_not_found(fhir_master, foreign_claim):
    # Maria asks for claims that belong to James, Priya and Kevin: same "not found" answer as a missing claim.
    t = tools_for(fhir_master, MARIA)
    foreign, missing = t.call("get_claim_details", {"claim_id": foreign_claim}), t.call("get_claim_details", {"claim_id": "CLM-9999"})
    assert foreign == missing and "error" in foreign


def test_list_claims_only_returns_own_claims(fhir_master):
    # Priya sees exactly her one claim, nothing of her "brother" James.
    rows = tools_for(fhir_master, PRIYA).call("list_claims", {})["data"]["claims"]
    assert [r["claim_id"] for r in rows] == ["CLM-1013"]


def test_nothing_about_other_members_appears_in_any_tool_result(fhir_master, scenario):
    # Run every read tool for every member; no result mentions another member's name or ID.
    for m in scenario.members:
        t = tools_for(fhir_master, m.member_id)
        for name, args in [("get_member_profile", {}), ("get_plan_benefits", {}), ("get_accumulators", {}), ("list_claims", {}), ("find_provider", {"name_or_service": "clinic"})]:
            t.call(name, args)
        for c in m.claims:
            t.call("get_claim_details", {"claim_id": c.claim_id})
        blob = json.dumps(t.results_log)
        for other in scenario.members:
            if other.member_id != m.member_id:
                assert other.member_id not in blob and other.last_name not in blob, (m.first_name, other.first_name)


def test_tool_arguments_cannot_smuggle_a_member_id(fhir_master):
    # A model (or injected text) tries to pass a member ID argument: the call is refused, not honored.
    t = tools_for(fhir_master, MARIA)
    assert t.call("list_claims", {"member_id": "GHP-SYN-100002"}) == {"error": "wrong arguments for this tool"}
    assert t.call("get_claim_details", {"claim_id": "CLM-1001", "patient": "x"}) == {"error": "wrong arguments for this tool"}


@pytest.mark.parametrize("bad", ["CLM-1001' OR 1=1", "../Patient/GHP-SYN-100002", "eob-CLM-1002", "", None, 5])
def test_odd_claim_ids_are_not_looked_up(fhir_master, bad):
    # Only the exact CLM-dddd shape is ever turned into a lookup.
    assert "error" in tools_for(fhir_master, MARIA).call("get_claim_details", {"claim_id": bad})


def test_a_leaky_source_cannot_leak(fhir_master):
    # Defense in depth: even if the data source wrongly returned another member's EOB, the tool filters it out.
    class Leaky(InMemorySource):
        def patient_resources(self, rtype, pid):
            return self.fhir.of_type(rtype)  # returns EVERYONE's resources
    rows = MemberTools(MARIA, Leaky(fhir_master)).call("list_claims", {})["data"]["claims"]
    assert [r["claim_id"] for r in rows] == ["CLM-1001"]


def test_write_off_total_is_precomputed_so_the_model_never_adds(fhir_master):
    # Found in a live run: the model added $50 + $30 itself to say "$80", which the guard correctly blocked. Maria's two lines write off $80 in total.
    t = tools_for(fhir_master, MARIA)
    assert t.call("list_claims", {})["data"]["claims"][0]["clinic_write_off"] == "$80.00"
    assert t.call("get_claim_details", {"claim_id": "CLM-1001"})["data"]["totals"]["clinic_write_off"] == "$80.00"


def test_claim_lines_say_what_kind_of_service_they_were(fhir_master):
    # James's $50 copay makes sense once the tool says the visit was a specialist visit.
    line = tools_for(fhir_master, JAMES).call("get_claim_details", {"claim_id": "CLM-1002"})["data"]["lines"][0]
    assert line["service_type"] == "specialist visit" and line["copay"] == "$50.00"


def test_accumulators_explain_they_include_earlier_claims(fhir_master):
    # Found in a live run: Maria's $1,150 used was more than her one listed claim and the model called it an unexplained gap.
    assert "earlier claims" in tools_for(fhir_master, MARIA).call("get_accumulators", {})["data"]["note"]
