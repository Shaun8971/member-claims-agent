"""Cross-checks for the scenario file: rules that need more than one record to verify.

What it does: after pydantic has checked each piece's shape, this file checks
that the pieces agree with each other (clinics exist, network rules match
denials, plan cost-sharing math is right, accumulators equal prior + claims).

Where it sits: Phase 1, guarding the input of Stage 1 of 9 (X12 generator).

In: a validated `Scenario`. Out: a list of plain-language problems (empty = OK).

Talks to: src/models/scenario.py (the models) and
src/models/scenario_loader.py (which calls `check_scenario` and raises if
there are problems).

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: Identity and reference checks (unique IDs, clinic and plan exist)
  SECTION 3: Network rules (out-of-network clinics must be denied with code 242)
  SECTION 4: Cost-sharing replay (copay, deductible, coinsurance arithmetic)
  SECTION 5: Accumulator checks (used = prior + claims, limits respected)
  SECTION 6: Synthetic-data guards (dates, NPIs that cannot be real)
  SECTION 7: Entry point
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
from collections import Counter
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from src.models.scenario import Claim, Member, Plan, Scenario

ZERO = Decimal("0.00")
CENT = Decimal("0.01")

# Claims must fall in this window (BUILD_SPEC Section 5: September and October 2026).
WINDOW_START = date(2026, 9, 1)
WINDOW_END = date(2026, 10, 31)

# The only adjustments a PAID line may carry: CO-45 write-off, PR-1 deductible,
# PR-2 coinsurance, PR-3 copay. Anything else on a paid line is a data mistake.
ALLOWED_ON_PAID = {("CO", "45"), ("PR", "1"), ("PR", "2"), ("PR", "3")}

# CARC 242 = service not provided by a network provider. Used for out-of-network denials.
OUT_OF_NETWORK_CARC = "242"


# =============================================================================
# SECTION 2: Identity and reference checks
# =============================================================================
def _check_ids_and_references(s: Scenario) -> list[str]:
    """Every ID is unique, and every plan_id and clinic_id used actually exists.

    Why: a claim pointing at a missing clinic would crash Stage 1 later.
    """
    problems: list[str] = []
    all_claims = [c for m in s.members for c in m.claims]
    for label, ids in [
        ("plan_id", [p.plan_id for p in s.plans]),
        ("clinic_id", [c.clinic_id for c in s.clinics]),
        ("member_id", [m.member_id for m in s.members]),
        ("claim_id", [c.claim_id for c in all_claims]),
    ]:
        for value, count in Counter(ids).items():
            if count > 1:
                problems.append(f"duplicate {label}: {value}")
    plan_ids = {p.plan_id for p in s.plans}
    clinic_ids = {c.clinic_id for c in s.clinics}
    for clinic in s.clinics:
        for pid in clinic.in_network_for:
            if pid not in plan_ids:
                problems.append(f"clinic {clinic.clinic_id} lists unknown plan {pid}")
    for m in s.members:
        if m.plan_id not in plan_ids:
            problems.append(f"member {m.member_id} has unknown plan {m.plan_id}")
        for c in m.claims:
            if c.clinic_id not in clinic_ids:
                problems.append(f"claim {c.claim_id} has unknown clinic {c.clinic_id}")
    return problems


# =============================================================================
# SECTION 3: Network rules
# =============================================================================
def _check_network(s: Scenario) -> list[str]:
    """A claim at a clinic outside the member's plan network must be denied with CARC 242, and only then.

    Why: the plan is "in network only", so the data must show exactly that.
    """
    problems: list[str] = []
    clinics = {c.clinic_id: c for c in s.clinics}
    for m in s.members:
        for c in m.claims:
            if c.clinic_id not in clinics:
                continue  # already reported in SECTION 2
            in_network = m.plan_id in clinics[c.clinic_id].in_network_for
            has_242 = any(a.carc == OUT_OF_NETWORK_CARC for ln in c.lines for a in ln.adjustments)
            if not in_network and not (c.status == "denied" and has_242):
                problems.append(f"{c.claim_id}: clinic is out of network for {m.plan_id}, so it must be denied with CARC 242")
            if in_network and has_242:
                problems.append(f"{c.claim_id}: CARC 242 used but the clinic is in network for {m.plan_id}")
    return problems


# =============================================================================
# SECTION 4: Cost-sharing replay
# =============================================================================
def _percent_of(amount: Decimal, rate: Decimal) -> Decimal:
    """Rate x amount rounded to the cent (half up), for example 20 percent of 900.00 = 180.00."""
    return (amount * rate).quantize(CENT, rounding=ROUND_HALF_UP)


def _check_cost_sharing(m: Member, plan: Plan) -> list[str]:
    """Replay the member's paid claims in date order and confirm each line's PR-1, PR-2, PR-3 amounts.

    Rules replayed (from the plan):
      - Copay category: member pays min(copay, allowed) as PR-3.
      - Deductible category: member pays min(allowed, deductible still left) as PR-1.
      - Coinsurance category: member pays rate x (allowed minus PR-1) as PR-2.
    Starts from the plan deductible minus the member's prior_deductible_used.
    """
    problems: list[str] = []
    remaining = plan.deductible - m.accumulators.prior_deductible_used
    paid_claims = sorted((c for c in m.claims if c.status == "paid"), key=lambda c: (c.service_date, c.claim_id))
    for claim in paid_claims:
        for ln in claim.lines:
            extras = {(a.group, a.carc) for a in ln.adjustments} - ALLOWED_ON_PAID
            if extras:
                problems.append(f"{claim.claim_id}: paid line has unexpected adjustments {sorted(extras)}")
            allowed = ln.billed - ln.amount_for("CO", "45")  # CLP-level "allowed" for this line
            exp_copay = exp_ded = exp_coins = ZERO
            if ln.service_category in plan.copays:
                exp_copay = min(plan.copays[ln.service_category], allowed)
            elif ln.service_category in plan.deductible_applies_to:
                exp_ded = min(allowed, remaining)
                remaining -= exp_ded
                if ln.service_category in plan.coinsurance_applies_to:
                    exp_coins = _percent_of(allowed - exp_ded, plan.coinsurance_rate)
            for name, carc, expected in [("deductible", "1", exp_ded), ("coinsurance", "2", exp_coins), ("copay", "3", exp_copay)]:
                actual = ln.amount_for("PR", carc)
                if actual != expected:
                    problems.append(f"{claim.claim_id}: {name} (PR-{carc}) is {actual} but the plan rules give {expected}")
    return problems


# =============================================================================
# SECTION 5: Accumulator checks
# =============================================================================
def _pr_total(claims: list[Claim], carcs: set[str]) -> Decimal:
    """Sum PR adjustments with the given CARCs across claims (PR-1, PR-2, PR-3 only count here)."""
    return sum((ln.amount_for("PR", c) for cl in claims for ln in cl.lines for c in carcs), ZERO)


def _check_accumulators(m: Member, plan: Plan) -> list[str]:
    """used = prior + claims, used never exceeds plan limits, deductible progress never exceeds out-of-pocket progress."""
    a = m.accumulators
    problems: list[str] = []
    ded_claims = _pr_total(m.claims, {"1"})
    oop_claims = _pr_total(m.claims, {"1", "2", "3"})  # PR-242 deliberately not counted
    if a.deductible_used != a.prior_deductible_used + ded_claims:
        problems.append(f"{m.member_id}: deductible_used {a.deductible_used} != prior {a.prior_deductible_used} + claims {ded_claims}")
    if a.oop_used != a.prior_oop_used + oop_claims:
        problems.append(f"{m.member_id}: oop_used {a.oop_used} != prior {a.prior_oop_used} + claims {oop_claims}")
    if a.deductible_used > plan.deductible:
        problems.append(f"{m.member_id}: deductible_used exceeds plan deductible")
    if a.oop_used > plan.oop_max:
        problems.append(f"{m.member_id}: oop_used exceeds plan out-of-pocket maximum")
    if a.deductible_used > a.oop_used:
        problems.append(f"{m.member_id}: deductible progress exceeds out-of-pocket progress")
    return problems


# =============================================================================
# SECTION 6: Synthetic-data guards
# =============================================================================
def _npi_passes_real_check(npi: str) -> bool:
    """True if a 10-digit NPI passes the public NPI check-digit test (so it COULD be real).

    The test is the Luhn check applied to "80840" + the NPI. We want synthetic
    NPIs to FAIL it so they can never match a real provider.
    """
    total = 0
    for i, ch in enumerate(reversed("80840" + npi)):
        digit = int(ch)
        if i % 2 == 1:  # every second digit from the right is doubled
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def _check_synthetic_guards(s: Scenario) -> list[str]:
    """Claim dates are inside Sep to Oct 2026, and no clinic NPI could be a real one."""
    problems: list[str] = []
    for c in s.clinics:
        if _npi_passes_real_check(c.npi):
            problems.append(f"clinic {c.clinic_id}: NPI {c.npi} passes the real check digit test; choose one that fails")
    for m in s.members:
        for cl in m.claims:
            if not (WINDOW_START <= cl.service_date <= WINDOW_END):
                problems.append(f"{cl.claim_id}: service_date {cl.service_date} is outside Sep to Oct 2026")
            if cl.payment_date.year != s.payer.plan_year:
                problems.append(f"{cl.claim_id}: payment_date is outside plan year {s.payer.plan_year}")
    return problems


# =============================================================================
# SECTION 7: Entry point
# =============================================================================
def check_scenario(s: Scenario) -> list[str]:
    """Run every cross-check and return all problems found (empty list = scenario is consistent).

    Reports everything at once so the author can fix the file in one pass.
    """
    problems = _check_ids_and_references(s) + _check_network(s) + _check_synthetic_guards(s)
    plans = {p.plan_id: p for p in s.plans}
    for m in s.members:
        if m.plan_id in plans:  # unknown plans were already reported in SECTION 2
            problems += _check_cost_sharing(m, plans[m.plan_id])
            problems += _check_accumulators(m, plans[m.plan_id])
    return problems
