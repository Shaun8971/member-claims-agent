"""The agent's tools, all bound to ONE locked member.

What it does: implements the nine tools. Each reads the locked member's data
from FHIR (HAPI or in-memory), formats money as dollars, and returns plain
dicts that include source references so answers can cite them.

Where it sits: Stage 8 of 9 (tools). Called by the agent loop (Stage 7).

Member lock (D7, safety rule 1): the member ID is set once when `MemberTools`
is created, by code, from the member the tester picked. No tool takes a member
ID. Every claim lookup checks that the claim's patient is the locked member,
and answers a foreign or unknown claim with the same "not found" message so it
reveals nothing. Directory data (clinics, plan networks) is not personal and is
shared.

In: tool name and arguments from the LLM. Out: a dict (`data` plus `sources`, or `error`).

Talks to: source.py (FHIR reads), schemas.py, src/models/reference.py (code and
glossary text), src/models/fhir_codes.py (IDs), src/observability/events.py.

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: Formatting helpers
  SECTION 3: MemberTools: read tools
  SECTION 4: MemberTools: claim, reference and directory tools
  SECTION 5: MemberTools: handoff and dispatch
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
import re
from decimal import Decimal
from typing import Callable

from src.models.fhir_codes import (
    ADJ_BENEFIT, ADJ_COINSURANCE, ADJ_COPAY, ADJ_DEDUCTIBLE, ADJ_ELIGIBLE, ADJ_MEMBER_LIABILITY, ADJ_SUBMITTED,
    coverage_id, insurance_plan_id, network_id, patient_id,
)
from src.models.handoff import ALL_REASONS
from src.models.reference import AdjustmentReference, Glossary, load_adjustment_reference, load_glossary
from src.observability.events import log_event
from src.stage8_tools.source import FhirSource

CLAIM_ID = re.compile(r"^CLM-\d{4}$")  # only this shape is ever looked up, so odd input cannot become a query

# Same wording for "no such claim" and "not your claim", so the answer reveals nothing about other members.
NOT_FOUND = "No claim with that ID was found on your account."

# Plain labels for service categories (our own codes) shown to members.
CATEGORY_LABEL = {
    "primary_care": "primary care visit", "specialist": "specialist visit", "imaging": "imaging (MRI, X-ray)",
    "lab": "lab work", "procedure": "procedure",
}

# Words a member might use, mapped to the directory text they should match.
SERVICE_WORDS = {
    "doctor": "primary care", "physician": "primary care", "pcp": "primary care", "scan": "mri", "xray": "x-ray",
    "imaging": "mri", "blood": "lab", "labs": "lab", "specialty": "specialist",
}


# =============================================================================
# SECTION 2: Formatting helpers
# =============================================================================
def usd(value) -> str:
    """Dollars with a sign and thousands separators. Example: 1150 -> "$1,150.00"."""
    return f"${Decimal(str(value)):,.2f}"


def _money_value(m: dict | None) -> Decimal:
    """FHIR Money dict to Decimal (zero if missing)."""
    return Decimal(str(m["value"])) if m else Decimal("0")


def _typed(entries: list[dict]) -> dict[str, Decimal]:
    """Typed amounts on an EOB item or total, by category code (submitted, eligible, benefit, deductible, ...)."""
    return {
        e["category"]["coding"][0]["code"]: _money_value(e["amount"])
        for e in entries if "reason" not in e
    }


def _write_off(items: list[dict]) -> Decimal:
    """Total of the clinic's CO-45 write-offs across items (billed minus allowed on a covered claim). Computed here so the model never adds."""
    total = Decimal("0")
    for item in items:
        for e in item["adjudication"]:
            if "reason" in e and e["category"]["coding"][0]["code"] == "CO" and e["reason"]["coding"][0]["code"] == "45":
                total += _money_value(e["amount"])
    return total


def _source(resource: dict, **extra) -> dict:
    """A source reference the agent can cite: resource type and ID, plus date and clinic when known."""
    return {"type": resource["resourceType"], "id": resource["id"], **extra}


# =============================================================================
# SECTION 3: MemberTools: read tools
# =============================================================================
class MemberTools:
    """All tools for one locked member. Create one per conversation."""

    def __init__(
        self, member_id: str, source: FhirSource,
        on_handoff: Callable[[str, str], dict] | None = None,
        reference: AdjustmentReference | None = None, glossary: Glossary | None = None,
    ):
        self._member_id = member_id  # the lock: set here by code and never taken from the model
        self._patient = patient_id(member_id)
        self.source = source
        self.on_handoff = on_handoff
        self.reference = reference or load_adjustment_reference()
        self.glossary = glossary or load_glossary()
        self.claims_seen: set[str] = set()  # claim IDs shown to the model; goes into handoff packages
        self.results_log: list[dict] = []  # every tool result, kept for the output guard's grounding check
        self._orgs: dict[str, dict] | None = None

    # ---- shared lookups ----------------------------------------------------
    def _own(self, resource_type: str) -> list[dict]:
        """This member's resources of a type, re-checked so nothing from another member can pass."""
        mine = f"Patient/{self._patient}"
        found = self.source.patient_resources(resource_type, self._patient)
        return [r for r in found if (r.get("patient") or r.get("beneficiary") or {}).get("reference") == mine]

    def _org_name(self, reference: str) -> str:
        """Name of an Organization from a reference like "Organization/org-hanover"."""
        if self._orgs is None:
            self._orgs = {o["id"]: o for o in self.source.all_of_type("Organization")}
        org = self._orgs.get(reference.split("/")[-1])
        return org["name"] if org else "a clinic"

    def _plan_id(self) -> str:
        """The member's plan ID (for example "core_hmo"), read from their Coverage."""
        cov = self.source.read("Coverage", coverage_id(self._member_id))
        if not cov or cov["beneficiary"]["reference"] != f"Patient/{self._patient}":
            raise LookupError("coverage not found")
        return cov["class"][0]["value"]

    def claim_overview(self) -> list[dict]:
        """Internal helper for the handoff builder (NOT shown to the model): each own claim's ID, status and reason codes."""
        out = []
        for eob in self._own("ExplanationOfBenefit"):
            cid = next(i["value"] for i in eob["identifier"] if i["system"].endswith("/claim-id"))
            codes = {e["reason"]["coding"][0]["code"] for it in eob["item"] for e in it["adjudication"] if "reason" in e}
            out.append({"claim_id": cid, "status": eob["disposition"], "carcs": sorted(codes)})
        return out

    # ---- the tools ---------------------------------------------------------
    def get_member_profile(self) -> dict:
        patient = self.source.read("Patient", self._patient)
        cov = self.source.read("Coverage", coverage_id(self._member_id))
        return {
            "data": {
                "first_name": patient["name"][0]["given"][0], "last_name": patient["name"][0]["family"],
                "plan_name": cov["class"][0]["name"], "coverage_status": cov["status"],
                "coverage_starts": cov["period"]["start"], "coverage_ends": cov["period"]["end"],
            },
            "sources": [_source(patient), _source(cov)],
        }

    def get_plan_benefits(self) -> dict:
        plan = self.source.read("InsurancePlan", insurance_plan_id(self._plan_id()))
        body = plan["plan"][0]
        general = {g["type"]["coding"][0]["code"]: g["cost"]["value"] for g in body["generalCost"]}
        copays, deductible_for, coins_for, rate = {}, [], [], None
        for spec in body["specificCost"]:
            cat = spec["category"]["coding"][0]["code"]
            for cost in spec["benefit"][0]["cost"]:
                kind, value = cost["type"]["coding"][0]["code"], cost["value"]["value"]
                if kind == "copay":
                    copays[CATEGORY_LABEL[cat]] = usd(value)
                elif kind == "deductible":
                    deductible_for.append(CATEGORY_LABEL[cat])
                elif kind == "coinsurance":
                    coins_for.append(CATEGORY_LABEL[cat])
                    rate = f"{Decimal(str(value)).normalize():f}%"
        return {
            "data": {
                "plan_name": plan["name"], "network_rule": plan["type"][0]["text"],
                "deductible": usd(general["deductible"]), "out_of_pocket_max": usd(general["out-of-pocket-max"]),
                "copays": copays or "none on this plan",
                "coinsurance": f"{rate} of the allowed amount after the deductible is met" if rate else "none",
                "coinsurance_applies_to": coins_for, "deductible_applies_to": deductible_for,
            },
            "sources": [_source(plan)],
        }

    def get_accumulators(self) -> dict:
        cers = self._own("CoverageEligibilityResponse")
        if not cers:
            return {"error": "No benefit totals were found for this member."}
        cer = cers[0]
        out = {}
        for b in cer["insurance"][0]["item"][0]["benefit"]:
            name = b["type"]["coding"][0]["code"]
            allowed, used = _money_value(b["allowedMoney"]), _money_value(b["usedMoney"])
            out["deductible" if name == "deductible" else "out_of_pocket"] = {
                "yearly_amount": usd(allowed), "used_so_far": usd(used), "remaining": usd(allowed - used),
            }
        return {"data": {**out, "as_of": cer["created"], "note": "These totals cover the whole plan year so far, including earlier claims that may not appear in the claim list."}, "sources": [_source(cer, date=cer["created"])]}

    def list_claims(self) -> dict:
        rows, sources = [], []
        for eob in sorted(self._own("ExplanationOfBenefit"), key=lambda e: e["billablePeriod"]["start"]):
            cid = next(i["value"] for i in eob["identifier"] if i["system"].endswith("/claim-id"))
            totals, clinic = _typed(eob["total"]), self._org_name(eob["provider"]["reference"])
            rows.append({
                "claim_id": cid, "service_date": eob["billablePeriod"]["start"], "clinic": clinic, "status": eob["disposition"],
                "billed": usd(totals["submitted"]), "allowed": usd(totals["eligible"]), "plan_paid": usd(totals["benefit"]),
                "clinic_write_off": usd(_write_off(eob["item"])), "record_lists_as_member_share": usd(totals["memberliability"]),
            })
            sources.append(_source(eob, date=eob["billablePeriod"]["start"], clinic=clinic))
            self.claims_seen.add(cid)
        return {"data": {"claims": rows}, "sources": sources}

    # =========================================================================
    # SECTION 4: MemberTools: claim, reference and directory tools
    # =========================================================================
    def get_claim_details(self, claim_id: str) -> dict:
        if not isinstance(claim_id, str) or not CLAIM_ID.match(claim_id.strip()):
            return {"error": NOT_FOUND}
        claim_id = claim_id.strip()
        eob = self.source.read("ExplanationOfBenefit", f"eob-{claim_id}")
        # The lock: the claim must belong to this member. A foreign claim gets the SAME message as a missing one.
        if not eob or eob["patient"]["reference"] != f"Patient/{self._patient}":
            return {"error": NOT_FOUND}
        clinic = self._org_name(eob["provider"]["reference"])
        lines = []
        for item in eob["item"]:
            amounts = _typed(item["adjudication"])
            adjustments = []
            for e in item["adjudication"]:
                if "reason" in e:
                    group, code = e["category"]["coding"][0]["code"], e["reason"]["coding"][0]["code"]
                    info = self.reference.codes.get(code)
                    adjustments.append({"group": group, "code": code, "label": f"{group}-{code}", "amount": usd(_money_value(e["amount"])), "meaning": info.short_name if info else "not in our reference list"})
            lines.append({
                "service_type": CATEGORY_LABEL.get(item.get("category", {}).get("coding", [{}])[0].get("code", ""), "not recorded"),
                "procedure_code": item["productOrService"]["coding"][0]["code"], "billed": usd(amounts["submitted"]), "allowed": usd(amounts["eligible"]),
                "plan_paid": usd(amounts["benefit"]), "toward_deductible": usd(amounts.get("deductible", 0)),
                "copay": usd(amounts.get("copay", 0)), "coinsurance": usd(amounts.get("coinsurance", 0)), "adjustments": adjustments,
            })
        totals = _typed(eob["total"])
        self.claims_seen.add(claim_id)
        return {
            "data": {
                "claim_id": claim_id, "service_date": eob["billablePeriod"]["start"], "clinic": clinic, "status": eob["disposition"],
                "payment_date": eob["payment"]["date"], "lines": lines,
                "totals": {"billed": usd(totals["submitted"]), "allowed": usd(totals["eligible"]), "plan_paid": usd(totals["benefit"]),
                           "clinic_write_off": usd(_write_off(eob["item"])), "record_lists_as_member_share": usd(totals["memberliability"])},
            },
            "sources": [_source(eob, date=eob["billablePeriod"]["start"], clinic=clinic)],
        }

    def explain_adjustment_code(self, group: str, code: str) -> dict:
        g = self.reference.group_codes.get(str(group).strip().upper())
        c = self.reference.codes.get(str(code).strip())
        if not g or not c:
            return {"error": "That code is not in our reference list. Offer a rep who can look it up."}
        return {
            "data": {
                "label": f"{group.strip().upper()}-{code.strip()}", "group_meaning": g.plain_explanation, "group_note": g.member_note,
                "code_name": c.short_name, "code_meaning": c.plain_explanation, "what_to_check_if_you_think_it_is_wrong": c.possible_error_check,
            },
            "sources": [{"type": "Reference", "id": f"code-{code.strip()}"}],
        }

    def lookup_term(self, term: str) -> dict:
        t = self.glossary.find(str(term))
        if not t:
            return {"error": "That word is not in our glossary. Explain only what you can support from the record, or offer a rep."}
        return {"data": {"term": t.term, "definition": t.definition, "example": t.example}, "sources": [{"type": "Reference", "id": f"term-{t.term}"}]}

    def find_provider(self, name_or_service: str) -> dict:
        orgs = [o for o in self.source.all_of_type("Organization") if any(c["code"] == "prov" for t in o.get("type", []) for c in t["coding"])]
        affiliations = self.source.all_of_type("OrganizationAffiliation")
        my_network = f"Organization/{network_id(self._plan_id())}"
        visited = {}  # clinic org id -> latest visit date, from this member's own claims
        for eob in self._own("ExplanationOfBenefit"):
            org = eob["provider"]["reference"].split("/")[-1]
            visited[org] = max(visited.get(org, ""), eob["billablePeriod"]["start"])
        query = str(name_or_service).strip().lower()
        for word, replacement in SERVICE_WORDS.items():
            query = query.replace(word, replacement)
        rows, sources = [], []
        for org in orgs:
            mine = [a for a in affiliations if a["participatingOrganization"]["reference"] == f"Organization/{org['id']}"]
            services = mine[0]["specialty"][0]["text"] if mine else ""
            if query and query not in org["name"].lower() and query not in services.lower():
                continue
            addr = org["address"][0]
            rows.append({
                "name": org["name"], "services": services, "phone": org["telecom"][0]["value"],
                "address": f"{addr['line'][0]}, {addr['city']}, {addr['state']} {addr['postalCode']}",
                "in_network_for_your_plan": any(my_network in [n["reference"] for n in a["network"]] for a in mine),
                "you_have_claims_here": org["id"] in visited, "last_visit": visited.get(org["id"]),
            })
            sources.append(_source(org))
        if not rows:
            return {"data": {"matches": [], "note": "No clinic matched. Offer a rep, or search with a different word."}, "sources": []}
        return {"data": {"matches": rows}, "sources": sources}

    # =========================================================================
    # SECTION 5: MemberTools: handoff and dispatch
    # =========================================================================
    def handoff_to_rep(self, reason: str, note: str) -> dict:
        if reason not in ALL_REASONS:
            return {"error": f"reason must be one of: {', '.join(ALL_REASONS)}"}
        if self.on_handoff is None:
            return {"error": "handoff is not available in this session"}
        card = self.on_handoff(reason, str(note))
        return {"data": {"handoff_created": True, "priority": card["priority"], "tell_the_member": "A member services rep will follow up. They will see a summary, so the member does not need to repeat anything."},
                "sources": [{"type": "Handoff", "id": card["package"]["handoff_id"]}]}

    def call(self, name: str, arguments: dict) -> dict:
        """Run one tool by name. Never raises: any problem becomes {"error": ...} for the model to read.

        Logs the tool name, ok flag and claim IDs (never contents). Keeps the result for the output guard.
        """
        allowed = {"get_member_profile", "get_plan_benefits", "get_accumulators", "list_claims", "get_claim_details",
                   "explain_adjustment_code", "lookup_term", "find_provider", "handoff_to_rep"}
        if name not in allowed:
            return {"error": f"unknown tool {name!r}"}
        try:
            result = getattr(self, name)(**(arguments or {}))
        except TypeError:
            result = {"error": "wrong arguments for this tool"}  # includes any attempt to pass a member ID
        except Exception:
            result = {"error": "this lookup failed; offer a rep"}
        ids = [s["id"] for s in result.get("sources", []) if s["id"].startswith("eob-")]
        log_event("tool_called", tool=name, ok="error" not in result, claim_ids=[i[4:] for i in ids])
        self.results_log.append(result)
        return result
