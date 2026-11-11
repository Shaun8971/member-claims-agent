"""Stage 4 entry point: runs all four reconciliation checks and returns one report.

What it does: (a) claims balance, (b) payment totals, (c) claims match EOBs,
(d) 271s match eligibility responses.

Where it sits: Stage 4 of 9 (reconcile). Called after Stage 3 on the local
mapping, and again in Stage 5 on the copy read back from HAPI.

In: parsed 835s, parsed 271s, a `FhirSet`. Out: a `ReconciliationReport`.

Talks to: x12_checks.py, fhir_checks.py, report.py.

Table of contents
  SECTION 1: Imports
  SECTION 2: reconcile
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from src.models.fhir_set import FhirSet
from src.models.x12 import X12Eligibility, X12Remittance
from src.stage4_reconcile.fhir_checks import check_claims_vs_eobs, check_eligibility_vs_cer
from src.stage4_reconcile.report import ReconciliationReport
from src.stage4_reconcile.x12_checks import check_claims_balance, check_payment_totals


# =============================================================================
# SECTION 2: reconcile
# =============================================================================
def reconcile(
    remittances: list[X12Remittance], eligibilities: list[X12Eligibility], fhir: FhirSet, source: str = "local mapping"
) -> ReconciliationReport:
    """Run checks (a) to (d). `source` labels the report ("local mapping" or "HAPI server copy")."""
    return ReconciliationReport(
        source=source,
        checks=[
            check_claims_balance(remittances),
            check_payment_totals(remittances),
            check_claims_vs_eobs(remittances, fhir),
            check_eligibility_vs_cer(eligibilities, fhir),
        ],
    )
