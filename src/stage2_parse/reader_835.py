"""Reads X12 835 payment reports into `X12Remittance` objects.

What it does: walks the segments of each 835 transaction (BPR, TRN, DTM, N1,
CLP, NM1, SVC, CAS, PLB) and builds clean Python objects, raising a clear
error for an unknown segment or a missing required part.

Where it sits: Stage 2 of 9 (X12 parser), the 835 reader.

In: X12 text. Out: a list of `X12Remittance` (one per transaction in the file).

Talks to: tokenizer.py and envelope.py (framing), fields.py (typed values),
src/models/x12.py (output shapes). Stage 3 and Stage 4 consume the output.

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: The reader class (one method per segment kind)
  SECTION 3: parse_835 (public entry point)
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
from datetime import date
from decimal import Decimal

from src.models.x12 import (
    Segment,
    X12Adjustment,
    X12Claim,
    X12ProviderAdjustment,
    X12Remittance,
    X12ServiceLine,
)
from src.stage2_parse.envelope import Transaction, split_transactions
from src.stage2_parse.errors import X12ParseError
from src.stage2_parse.fields import day, money, parse_day, text
from src.stage2_parse.tokenizer import tokenize

# Segments an 835 in this project may contain. Anything else is an error, so a
# typo or unsupported segment is noticed instead of silently skipped.
KNOWN_835 = {"BPR", "TRN", "DTM", "N1", "CLP", "NM1", "SVC", "CAS", "PLB"}


# =============================================================================
# SECTION 2: The reader class
# =============================================================================
class _Reader835:
    """Keeps track of where we are (current claim and service line) while reading one 835."""

    def __init__(self, tx: Transaction):
        self.tx = tx
        self.header: dict = {}  # values collected from BPR, TRN, N1
        self.claims: list[dict] = []  # claims being built (dicts; frozen models are made at the end)
        self.provider_adjustments: list[X12ProviderAdjustment] = []

    # ---- helpers -----------------------------------------------------------
    @property
    def claim(self) -> dict | None:
        """The claim currently being read (the latest CLP), or None before the first CLP."""
        return self.claims[-1] if self.claims else None

    def _need_claim(self, seg: Segment) -> dict:
        """Return the current claim or raise: NM1*QC, SVC and CAS only make sense inside a CLP."""
        if self.claim is None:
            raise X12ParseError(f"{seg.tag} appears before any CLP claim", seg.index, seg.tag)
        return self.claim

    # ---- header segments ---------------------------------------------------
    def bpr(self, seg: Segment) -> None:
        """BPR = financial information: handling code, total, method, payment date."""
        self.header.update(
            handling_code=text(seg, 1),  # BPR01
            payment_total=money(seg, 2),  # BPR02: total money in this payment
            payment_method=text(seg, 4),  # BPR04: CHK, ACH or NON
            payment_date=day(seg, 16),  # BPR16: payment date
        )

    def trn(self, seg: Segment) -> None:
        """TRN = trace number: TRN02 is the payment's reference."""
        self.header["trace_number"] = text(seg, 2)

    def n1(self, seg: Segment) -> None:
        """N1 = name loop start. N101 "PR" is the payer, "PE" the payee (clinic)."""
        who = seg.get(1)
        if who == "PR":
            self.header.update(payer_name=text(seg, 2), payer_id=seg.get(4))  # N102 name, N104 ID
        elif who == "PE":
            self.header.update(payee_name=text(seg, 2), payee_npi=seg.get(4))

    def plb(self, seg: Segment) -> None:
        """PLB = provider-level adjustment. Elements from 3 on come in pairs: reason, amount.

        PLB03 looks like "WO:ref"; only the part before the component separator is the reason code.
        """
        n = 3
        while seg.get(n):
            self.provider_adjustments.append(X12ProviderAdjustment(reason_code=seg.components(n)[0], amount=money(seg, n + 1)))
            n += 2

    # ---- dates -------------------------------------------------------------
    def dtm(self, seg: Segment) -> None:
        """DTM = date. 232/233 = claim period start/end, 472 = service line date, 405 = production date (ignored)."""
        qualifier = seg.get(1)
        value = parse_day(text(seg, 2), seg)  # DTM02: the date
        if qualifier in ("232", "233"):
            self._need_claim(seg)["service_start" if qualifier == "232" else "service_end"] = value
        elif qualifier == "472":
            claim = self._need_claim(seg)
            if not claim["lines"]:
                raise X12ParseError("DTM*472 (service date) appears before any SVC", seg.index, "DTM")
            claim["lines"][-1]["service_date"] = value

    # ---- claim segments ----------------------------------------------------
    def clp(self, seg: Segment) -> None:
        """CLP = claim payment: ID, status, billed, paid, patient responsibility, filing code, payer number."""
        self.claims.append(
            dict(
                claim_id=text(seg, 1),  # CLP01
                status_code=text(seg, 2),  # CLP02: 1 processed, 4 denied
                billed=money(seg, 3),  # CLP03
                paid=money(seg, 4),  # CLP04
                patient_responsibility=money(seg, 5, required=False) or Decimal("0.00"),  # CLP05
                filing_code=seg.get(6),  # CLP06
                payer_claim_number=seg.get(7),  # CLP07
                member_id="", last_name="", first_name="",
                service_start=None, service_end=None,
                claim_adjustments=[], lines=[],
            )
        )

    def nm1(self, seg: Segment) -> None:
        """NM1 = name. Only NM1*QC (the patient) is used: NM103 last name, NM104 first, NM109 member ID."""
        if seg.get(1) == "QC":
            claim = self._need_claim(seg)
            claim.update(last_name=seg.get(3), first_name=seg.get(4), member_id=seg.get(9))

    def svc(self, seg: Segment) -> None:
        """SVC = service line. SVC01 is a composite like "HC:99213" (code type : code)."""
        parts = seg.components(1)
        if len(parts) < 2 or not parts[1]:
            raise X12ParseError(f"SVC01 should look like HC{seg.component_separator}99213 but is {seg.get(1)!r}", seg.index, "SVC")
        units = seg.get(5)
        self._need_claim(seg)["lines"].append(
            dict(
                procedure_code=parts[1],
                billed=money(seg, 2),  # SVC02
                paid=money(seg, 3),  # SVC03
                units=int(units) if units.isdigit() else 1,  # SVC05
                service_date=None,
                adjustments=[],
            )
        )

    def cas(self, seg: Segment) -> None:
        """CAS = claim adjustment: group code, then repeating (reason, amount, quantity) triples.

        Attaches to the latest SVC line if there is one, otherwise to the claim itself.
        """
        group = text(seg, 1)  # CAS01: CO, PR or OA
        adjustments = []
        for first in (2, 5, 8, 11, 14, 17):  # up to six triples; the reason code starts each one
            if not seg.get(first):
                break
            adjustments.append(X12Adjustment(group=group, carc=seg.get(first), amount=money(seg, first + 1)))
        if not adjustments:
            raise X12ParseError("CAS has no reason code and amount", seg.index, "CAS")
        claim = self._need_claim(seg)
        target = claim["lines"][-1]["adjustments"] if claim["lines"] else claim["claim_adjustments"]
        target.extend(adjustments)

    # ---- assembly ----------------------------------------------------------
    def build(self) -> X12Remittance:
        """Check that the required header parts were present and build the final object."""
        for needed, segment in [("payment_total", "BPR"), ("trace_number", "TRN"), ("payer_name", "N1*PR"), ("payee_name", "N1*PE")]:
            if needed not in self.header:
                raise X12ParseError(f"835 is missing required {segment} segment")
        claims = [
            X12Claim(**{**c, "lines": [X12ServiceLine(**ln) for ln in c["lines"]]})
            for c in self.claims
        ]
        return X12Remittance(
            control_number=self.tx.control_number,
            claims=claims,
            provider_adjustments=self.provider_adjustments,
            segment_count=self.tx.segment_count,
            **{"payer_id": "", "payee_npi": "", **self.header},
        )


# =============================================================================
# SECTION 3: parse_835
# =============================================================================
def parse_835(raw_text: str) -> list[X12Remittance]:
    """Parse an 835 file into one `X12Remittance` per transaction.

    Args:
        raw_text: the whole file as text.
    Returns: list of X12Remittance (our files hold one each).
    Raises: X12ParseError for broken framing, an unknown segment, a wrong
        transaction type, or missing required parts.
    """
    _, segments = tokenize(raw_text)
    results = []
    for tx in split_transactions(segments):
        if tx.set_id != "835":
            raise X12ParseError(f"expected an 835 transaction but found {tx.set_id!r}")
        reader = _Reader835(tx)
        for seg in tx.segments:
            if seg.tag not in KNOWN_835:
                raise X12ParseError(f"unknown segment {seg.tag!r} for an 835", seg.index, seg.tag)
            getattr(reader, seg.tag.lower())(seg)  # dispatch: tag "CLP" runs reader.clp(seg)
        results.append(reader.build())
    return results
