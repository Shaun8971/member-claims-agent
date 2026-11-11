"""Shared FHIR constants: code system URLs, adjudication category codes, and fixed resource IDs.

What it does: one place that says how our data is spelled in FHIR, so the
mapper (Stage 3) that writes it and the reconciler (Stage 4) and agent tools
(Stage 8) that read it can never disagree.

Where it sits: shared by Stage 3 of 9 (map), Stage 4 (reconcile), Stage 5
(load) and Stage 8 (tools).

In: nothing. Out: constants and small ID functions.

Background: FHIR is a standard for health data as JSON "resources" (Patient,
Coverage, ExplanationOfBenefit ...). Each coded value is written as
{system, code}: the system is a URL naming the list of codes, the code is the
entry in it. A resource ID must be 1 to 64 letters, digits, `-` or `.` and we
choose them ourselves ("fixed IDs") so loading twice updates instead of duplicating.

Table of contents
  SECTION 1: Code system URLs
  SECTION 2: Adjudication categories (the money breakdown on a claim)
  SECTION 3: Fixed resource IDs
"""

# =============================================================================
# SECTION 1: Code system URLs
# =============================================================================
# Our own made-up base for code systems that have no standard URL. ".example" is a reserved fake domain.
OUR_BASE = "https://granitehealthplan.example/fhir"

SYS_MEMBER_ID = f"{OUR_BASE}/member-id"  # identifier system for member IDs
SYS_CLAIM_ID = f"{OUR_BASE}/claim-id"  # identifier system for the clinic's claim numbers
SYS_PAYER_CLAIM = f"{OUR_BASE}/payer-claim-number"  # identifier system for the payer's own claim number (CLP07)
SYS_PAYER_ID = f"{OUR_BASE}/payer-id"  # identifier system for the payer ID
SYS_NPI = "http://hl7.org/fhir/sid/us-npi"  # official identifier system for provider NPIs
SYS_CARC = "https://x12.org/codes/claim-adjustment-reason-codes"  # CARC reason codes (by number only)
SYS_ADJ_GROUP = f"{OUR_BASE}/CodeSystem/adjustment-group"  # CO, PR, OA
SYS_SERVICE_CATEGORY = f"{OUR_BASE}/CodeSystem/service-category"  # primary_care, specialist, imaging, lab, procedure, all
SYS_COST_TYPE = f"{OUR_BASE}/CodeSystem/plan-cost-type"  # deductible, out-of-pocket max, copay, coinsurance
SYS_X12_SERVICE_TYPE = "https://x12.org/codes/service-type-codes"  # EB03 service type numbers (by number only)
SYS_CPT = "http://www.ama-assn.org/go/cpt"  # procedure code system (codes by number only, no descriptions copied)
SYS_ADJUDICATION = "http://terminology.hl7.org/CodeSystem/adjudication"  # standard FHIR amount categories
SYS_C4BB_ADJUDICATION = "http://hl7.org/fhir/us/carin-bb/CodeSystem/C4BBAdjudication"  # CARIN Blue Button amount categories
SYS_ORG_TYPE = "http://terminology.hl7.org/CodeSystem/organization-type"  # "pay" payer, "prov" provider
SYS_PLANNET_ORG_TYPE = "http://hl7.org/fhir/us/davinci-pdex-plan-net/CodeSystem/OrgTypeCS"  # "ntwk" = a network
SYS_ID_TYPE = "http://terminology.hl7.org/CodeSystem/v2-0203"  # identifier types, "MB" = member number
SYS_COVERAGE_CLASS = "http://terminology.hl7.org/CodeSystem/coverage-class"  # "plan"
SYS_CLAIM_TYPE = "http://terminology.hl7.org/CodeSystem/claim-type"  # "professional"
SYS_SUBSCRIBER_REL = "http://terminology.hl7.org/CodeSystem/subscriber-relationship"  # "self"

# =============================================================================
# SECTION 2: Adjudication categories
# =============================================================================
# Each money amount on an EOB item or total carries a category saying what it is.
# (system, code) pairs. Core FHIR names five of these; CARIN Blue Button adds the rest.
ADJ_SUBMITTED = (SYS_ADJUDICATION, "submitted")  # what the clinic billed
ADJ_ELIGIBLE = (SYS_ADJUDICATION, "eligible")  # the allowed amount
ADJ_BENEFIT = (SYS_ADJUDICATION, "benefit")  # what the plan paid
ADJ_DEDUCTIBLE = (SYS_ADJUDICATION, "deductible")  # PR-1
ADJ_COPAY = (SYS_ADJUDICATION, "copay")  # PR-3
ADJ_COINSURANCE = (SYS_C4BB_ADJUDICATION, "coinsurance")  # PR-2
ADJ_MEMBER_LIABILITY = (SYS_C4BB_ADJUDICATION, "memberliability")  # total the record lists as the member's (all PR)
ADJ_ADJUSTMENT = (SYS_ADJ_GROUP, None)  # category for an adjustment reason; the code is the group (CO/PR/OA)

# Which PR reason code feeds which typed amount.
PR_CARC_TO_CATEGORY = {"1": ADJ_DEDUCTIBLE, "2": ADJ_COINSURANCE, "3": ADJ_COPAY}

# =============================================================================
# SECTION 3: Fixed resource IDs
# =============================================================================
def slug(text: str) -> str:
    """Make text safe as part of a FHIR ID: lower case, underscores become hyphens."""
    return text.lower().replace("_", "-")


PAYER_ORG_ID = "org-granite"


def clinic_org_id(clinic_id: str) -> str:
    """Organization ID for a clinic, e.g. "hanover" -> "org-hanover"."""
    return f"org-{slug(clinic_id)}"


def location_id(clinic_id: str) -> str:
    """Location ID for a clinic, e.g. "maple_ridge" -> "loc-maple-ridge"."""
    return f"loc-{slug(clinic_id)}"


def network_id(plan_id: str) -> str:
    """Organization ID for a plan's provider network, e.g. "core_hmo" -> "network-core-hmo"."""
    return f"network-{slug(plan_id)}"


def affiliation_id(clinic_id: str, plan_id: str) -> str:
    """OrganizationAffiliation ID: "this clinic is in this plan's network"."""
    return f"affil-{slug(clinic_id)}-{slug(plan_id)}"


def insurance_plan_id(plan_id: str) -> str:
    """InsurancePlan ID, e.g. "plan-core-hmo"."""
    return f"plan-{slug(plan_id)}"


def patient_id(member_id: str) -> str:
    """Patient ID is the member ID itself (it already uses only letters, digits and hyphens)."""
    return member_id


def coverage_id(member_id: str) -> str:
    """Coverage ID for a member."""
    return f"cov-{member_id}"


def eob_id(claim_id: str) -> str:
    """ExplanationOfBenefit ID for a claim, e.g. "CLM-1001" -> "eob-CLM-1001"."""
    return f"eob-{claim_id}"


def eligibility_id(member_id: str) -> str:
    """CoverageEligibilityResponse ID for a member."""
    return f"cer-{member_id}"
