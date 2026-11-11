"""Pydantic models that describe scenarios/members.yaml (payer, plans, clinics, members, claims).

What it does: defines the exact shape of every piece of the synthetic data and
rejects anything malformed (wrong type, negative money, a line that does not
balance). This is the shared vocabulary every later stage uses.

Where it sits: Phase 1, feeding Stage 1 of 9 (X12 generator). Later stages
(Stage 4 reconcile, Stage 8 tools) also read these models. Stages talk to each
other only through the models in src/models/.

In: plain Python dicts (from yaml.safe_load). Out: a validated `Scenario`.

Talks to: src/models/scenario_loader.py (builds these from the YAML file) and
src/models/scenario_checks.py (cross-file rules that need the whole scenario).

Table of contents
  SECTION 1: Imports and shared types (money, categories, group codes)
  SECTION 2: Adjustment and ClaimLine (one money line)
  SECTION 3: Claim (one claim = one or more lines)
  SECTION 4: Plan, Clinic, Payer (the setting)
  SECTION 5: Accumulators and Member
  SECTION 6: Scenario (the whole file)
"""

# =============================================================================
# SECTION 1: Imports and shared types
# =============================================================================
from __future__ import annotations

from datetime import date
from decimal import Decimal  # exact decimal numbers; floats would give 0.1 + 0.2 = 0.30000000000000004
from typing import Annotated, Literal

# pydantic: library that checks data against a declared shape and gives clear errors
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

CENT = Decimal("0.01")  # one cent; every money value must be a whole number of cents


def _to_money(value: object) -> Decimal:
    """Turn a YAML number into exact Decimal dollars, refusing fractions of a cent.

    Why: YAML reads 0.10 as a float. Going through str() gives Decimal("0.10")
    instead of the float's long binary expansion.
    Example: 130 -> Decimal("130.00"); 12.345 -> raises ValueError.
    """
    if isinstance(value, bool):  # True would otherwise become 1
        raise ValueError("money cannot be a boolean")
    exact = Decimal(str(value))
    rounded = exact.quantize(CENT)
    if exact != rounded:
        raise ValueError(f"money must have at most 2 decimals, got {value}")
    return rounded


# Money: exact dollars, never negative. Used for every amount in the file.
Money = Annotated[Decimal, BeforeValidator(_to_money), Field(ge=0)]

# Rate: a percentage written as a fraction (0.20 = 20 percent), kept exact.
Rate = Annotated[Decimal, BeforeValidator(lambda v: Decimal(str(v))), Field(ge=0, le=1)]

# The kinds of service the plan rules care about. Used by copay, deductible and coinsurance rules.
Category = Literal["primary_care", "specialist", "imaging", "lab", "procedure"]

# Group codes in a remittance: CO = provider's responsibility under its contract,
# PR = patient responsibility, OA = other adjustment.
GroupCode = Literal["CO", "PR", "OA"]

# Every model refuses unknown fields so a typo in the YAML is caught, not ignored.
_STRICT = ConfigDict(extra="forbid")


# =============================================================================
# SECTION 2: Adjustment and ClaimLine (one money line)
# =============================================================================
class Adjustment(BaseModel):
    """One reduction of the billed amount, in X12 835 CAS terms (group, CARC, amount).

    Why it exists: the 835 explains every dollar that was not paid with
    "group code + CARC + amount" triples. CARC = Claim Adjustment Reason Code.

    Fields:
        group: CO, PR or OA (see GroupCode).
        carc: the reason code number as text, for example "45".
        amount: dollars adjusted, never negative.
    Example: Adjustment(group="PR", carc="3", amount=50) is a $50 copay.
    """

    model_config = _STRICT
    group: GroupCode
    carc: str = Field(pattern=r"^\d{1,3}$")  # reason codes are 1 to 3 digits
    amount: Money


class ClaimLine(BaseModel):
    """One service line on a claim (the 835 SVC segment): what was billed and where it went.

    Fields:
        service_category: which plan rule bucket this falls in.
        procedure_code: the service code number (referenced by number only; no
            licensed code descriptions are copied, see CLAUDE.md rule 8).
        service_description: OUR OWN plain-language label.
        billed: what the clinic charged.
        adjustments: every reduction (CO-45 write-off, PR deductible, and so on).
        paid: what the plan paid the clinic.
    The balance rule: billed minus all adjustments must equal paid.
    """

    model_config = _STRICT
    service_category: Category
    procedure_code: str = Field(pattern=r"^[A-Z0-9]{5}$")  # 5-character service code
    service_description: str
    billed: Money
    adjustments: list[Adjustment]
    paid: Money

    @property
    def adjustment_total(self) -> Decimal:
        """Sum of all adjustments on this line."""
        return sum((a.amount for a in self.adjustments), Decimal("0.00"))

    def amount_for(self, group: str, carc: str) -> Decimal:
        """Total of adjustments matching one group and CARC, for example ("PR", "3") = copay."""
        return sum(
            (a.amount for a in self.adjustments if a.group == group and a.carc == carc),
            Decimal("0.00"),
        )

    @model_validator(mode="after")
    def _line_must_balance(self) -> "ClaimLine":
        """Reject a line where billed - adjustments != paid (money must never appear or vanish)."""
        if self.billed - self.adjustment_total != self.paid:
            raise ValueError(
                f"line does not balance: billed {self.billed} - adjustments "
                f"{self.adjustment_total} != paid {self.paid}"
            )
        return self


# =============================================================================
# SECTION 3: Claim
# =============================================================================
class Claim(BaseModel):
    """One claim (the 835 CLP segment): a visit or service with one or more lines.

    Fields:
        claim_id: synthetic ID such as "CLM-1001".
        clinic_id: which clinic billed it (must exist in `clinics`).
        service_date: day the service happened.
        payment_date: day the payment report was issued (payment_date is on or after service_date).
        status: "paid" (processed and covered, even if the payment is $0) or "denied".
        lines: at least one ClaimLine.
    """

    model_config = _STRICT
    claim_id: str = Field(pattern=r"^CLM-\d{4}$")
    clinic_id: str
    service_date: date
    payment_date: date
    status: Literal["paid", "denied"]
    lines: list[ClaimLine] = Field(min_length=1)

    # ---- totals the rest of the project uses --------------------------------
    @property
    def billed(self) -> Decimal:
        """Total charged across lines."""
        return sum((ln.billed for ln in self.lines), Decimal("0.00"))

    @property
    def paid(self) -> Decimal:
        """Total the plan paid across lines (CLP04 in the 835)."""
        return sum((ln.paid for ln in self.lines), Decimal("0.00"))

    @property
    def allowed(self) -> Decimal:
        """Price the plan recognises: billed minus CO-45 write-offs. Zero if the claim was denied."""
        if self.status == "denied":
            return Decimal("0.00")
        return self.billed - sum((ln.amount_for("CO", "45") for ln in self.lines), Decimal("0.00"))

    @property
    def member_owes(self) -> Decimal:
        """Sum of every PR (patient responsibility) adjustment, as the record lists it."""
        return sum(
            (a.amount for ln in self.lines for a in ln.adjustments if a.group == "PR"),
            Decimal("0.00"),
        )

    @model_validator(mode="after")
    def _status_matches_money(self) -> "Claim":
        """A denied claim pays nothing; a covered claim has an allowed amount; dates are in order."""
        if self.status == "denied" and self.paid != 0:
            raise ValueError(f"{self.claim_id} is denied but paid {self.paid}")
        # status "paid" means "processed and covered", NOT "money was sent". A covered
        # claim can pay $0 when the whole allowed amount goes to the deductible (Maria).
        # So we only require a covered claim to have a positive allowed amount.
        if self.status == "paid" and self.allowed <= 0:
            raise ValueError(f"{self.claim_id} is marked paid but has no allowed amount")
        if self.payment_date < self.service_date:
            raise ValueError(f"{self.claim_id} payment_date is before service_date")
        return self


# =============================================================================
# SECTION 4: Plan, Clinic, Payer
# =============================================================================
class Plan(BaseModel):
    """A health plan's cost rules (becomes InsurancePlan in FHIR and benefits in the 271).

    Fields:
        plan_id / name: identifiers.
        deductible: dollars the member pays for covered services before coinsurance starts.
        oop_max: out-of-pocket maximum for the plan year.
        copays: flat fee per visit by category; empty if the plan has none.
        deductible_applies_to: categories whose allowed amount counts toward the deductible.
        coinsurance_rate: member's share after the deductible (0.20 = 20 percent).
        coinsurance_applies_to: categories coinsurance applies to.
        network: "in_network_only" = out-of-network care is not covered.
    """

    model_config = _STRICT
    plan_id: str
    name: str
    deductible: Money
    oop_max: Money
    copays: dict[Category, Money]
    deductible_applies_to: list[Category]
    coinsurance_rate: Rate
    coinsurance_applies_to: list[Category]
    network: Literal["in_network_only"]


class Address(BaseModel):
    """A fictional street address for the provider directory (becomes FHIR Location.address)."""

    model_config = _STRICT
    street: str
    city: str
    state: str = Field(pattern=r"^[A-Z]{2}$")
    zip: str = Field(pattern=r"^\d{5}$")


class Clinic(BaseModel):
    """A provider directory entry (becomes Organization, Location and network affiliations in FHIR).

    Fields:
        services: plain-text list of what the clinic offers (shown to members).
        in_network_for: plan IDs for which this clinic is in network.
        npi: synthetic 10-digit provider number (the checker proves it is not a real one).
        phone: fictional 555-01xx number.
    """

    model_config = _STRICT
    clinic_id: str
    name: str
    services: str
    in_network_for: list[str]
    npi: str = Field(pattern=r"^\d{10}$")
    phone: str = Field(pattern=r"^\d{3}-555-01\d{2}$")  # 555-01xx is reserved for fiction
    address: Address


class Payer(BaseModel):
    """The health plan company itself (fictional Granite Health Plan)."""

    model_config = _STRICT
    payer_id: str
    name: str
    member_services_phone: str = Field(pattern=r"^\d{3}-555-01\d{2}$")
    plan_year: int  # the calendar year deductibles and limits count within


# =============================================================================
# SECTION 5: Accumulators and Member
# =============================================================================
class Accumulators(BaseModel):
    """How far along the member is on deductible and out-of-pocket for the plan year.

    Fields:
        prior_*: amounts applied earlier in the year by claims not listed in the file.
        deductible_used / oop_used: current totals (what the 271 reports).
    The checker enforces: used = prior + the listed claims.
    """

    model_config = _STRICT
    prior_deductible_used: Money
    prior_oop_used: Money
    deductible_used: Money
    oop_used: Money


class Member(BaseModel):
    """One synthetic plan member and everything tied to them.

    scenario_label and tester_hint are for the tester panel ONLY. They must
    never be sent to the LLM (they describe the test, not the member).
    """

    model_config = _STRICT
    member_id: str = Field(pattern=r"^GHP-SYN-\d{6}$")  # "SYN" marks it as synthetic
    first_name: str
    last_name: str
    date_of_birth: date
    plan_id: str
    scenario_label: str
    tester_hint: str
    accumulators: Accumulators
    claims: list[Claim]

    @property
    def full_name(self) -> str:
        """First and last name, for example "Maria Lopez"."""
        return f"{self.first_name} {self.last_name}"


# =============================================================================
# SECTION 6: Scenario (the whole file)
# =============================================================================
class Scenario(BaseModel):
    """The entire members.yaml: payer, plans, clinics and members.

    `synthetic` must be true. This is the project's guard that the file holds
    made-up data only (CLAUDE.md safety stop 1).
    """

    model_config = _STRICT
    synthetic: Literal[True]
    payer: Payer
    plans: list[Plan]
    clinics: list[Clinic]
    members: list[Member]

    def plan(self, plan_id: str) -> Plan:
        """Look up a plan by ID. Raises KeyError if missing."""
        for p in self.plans:
            if p.plan_id == plan_id:
                return p
        raise KeyError(plan_id)

    def clinic(self, clinic_id: str) -> Clinic:
        """Look up a clinic by ID. Raises KeyError if missing."""
        for c in self.clinics:
            if c.clinic_id == clinic_id:
                return c
        raise KeyError(clinic_id)
