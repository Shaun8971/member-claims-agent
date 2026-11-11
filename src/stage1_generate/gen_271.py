"""Builds X12 271 benefit answers (one per member) from the scenario.

What it does: for each member, writes a 271 file saying the member's coverage
is active, the plan's deductible, out-of-pocket maximum, copays and
coinsurance, and how much of each the member has used and has left.

Where it sits: Stage 1 of 9 (X12 generator).

In: a validated `Scenario`. Out: a dict of {file name: X12 text}.

Talks to: src/models/scenario.py, src/stage1_generate/x12_writer.py, and
Stage 2 (src/stage2_parse/reader_271.py) which reads these files.

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: Benefit (EB) segments
  SECTION 3: One whole 271 file
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
from datetime import date
from decimal import Decimal

from src.models.scenario import Member, Plan, Scenario
from src.models.x12 import ALL_SERVICES_NOTE, CATEGORY_NOTE, Delimiters
from src.stage1_generate.x12_writer import build_interchange, fmt_date, fmt_money

# 271 implementation guide version ID (public identifier of the 5010 271 layout).
VERSION_271 = "005010X279A1"

# The date of the benefits answer. Fixed (not "today") so reruns produce identical files.
ELIGIBILITY_DATE = date(2026, 11, 1)

# EB04 insurance type per plan: HM = HMO, PR = preferred provider (our stand-in for the HDHP). Not from an official mapping.
INSURANCE_TYPE = {"core_hmo": "HM", "saver_hdhp": "PR"}

# EB03 service type per category: 98 office visit, 4 diagnostic imaging, 5 diagnostic lab, 2 surgical (procedure).
SERVICE_TYPE = {"primary_care": "98", "specialist": "98", "imaging": "4", "lab": "5", "procedure": "2"}

ALL_CATEGORIES = set(CATEGORY_NOTE)


# =============================================================================
# SECTION 2: Benefit (EB) segments
# =============================================================================
def _money_eb(kind: str, ins: str, plan_name: str, period_code: str, amount: Decimal) -> list[str]:
    """EB for a dollar limit: EB01 kind, EB02 IND (individual), EB03 30 (general plan benefit), EB04 insurance type,
    EB05 plan name, EB06 period (23 yearly, 24 used, 29 remaining), EB07 amount."""
    return ["EB", kind, "IND", "30", ins, plan_name, period_code, fmt_money(amount)]


def _limit_ebs(kind: str, ins: str, plan_name: str, annual: Decimal, used: Decimal) -> list[list[str]]:
    """Three EBs for one limit: the yearly amount, the amount used so far, and the amount remaining."""
    return [
        _money_eb(kind, ins, plan_name, "23", annual),
        _money_eb(kind, ins, plan_name, "24", used),
        _money_eb(kind, ins, plan_name, "29", annual - used),  # remaining = limit minus used
    ]


def _copay_ebs(plan: Plan, ins: str) -> list[list[str]]:
    """One EB (B = copay) per category with a copay. EB07 is the dollar fee; MSG names the category."""
    out: list[list[str]] = []
    for category, amount in plan.copays.items():
        out.append(["EB", "B", "IND", SERVICE_TYPE[category], ins, plan.name, "", fmt_money(amount)])
        out.append(["MSG", CATEGORY_NOTE[category]])
    return out


def _coinsurance_ebs(plan: Plan, ins: str) -> list[list[str]]:
    """EB (A = coinsurance) with EB08 as the fraction (0.20 = 20 percent).

    If the rule covers every category, one EB with service type 30 and
    "ALL SERVICES" is written. Otherwise one EB per category.
    """
    rate = f"{plan.coinsurance_rate:.2f}"
    if set(plan.coinsurance_applies_to) == ALL_CATEGORIES:
        return [["EB", "A", "IND", "30", ins, plan.name, "", "", rate], ["MSG", ALL_SERVICES_NOTE]]
    out: list[list[str]] = []
    for category in plan.coinsurance_applies_to:
        out.append(["EB", "A", "IND", SERVICE_TYPE[category], ins, plan.name, "", "", rate])
        out.append(["MSG", CATEGORY_NOTE[category]])
    return out


# =============================================================================
# SECTION 3: One whole 271 file
# =============================================================================
def build_271(scenario: Scenario, member: Member, control_number: int, delims: Delimiters) -> str:
    """Build the full 271 text for one member."""
    plan = scenario.plan(member.plan_id)
    acc = member.accumulators
    ins = INSURANCE_TYPE[plan.plan_id]
    year = scenario.payer.plan_year
    body: list[list[str]] = [
        ["BHT", "0022", "11", f"271{member.member_id[-6:]}", fmt_date(ELIGIBILITY_DATE), "1200"],  # BHT = start of the transaction
        ["HL", "1", "", "20", "1"],  # HL level 1, code 20 = information source (the payer)
        ["NM1", "PR", "2", scenario.payer.name, "", "", "", "", "PI", scenario.payer.payer_id],  # PR = payer; PI = payer ID
        ["HL", "2", "1", "21", "1"],  # level 2, code 21 = information receiver (who asked)
        ["NM1", "1P", "2", "MEMBER PORTAL", "", "", "", "", "FI", "999000001"],  # synthetic requester; FI = tax ID qualifier
        ["HL", "3", "2", "22", "0"],  # level 3, code 22 = subscriber (the member)
        ["NM1", "IL", "1", member.last_name, member.first_name, "", "", "", "MI", member.member_id],  # IL = insured; MI = member ID
        ["DMG", "D8", fmt_date(member.date_of_birth)],  # DMG02 = date of birth in CCYYMMDD
        # EB01 "1" = active coverage; the DTP*346 that follows gives the plan period as start-end (RD8 = range of dates).
        ["EB", "1", "IND", "30", ins, plan.name],
        ["DTP", "346", "RD8", f"{year}0101-{year}1231"],
        *_limit_ebs("C", ins, plan.name, plan.deductible, acc.deductible_used),
        *_limit_ebs("G", ins, plan.name, plan.oop_max, acc.oop_used),
        *_copay_ebs(plan, ins),
        *_coinsurance_ebs(plan, ins),
    ]
    return build_interchange(
        set_id="271", group_code="HB", version=VERSION_271, receiver_id="MEMBERPORTAL",
        file_date=ELIGIBILITY_DATE, control_number=control_number, body=body, delims=delims,
    )


def generate_271_files(scenario: Scenario, delims: Delimiters) -> dict[str, str]:
    """Build every 271 file. Returns {"271_GHP-SYN-100001.x12": "ISA*...", ...}."""
    return {
        f"271_{m.member_id}.x12": build_271(scenario, m, n, delims)
        for n, m in enumerate(scenario.members, start=1)
    }
