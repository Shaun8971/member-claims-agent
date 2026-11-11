"""Builds X12 835 payment reports (one per clinic payment) from the scenario.

What it does: for each clinic and payment date in members.yaml, writes one 835
file that lists every claim paid in that payment, possibly for several members.

Where it sits: Stage 1 of 9 (X12 generator).

In: a validated `Scenario`. Out: a dict of {file name: X12 text}.

Talks to: src/models/scenario.py (input data), src/stage1_generate/x12_writer.py
(punctuation and envelope), and Stage 2 (src/stage2_parse/) which reads these files.

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: Grouping claims into payments
  SECTION 3: Segments for one claim (CLP, NM1, DTM, SVC, CAS)
  SECTION 4: One whole 835 file
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
from collections import defaultdict
from datetime import date
from decimal import Decimal

from src.models.scenario import Claim, Member, Scenario
from src.models.x12 import Delimiters
from src.stage1_generate.x12_writer import build_interchange, fmt_date, fmt_money

# 835 implementation guide version ID (public identifier of the 5010 835 layout).
VERSION_835 = "005010X221A1"

# CLP02 claim status codes: 1 = processed as primary payer, 4 = denied.
STATUS_CODE = {"paid": "1", "denied": "4"}

# CLP06 claim filing indicator by plan: HM = HMO, CI = commercial insurance (our choice for the HDHP).
FILING_CODE = {"core_hmo": "HM", "saver_hdhp": "CI"}


# =============================================================================
# SECTION 2: Grouping claims into payments
# =============================================================================
def group_into_payments(scenario: Scenario) -> dict[tuple[str, date], list[tuple[Member, Claim]]]:
    """Group every claim by (clinic, payment date): one group becomes one 835 file.

    Why: a real payer sends one payment per clinic per day covering many
    patients. Returns groups in a stable order so file numbering never changes.
    """
    groups: dict[tuple[str, date], list[tuple[Member, Claim]]] = defaultdict(list)
    for member in scenario.members:
        for claim in member.claims:
            groups[(claim.clinic_id, claim.payment_date)].append((member, claim))
    return dict(sorted(groups.items(), key=lambda kv: (kv[0][1], kv[0][0])))


# =============================================================================
# SECTION 3: Segments for one claim
# =============================================================================
def _cas_segments(adjustments, delims: Delimiters) -> list[list[str]]:
    """Make one CAS segment per group code, packing that group's reasons into triples.

    CAS01 = group code; then repeating (reason, amount, quantity) triples:
    CAS02 reason1, CAS03 amount1, CAS04 quantity1 (blank), CAS05 reason2, ...
    Example: PR-1 $150 and PR-2 $10 -> ["CAS","PR","1","150.00","","2","10.00"]
    """
    by_group: dict[str, list] = defaultdict(list)
    for adj in adjustments:
        by_group[adj.group].append(adj)
    segments = []
    for group, items in by_group.items():
        seg = ["CAS", group]
        for adj in items:
            seg += [adj.carc, fmt_money(adj.amount), ""]  # "" = quantity, unused
        segments.append(seg[:-1] if seg[-1] == "" else seg)
    return segments


def _claim_segments(plan_id: str, member: Member, claim: Claim, delims: Delimiters) -> list[list[str]]:
    """All segments for one claim: CLP, patient NM1, dates, then each service line with its CAS."""
    seg = [
        [
            "CLP",
            claim.claim_id,  # CLP01: the clinic's claim number
            STATUS_CODE[claim.status],  # CLP02: 1 processed, 4 denied
            fmt_money(claim.billed),  # CLP03: total charge
            fmt_money(claim.paid),  # CLP04: amount the payer paid
            fmt_money(claim.member_owes),  # CLP05: patient responsibility (sum of PR adjustments)
            FILING_CODE[plan_id],  # CLP06: kind of coverage
            "ICN" + claim.claim_id[4:],  # CLP07: payer's own control number, e.g. ICN1001
        ],
        # NM1*QC = the patient. NM103 last name, NM104 first name, NM108 "MI" = member ID follows, NM109 = the ID.
        ["NM1", "QC", "1", member.last_name, member.first_name, "", "", "", "MI", member.member_id],
        ["DTM", "232", fmt_date(claim.service_date)],  # 232 = claim period start
        ["DTM", "233", fmt_date(claim.service_date)],  # 233 = claim period end (same day: one-day visits)
    ]
    for line in claim.lines:
        seg.append(
            [
                "SVC",
                f"HC{delims.component}{line.procedure_code}",  # SVC01: "HC" (procedure code) + code, a composite
                fmt_money(line.billed),  # SVC02: line charge
                fmt_money(line.paid),  # SVC03: line payment
                "",  # SVC04: unused
                "1",  # SVC05: units of service
            ]
        )
        seg.append(["DTM", "472", fmt_date(claim.service_date)])  # 472 = service date for this line
        seg += _cas_segments(line.adjustments, delims)
    return seg


# =============================================================================
# SECTION 4: One whole 835 file
# =============================================================================
def build_835(scenario: Scenario, clinic_id: str, pay_date: date, items: list[tuple[Member, Claim]],
              control_number: int, delims: Delimiters) -> str:
    """Build the full 835 text for one clinic payment."""
    clinic = scenario.clinic(clinic_id)
    total = sum((c.paid for _, c in items), Decimal("0.00"))
    # BPR (financial information): BPR01 I = payment with remittance, H = notification only (nothing paid).
    # BPR04 is the method: CHK = check; NON = no payment. BPR16 is the payment date (BPR05..BPR15 left blank).
    handling, method = ("I", "CHK") if total > 0 else ("H", "NON")
    body: list[list[str]] = [
        ["BPR", handling, fmt_money(total), "C", method] + [""] * 11 + [fmt_date(pay_date)],
        ["TRN", "1", f"EFT{fmt_date(pay_date)}{clinic_id[:3].upper()}", scenario.payer.payer_id],  # TRN02 = trace number
        ["DTM", "405", fmt_date(pay_date)],  # 405 = production date
        ["N1", "PR", scenario.payer.name, "XV", scenario.payer.payer_id],  # PR = payer; XV = payer ID qualifier
        ["N1", "PE", clinic.name, "XX", clinic.npi],  # PE = payee (the clinic); XX = NPI qualifier
    ]
    for member, claim in items:
        body += _claim_segments(member.plan_id, member, claim, delims)
    return build_interchange(
        set_id="835", group_code="HP", version=VERSION_835, receiver_id=clinic_id.upper(),
        file_date=pay_date, control_number=control_number, body=body, delims=delims,
    )


def generate_835_files(scenario: Scenario, delims: Delimiters) -> dict[str, str]:
    """Build every 835 file. Returns {"835_hanover_20261020.x12": "ISA*...", ...}."""
    files: dict[str, str] = {}
    for n, ((clinic_id, pay_date), items) in enumerate(group_into_payments(scenario).items(), start=1):
        name = f"835_{clinic_id}_{fmt_date(pay_date)}.x12"
        files[name] = build_835(scenario, clinic_id, pay_date, items, n, delims)
    return files
