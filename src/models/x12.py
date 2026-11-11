"""Shared models for X12 data: delimiters, raw segments, and the parsed 835 and 271 contents.

What it does: defines the plain Python objects that carry X12 information
between pipeline stages, so the generator, parser, mapper and reconciler never
reach into each other's code.

Where it sits: used by Stage 1 of 9 (generator), Stage 2 of 9 (parser), and
later Stage 3 (map to FHIR) and Stage 4 (reconcile).

In: nothing (definitions only). Out: pydantic models.

Background (for a reader new to X12): X12 is a text format where a file is a
list of SEGMENTS. A segment looks like `CLP*CLM-1001*1*400.00*0.00~`. The first
word (`CLP`) is the segment tag, the `*` separates ELEMENTS (numbered from 1,
so CLP04 is the 4th element), and `~` ends the segment. An 835 is a payment
and explanation report from a payer to a clinic. A 271 is an eligibility and
benefits answer (what coverage a person has and how much deductible is used).

Talks to: src/stage1_generate/, src/stage2_parse/, src/models/scenario.py
(only for the category names).

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: Delimiters and Segment (the raw text structure)
  SECTION 3: Parsed 835 models (payment report)
  SECTION 4: Parsed 271 models (benefits answer)
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
from datetime import date
from decimal import Decimal  # exact decimals for money, never floats

# pydantic: library that declares the shape of data and checks it
from pydantic import BaseModel, ConfigDict

# How a service category is written as free text in a 271 MSG segment, and the
# reverse. Both the generator and the parser use these, so they always agree.
CATEGORY_NOTE: dict[str, str] = {
    "primary_care": "PRIMARY CARE",
    "specialist": "SPECIALIST",
    "imaging": "IMAGING",
    "lab": "LAB",
    "procedure": "PROCEDURE",
}
ALL_SERVICES_NOTE = "ALL SERVICES"  # used when a rule applies to every category
NOTE_CATEGORY: dict[str, str] = {v: k for k, v in CATEGORY_NOTE.items()}

# EB01 (benefit kind) letters used in the 271, and what each means.
EB_KIND: dict[str, str] = {
    "1": "active_coverage",  # 1 = active coverage
    "C": "deductible",  # C = deductible
    "G": "out_of_pocket",  # G = out-of-pocket (stop loss) limit
    "B": "copay",  # B = co-payment (flat fee)
    "A": "coinsurance",  # A = co-insurance (percent)
}

# EB06 (time period qualifier) codes we use, and what each means.
EB_PERIOD: dict[str, str] = {
    "23": "annual",  # 23 = calendar year (the full yearly amount)
    "24": "used",  # 24 = year to date (amount used so far)
    "29": "remaining",  # 29 = remaining
}

_FROZEN = ConfigDict(frozen=True, extra="forbid")  # parsed data must not be changed by accident


# =============================================================================
# SECTION 2: Delimiters and Segment
# =============================================================================
class Delimiters(BaseModel):
    """The three punctuation characters a particular X12 file uses.

    Why it exists: the characters are NOT fixed by the standard. Each file
    declares its own in the ISA segment, so the parser must read them from
    there instead of assuming `*`, `:` and `~`.

    Fields:
        element: separates elements within a segment (default `*`).
        component: separates parts inside one element, such as `HC:99213` (default `:`).
        segment: ends each segment (default `~`).
    """

    model_config = _FROZEN
    element: str = "*"
    component: str = ":"
    segment: str = "~"


class Segment(BaseModel):
    """One X12 segment, split into its tag and elements.

    Fields:
        tag: the segment name, for example "CLP".
        elements: the values after the tag, in order (element 1 is elements[0]).
        index: 1-based position of this segment in the file, used in error messages.
        component_separator: this file's component separator, so `components()` works.

    Example: Segment(tag="CLP", elements=("CLM-1001", "1")).get(1) -> "CLM-1001".
    """

    model_config = _FROZEN
    tag: str
    elements: tuple[str, ...]
    index: int
    component_separator: str = ":"

    def get(self, n: int) -> str:
        """Return element number `n` (1-based, so CLP04 is get(4)). Missing or empty gives ""."""
        return self.elements[n - 1] if 0 < n <= len(self.elements) else ""

    def components(self, n: int) -> list[str]:
        """Split element `n` on the component separator, e.g. "HC:99213" -> ["HC", "99213"]."""
        return self.get(n).split(self.component_separator)


# =============================================================================
# SECTION 3: Parsed 835 models (payment report)
# =============================================================================
class X12Adjustment(BaseModel):
    """One CAS adjustment triple: who is responsible (group), why (CARC), how much.

    CAS = Claim Adjustment segment. CARC = Claim Adjustment Reason Code.
    """

    model_config = _FROZEN
    group: str  # CAS01: CO, PR or OA
    carc: str  # CAS02, CAS05, ...: the reason code number
    amount: Decimal  # CAS03, CAS06, ...: dollars adjusted


class X12ServiceLine(BaseModel):
    """One SVC service line inside a claim, with its date and adjustments.

    SVC = Service payment information segment.
    """

    model_config = _FROZEN
    procedure_code: str  # SVC01 second component: the service code number
    billed: Decimal  # SVC02: amount the clinic charged for this line
    paid: Decimal  # SVC03: amount the payer paid for this line
    units: int  # SVC05: number of units (we always send 1)
    service_date: date | None  # DTM*472: the day of service for this line
    adjustments: list[X12Adjustment]


class X12Claim(BaseModel):
    """One CLP claim from an 835: the claim totals plus its patient and service lines.

    CLP = Claim payment information segment.
    """

    model_config = _FROZEN
    claim_id: str  # CLP01: the clinic's own claim number (patient control number)
    status_code: str  # CLP02: "1" processed as primary, "4" denied
    billed: Decimal  # CLP03: total charge for the claim
    paid: Decimal  # CLP04: amount the payer actually paid
    patient_responsibility: Decimal  # CLP05: the part the record lists as the patient's
    filing_code: str  # CLP06: kind of coverage ("HM" HMO, "CI" commercial)
    payer_claim_number: str  # CLP07: the payer's own tracking number
    member_id: str  # NM109 of the NM1*QC (patient) segment
    last_name: str  # NM103 of NM1*QC
    first_name: str  # NM104 of NM1*QC
    service_start: date | None  # DTM*232: claim period start
    service_end: date | None  # DTM*233: claim period end
    claim_adjustments: list[X12Adjustment]  # CAS segments placed at the claim level (before any SVC)
    lines: list[X12ServiceLine]


class X12ProviderAdjustment(BaseModel):
    """One PLB provider-level adjustment (money moved outside any single claim, such as a recoupment).

    We do not generate these, but real 835s can contain them, so the parser records them.
    """

    model_config = _FROZEN
    reason_code: str  # first component of the PLB reason element
    amount: Decimal


class X12Remittance(BaseModel):
    """One 835 transaction: a single payment from the payer to one clinic, covering several claims."""

    model_config = _FROZEN
    control_number: str  # ST02: ties the ST header to its SE trailer
    handling_code: str  # BPR01: "I" payment with remittance, "H" notification only
    payment_total: Decimal  # BPR02: total money sent in this payment
    payment_method: str  # BPR04: "CHK" check, "ACH", or "NON" (nothing sent)
    payment_date: date  # BPR16: date the payment was issued
    trace_number: str  # TRN02: the payment's reference number
    payer_name: str  # N102 of N1*PR
    payer_id: str  # N104 of N1*PR
    payee_name: str  # N102 of N1*PE (the clinic)
    payee_npi: str  # N104 of N1*PE
    claims: list[X12Claim]
    provider_adjustments: list[X12ProviderAdjustment]
    segment_count: int  # SE01: number of segments from ST to SE inclusive


# =============================================================================
# SECTION 4: Parsed 271 models (benefits answer)
# =============================================================================
class X12Benefit(BaseModel):
    """One EB (eligibility or benefit information) segment, with its attached MSG text if any.

    Example: a deductible of $500 for the year is kind="deductible", period="annual", amount=500.
    """

    model_config = _FROZEN
    kind: str  # from EB01 via EB_KIND: active_coverage, deductible, out_of_pocket, copay, coinsurance
    coverage_level: str  # EB02: "IND" means individual
    service_type: str  # EB03: kind of service the benefit applies to
    insurance_type: str  # EB04: kind of plan
    plan_name: str  # EB05: plan description
    period: str | None  # from EB06 via EB_PERIOD: annual, used, remaining (None if not given)
    amount: Decimal | None  # EB07: dollars
    percent: Decimal | None  # EB08: fraction, 0.20 means 20 percent
    note: str  # MSG01: free text following the EB (we put the service category here)
    category: str | None  # derived from note: a category name, "all", or None


class X12Eligibility(BaseModel):
    """One 271 transaction: a member's coverage and benefit amounts."""

    model_config = _FROZEN
    control_number: str  # ST02
    member_id: str  # NM109 of NM1*IL (the insured person)
    last_name: str  # NM103 of NM1*IL
    first_name: str  # NM104 of NM1*IL
    date_of_birth: date | None  # DMG02
    plan_start: date | None  # first half of DTP03 (DTP*346 plan period)
    plan_end: date | None  # second half of DTP03
    payer_name: str  # NM103 of NM1*PR
    benefits: list[X12Benefit]
    segment_count: int  # SE01
