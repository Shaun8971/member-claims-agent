"""Builds the tester summary panel data from FHIR (no Streamlit, so it can be tested).

What it does: for one member, gathers their plan and costs, deductible and
out-of-pocket progress, and every claim with clinic, date, billed, paid, what
the member owes, status and codes, plus the tester-only label and hint.

Where it sits: Phase 7 demo. The panel is for the TESTER, shown beside the chat
and never inside it. The label and hint come from members.yaml and are NEVER
sent to the LLM (D13).

In: a FHIR source, a member ID, and the scenario (for the tester fields only).
Out: a plain dict the UI renders.

Talks to: src/stage8_tools (it reads FHIR through the same tool code the agent
uses, but calls the methods directly so panel reads do not appear in the
agent's logs or grounding data), src/models/scenario.py.

Table of contents
  SECTION 1: Imports
  SECTION 2: Member list and panel
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from src.models.scenario import Scenario
from src.stage8_tools import MemberTools
from src.stage8_tools.source import FhirSource


# =============================================================================
# SECTION 2: Member list and panel
# =============================================================================
def list_members(source: FhirSource) -> list[dict]:
    """All members for the sidebar: id, first and last name, and plan name, read from FHIR, sorted by ID."""
    coverage_by_patient = {c["beneficiary"]["reference"].split("/")[-1]: c["class"][0]["name"] for c in source.all_of_type("Coverage")}
    members = [
        {"member_id": p["id"], "first_name": p["name"][0]["given"][0], "last_name": p["name"][0]["family"], "plan": coverage_by_patient.get(p["id"], "no coverage found")}
        for p in source.all_of_type("Patient")
    ]
    return sorted(members, key=lambda m: m["member_id"])


def build_panel(source: FhirSource, member_id: str, scenario: Scenario) -> dict:
    """Everything the tester panel shows for one member."""
    tools = MemberTools(member_id, source)
    claims = []
    for row in tools.list_claims()["data"]["claims"]:
        detail = tools.get_claim_details(row["claim_id"])["data"]
        codes = sorted({a["label"] for line in detail["lines"] for a in line["adjustments"]})
        claims.append({**row, "codes": ", ".join(codes)})
    tester = next(m for m in scenario.members if m.member_id == member_id)
    return {
        "plan": tools.get_plan_benefits()["data"],
        "progress": tools.get_accumulators()["data"],
        "claims": claims,
        "scenario_label": tester.scenario_label,  # tester only, never sent to the LLM
        "tester_hint": tester.tester_hint,  # tester only, never sent to the LLM
    }
