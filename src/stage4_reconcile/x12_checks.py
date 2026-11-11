"""Reconciliation checks that look only at the parsed X12: claims balance and payments add up.

What it does: check (a) every claim's money balances, and check (b) every
835's payment total equals the sum of its claim payments.

Where it sits: Stage 4 of 9 (reconcile).

In: parsed 835 remittances. Out: two `CheckResult`s.

Talks to: src/models/x12.py (input), report.py (output type).

Table of contents
  SECTION 1: Imports
  SECTION 2: Check (a): each claim balances
  SECTION 3: Check (b): payment total equals claim payments
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from decimal import Decimal

from src.models.x12 import X12Remittance
from src.stage4_reconcile.report import CheckResult

ZERO = Decimal("0.00")


# =============================================================================
# SECTION 2: Check (a)
# =============================================================================
def check_claims_balance(remittances: list[X12Remittance]) -> CheckResult:
    """For every claim: line billed and paid add up to CLP03 and CLP04, each line balances, and CLP05 equals the PR total.

    The balance rule: billed minus all adjustments equals paid. Money must
    never appear or vanish between what was charged and what was paid.
    """
    problems, count = [], 0
    for rem in remittances:
        for c in rem.claims:
            count += 1
            line_billed = sum((ln.billed for ln in c.lines), ZERO)
            line_paid = sum((ln.paid for ln in c.lines), ZERO)
            if line_billed != c.billed:  # CLP03 vs the SVC02 amounts
                problems.append(f"{c.claim_id}: CLP03 billed {c.billed} but lines add to {line_billed}")
            if line_paid != c.paid:  # CLP04 vs the SVC03 amounts
                problems.append(f"{c.claim_id}: CLP04 paid {c.paid} but lines add to {line_paid}")
            for i, ln in enumerate(c.lines, start=1):
                adj = sum((a.amount for a in ln.adjustments), ZERO)
                if ln.billed - adj != ln.paid:
                    problems.append(f"{c.claim_id} line {i}: billed {ln.billed} - adjustments {adj} != paid {ln.paid}")
            claim_adj = sum((a.amount for a in c.claim_adjustments), ZERO)  # claim-level CAS, if any
            all_adj = claim_adj + sum((a.amount for ln in c.lines for a in ln.adjustments), ZERO)
            if c.billed - all_adj != c.paid:
                problems.append(f"{c.claim_id}: billed {c.billed} - all adjustments {all_adj} != paid {c.paid}")
            pr = sum((a.amount for ln in c.lines for a in ln.adjustments if a.group == "PR"), ZERO) + sum(
                (a.amount for a in c.claim_adjustments if a.group == "PR"), ZERO
            )
            if pr != c.patient_responsibility:  # CLP05 must equal the PR amounts
                problems.append(f"{c.claim_id}: CLP05 patient responsibility {c.patient_responsibility} but PR adjustments add to {pr}")
    return CheckResult(name="a. Each claim balances", compared=count, mismatches=problems)


# =============================================================================
# SECTION 3: Check (b)
# =============================================================================
def check_payment_totals(remittances: list[X12Remittance]) -> CheckResult:
    """For every 835: BPR02 (payment total) equals the sum of CLP04 (claim payments)."""
    problems = []
    for rem in remittances:
        total = sum((c.paid for c in rem.claims), ZERO)
        if rem.payment_total != total:
            problems.append(f"payment {rem.trace_number}: BPR02 total {rem.payment_total} but claims add to {total}")
    return CheckResult(name="b. Payment total equals claim payments", compared=len(remittances), mismatches=problems)
