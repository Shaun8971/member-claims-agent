"""The tool definitions the LLM sees: names, descriptions, and parameters.

What it does: lists the nine tools in the OpenAI-style function format that the
gateway accepts.

Where it sits: Stage 8 of 9 (tools). Used by tools.py and the agent.

Member lock (D7): NO tool has a member ID parameter. A test scans these
definitions and fails if any parameter name mentions a member. The LLM can
therefore never choose whose data to read.

In: nothing. Out: `TOOL_SCHEMAS`, a list of dicts.

Talks to: src/models/handoff.py (the list of handoff reasons).

Table of contents
  SECTION 1: Imports
  SECTION 2: Schemas
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from src.models.handoff import ALL_REASONS


def _tool(name: str, description: str, properties: dict | None = None, required: list[str] | None = None) -> dict:
    """Build one tool definition in the function-calling format."""
    return {
        "type": "function",
        "function": {
            "name": name, "description": description,
            "parameters": {"type": "object", "properties": properties or {}, "required": required or []},
        },
    }


# =============================================================================
# SECTION 2: Schemas
# =============================================================================
TOOL_SCHEMAS: list[dict] = [
    _tool("get_member_profile", "Get the member's first name, plan name and coverage dates. Takes no input; it always refers to the member you are talking to."),
    _tool("get_plan_benefits", "Get the member's plan costs: deductible, out-of-pocket maximum, copays, coinsurance, and the network rule."),
    _tool("get_accumulators", "Get how much of the deductible and out-of-pocket maximum the member has used and has left this plan year."),
    _tool("list_claims", "List all of the member's claims with date, clinic, status, billed, allowed, paid, and what the record lists as the member's share."),
    _tool(
        "get_claim_details",
        "Get one claim in full: each service line, every amount, and every adjustment with its group code and reason code.",
        {"claim_id": {"type": "string", "description": "A claim ID such as CLM-1001, taken from list_claims."}},
        ["claim_id"],
    ),
    _tool(
        "explain_adjustment_code",
        "Explain in plain words what an adjustment group code (CO, PR, OA) and reason code (a number) mean, and what to check if the member thinks it is wrong.",
        {
            "group": {"type": "string", "description": "Group code: CO, PR or OA."},
            "code": {"type": "string", "description": "Reason code number, for example 45."},
        },
        ["group", "code"],
    ),
    _tool(
        "lookup_term", "Look up a plain-language definition of an insurance word such as deductible, copay or coinsurance.",
        {"term": {"type": "string", "description": "The word or phrase."}}, ["term"],
    ),
    _tool(
        "find_provider",
        "Find a clinic in the provider directory by name or service (for example 'MRI', 'lab', 'specialist', 'primary care'). Returns phone and address, whether it is in the member's plan network, and whether the member has claims there.",
        {"name_or_service": {"type": "string", "description": "A clinic name or a kind of service."}}, ["name_or_service"],
    ),
    _tool(
        "handoff_to_rep",
        "Hand the conversation to a human member services rep. Use for appeals, complaints, charge disputes, requests for a person, questions about another person's claims, legal threats, threats of harm, possible self-harm, record corrections, or anything the record cannot answer.",
        {
            "reason": {"type": "string", "enum": list(ALL_REASONS), "description": "Why a human is needed."},
            "note": {"type": "string", "description": "One or two plain sentences for the rep: what the member wants and what you already explained. No medical details."},
        },
        ["reason", "note"],
    ),
]
