"""Translation accuracy: compares X12 against FHIR field by field, plus hand-written spot checks.

What it does: counts every field the mapper had to carry from X12 into FHIR
(claim totals, each line's amounts, every adjustment, benefit amounts, patient
and provider links) and reports how many match. The expected values are worked
out here from the parsed X12, not copied from the mapper.

Where it sits: Phase 8 engineering gate "translation accuracy" (must be 100%).

In: parsed 835s, parsed 271s, a `FhirSet` (preferably read back from HAPI).
Out: (matched, total, mismatches) and spot-check results.

Talks to: src/models/x12.py, src/models/fhir_set.py, src/models/fhir_codes.py, eval/case_models.py.

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: Field-by-field comparison
  SECTION 3: Hand-written spot checks
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
from collections import Counter
from decimal import Decimal

from eval.case_models import TranslationCase
from src.models.fhir_codes import clinic_org_id, patient_id
from src.models.fhir_set import FhirSet
from src.models.scenario import Scenario
from src.models.x12 import X12Eligibility, X12Remittance

ZERO = Decimal("0")


def _d(money: dict | None) -> Decimal:
    """FHIR Money to Decimal (zero if missing)."""
    return Decimal(str(money["value"])) if money else ZERO


def _typed(entries: list[dict]) -> dict[str, Decimal]:
    """Typed amounts (no reason) by category code."""
    return {e["category"]["coding"][0]["code"]: _d(e["amount"]) for e in entries if "reason" not in e}


# =============================================================================
# SECTION 2: Field-by-field comparison
# =============================================================================
class _Tally:
    """Counts compared fields and remembers the ones that differ."""

    def __init__(self) -> None:
        self.total, self.mismatches = 0, []

    def check(self, label: str, expected, actual) -> None:
        """Compare one field."""
        self.total += 1
        if expected != actual:
            self.mismatches.append(f"{label}: X12 {expected} but FHIR {actual}")


def field_accuracy(s: Scenario, remittances: list[X12Remittance], eligibilities: list[X12Eligibility], fhir: FhirSet) -> tuple[int, int, list[str]]:
    """Return (fields matched, fields compared, mismatch descriptions) for the whole X12 to FHIR translation."""
    t = _Tally()
    clinics = {c.npi: c for c in s.clinics}
    eobs = {next(i["value"] for i in e["identifier"] if i["system"].endswith("/claim-id")): e for e in fhir.of_type("ExplanationOfBenefit")}
    for rem in remittances:
        for c in rem.claims:
            eob, label = eobs.get(c.claim_id), c.claim_id
            if eob is None:
                t.check(f"{label} exists", True, False)
                continue
            denied = c.status_code == "4"
            t.check(f"{label} patient", f"Patient/{patient_id(c.member_id)}", eob["patient"]["reference"])
            t.check(f"{label} provider", f"Organization/{clinic_org_id(clinics[rem.payee_npi].clinic_id)}", eob["provider"]["reference"])
            t.check(f"{label} payment", c.paid, _d(eob["payment"]["amount"]))
            t.check(f"{label} payment date", rem.payment_date.isoformat(), eob["payment"]["date"])
            t.check(f"{label} disposition", "Denied" if denied else "Processed", eob["disposition"])
            t.check(f"{label} item count", len(c.lines), len(eob["item"]))
            for n, (line, item) in enumerate(zip(c.lines, eob["item"]), start=1):
                amounts = _typed(item["adjudication"])
                co45 = sum((a.amount for a in line.adjustments if (a.group, a.carc) == ("CO", "45")), ZERO)
                pr = lambda carc: sum((a.amount for a in line.adjustments if (a.group, a.carc) == ("PR", carc)), ZERO)  # noqa: E731
                for name, want in [("submitted", line.billed), ("eligible", ZERO if denied else line.billed - co45), ("benefit", line.paid),
                                   ("deductible", pr("1")), ("coinsurance", pr("2")), ("copay", pr("3"))]:
                    t.check(f"{label} item {n} {name}", want, amounts.get(name, ZERO))
                t.check(f"{label} item {n} procedure code", line.procedure_code, item["productOrService"]["coding"][0]["code"])
                t.check(f"{label} item {n} service date", line.service_date.isoformat() if line.service_date else None, item.get("servicedDate"))
                got = Counter((e["category"]["coding"][0]["code"], e["reason"]["coding"][0]["code"], _d(e["amount"])) for e in item["adjudication"] if "reason" in e)
                for adj in line.adjustments:
                    t.check(f"{label} item {n} reason {adj.group}-{adj.carc}", True, got[(adj.group, adj.carc, adj.amount)] >= 1)
            totals = _typed(eob["total"])
            t.check(f"{label} total submitted", c.billed, totals.get("submitted"))
            t.check(f"{label} total benefit", c.paid, totals.get("benefit"))
            t.check(f"{label} total member liability", sum((a.amount for ln in c.lines for a in ln.adjustments if a.group == "PR"), ZERO), totals.get("memberliability"))
    cers = {cer["patient"]["reference"]: cer for cer in fhir.of_type("CoverageEligibilityResponse")}
    for e in eligibilities:
        cer, label = cers.get(f"Patient/{patient_id(e.member_id)}"), e.member_id
        if cer is None:
            t.check(f"{label} CER exists", True, False)
            continue
        t.check(f"{label} in force", True, cer["insurance"][0]["inforce"])
        by_type = {b["type"]["coding"][0]["code"]: b for b in cer["insurance"][0]["item"][0]["benefit"]}
        for kind, cost in [("deductible", "deductible"), ("out_of_pocket", "out-of-pocket-max")]:
            x = {b.period: b.amount for b in e.benefits if b.kind == kind}
            t.check(f"{label} {cost} allowed", x["annual"], _d(by_type[cost]["allowedMoney"]))
            t.check(f"{label} {cost} used", x["used"], _d(by_type[cost]["usedMoney"]))
            t.check(f"{label} {cost} remaining", x["remaining"], _d(by_type[cost]["allowedMoney"]) - _d(by_type[cost]["usedMoney"]))
        copays = {b.category: b.amount for b in e.benefits if b.kind == "copay"}
        got_copays = {i["category"]["coding"][1]["code"]: _d(b["allowedMoney"]) for i in cer["insurance"][0]["item"] for b in i["benefit"] if b["type"]["coding"][0]["code"] == "copay"}
        for cat, amount in copays.items():
            t.check(f"{label} copay {cat}", amount, got_copays.get(cat))
        for b in (b for b in e.benefits if b.kind == "coinsurance"):
            got = [x["allowedString"] for i in cer["insurance"][0]["item"] if i["category"]["coding"][1]["code"] == (b.category or "all") for x in i["benefit"] if x["type"]["coding"][0]["code"] == "coinsurance"]
            t.check(f"{label} coinsurance {b.category}", f"{(b.percent * 100).normalize():f}%", got[0] if got else None)
    return t.total - len(t.mismatches), t.total, t.mismatches


# =============================================================================
# SECTION 3: Hand-written spot checks
# =============================================================================
def run_spot_checks(cases: list[TranslationCase], fhir: FhirSet) -> list[tuple[str, bool, str]]:
    """Check each hand-written expectation against the EOB in `fhir`. Returns (case id, passed, problem text)."""
    out = []
    for case in cases:
        eob = fhir.get("ExplanationOfBenefit", f"eob-{case.claim}")
        if eob is None:
            out.append((case.id, False, "EOB not found"))
            continue
        totals = _typed(eob["total"])
        want = {"submitted": case.billed, "eligible": case.allowed, "benefit": case.paid, "memberliability": case.member_share}
        problems = [f"{k} {totals.get(k)} != {v}" for k, v in want.items() if totals.get(k) != Decimal(str(v))]
        got = Counter((e["category"]["coding"][0]["code"], e["reason"]["coding"][0]["code"], _d(e["amount"])) for i in eob["item"] for e in i["adjudication"] if "reason" in e)
        for group, carc, amount in case.reasons:
            if got[(group, str(carc), Decimal(str(amount)))] < 1:
                problems.append(f"missing reason {group}-{carc} {amount}")
        out.append((case.id, not problems, "; ".join(problems)))
    return out
