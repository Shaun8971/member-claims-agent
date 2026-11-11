"""Reads X12 271 benefit answers into `X12Eligibility` objects.

What it does: walks the segments of each 271 transaction (BHT, HL, NM1, DMG,
DTP, EB, MSG) and collects the member, the plan period and every benefit
(deductible, out-of-pocket, copay, coinsurance) with used and remaining amounts.

Where it sits: Stage 2 of 9 (X12 parser), the 271 reader.

In: X12 text. Out: a list of `X12Eligibility` (one per transaction).

Talks to: tokenizer.py and envelope.py (framing), fields.py (typed values),
src/models/x12.py (output shapes and the shared note/category tables).

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: Segment handlers
  SECTION 3: parse_271 (public entry point)
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
from decimal import Decimal

from src.models.x12 import ALL_SERVICES_NOTE, EB_KIND, EB_PERIOD, NOTE_CATEGORY, Segment, X12Benefit, X12Eligibility
from src.stage2_parse.envelope import Transaction, split_transactions
from src.stage2_parse.errors import X12ParseError
from src.stage2_parse.fields import day, money, parse_day, text
from src.stage2_parse.tokenizer import tokenize

# Segments a 271 in this project may contain. Anything else is an error.
KNOWN_271 = {"BHT", "HL", "NM1", "DMG", "DTP", "EB", "MSG"}


# =============================================================================
# SECTION 2: Segment handlers
# =============================================================================
def _benefit_from_eb(seg: Segment) -> dict:
    """Turn one EB segment into a dict of benefit fields (the MSG note is added later)."""
    code = text(seg, 1)  # EB01
    if code not in EB_KIND:
        raise X12ParseError(f"EB01 {code!r} is not a benefit kind this project understands", seg.index, "EB")
    period_code = seg.get(6)  # EB06
    if period_code and period_code not in EB_PERIOD:
        raise X12ParseError(f"EB06 {period_code!r} is not a known period qualifier", seg.index, "EB")
    return dict(
        kind=EB_KIND[code],
        coverage_level=seg.get(2),  # EB02
        service_type=seg.get(3),  # EB03
        insurance_type=seg.get(4),  # EB04
        plan_name=seg.get(5),  # EB05
        period=EB_PERIOD.get(period_code),
        amount=money(seg, 7, required=False),  # EB07: dollars
        percent=money(seg, 8, required=False),  # EB08: fraction such as 0.20
        note="",
    )


def _category_from_note(note: str) -> str | None:
    """Map MSG text back to a category name, "all" for ALL SERVICES, or None if there is no note."""
    if not note:
        return None
    if note == ALL_SERVICES_NOTE:
        return "all"
    if note not in NOTE_CATEGORY:
        raise X12ParseError(f"MSG text {note!r} is not a known service category")
    return NOTE_CATEGORY[note]


def _read_271(tx: Transaction) -> X12Eligibility:
    """Read all segments of one 271 transaction."""
    info: dict = {"payer_name": "", "date_of_birth": None, "plan_start": None, "plan_end": None}
    benefits: list[dict] = []
    for seg in tx.segments:
        if seg.tag not in KNOWN_271:
            raise X12ParseError(f"unknown segment {seg.tag!r} for a 271", seg.index, seg.tag)
        if seg.tag == "NM1" and seg.get(1) == "PR":  # PR = payer
            info["payer_name"] = seg.get(3)  # NM103
        elif seg.tag == "NM1" and seg.get(1) == "IL":  # IL = the insured member
            info.update(last_name=seg.get(3), first_name=seg.get(4), member_id=text(seg, 9))  # NM103, NM104, NM109
        elif seg.tag == "DMG":
            info["date_of_birth"] = day(seg, 2)  # DMG02: date of birth
        elif seg.tag == "DTP" and seg.get(1) == "346":  # 346 = plan begin; DTP03 is "start-end" (RD8)
            start, _, end = text(seg, 3).partition("-")
            info["plan_start"], info["plan_end"] = parse_day(start, seg), parse_day(end or start, seg)
        elif seg.tag == "EB":
            benefits.append(_benefit_from_eb(seg))
        elif seg.tag == "MSG":
            if not benefits:
                raise X12ParseError("MSG appears before any EB", seg.index, "MSG")
            benefits[-1]["note"] = text(seg, 1)  # MSG01: our category text
    for field in ("member_id", "last_name", "first_name"):
        if field not in info:
            raise X12ParseError("271 is missing the NM1*IL (insured member) segment")
    return X12Eligibility(
        control_number=tx.control_number,
        benefits=[X12Benefit(**b, category=_category_from_note(b["note"])) for b in benefits],
        segment_count=tx.segment_count,
        **info,
    )


# =============================================================================
# SECTION 3: parse_271
# =============================================================================
def parse_271(raw_text: str) -> list[X12Eligibility]:
    """Parse a 271 file into one `X12Eligibility` per transaction.

    Raises X12ParseError for broken framing, an unknown segment, a wrong
    transaction type, or a missing member segment.
    """
    _, segments = tokenize(raw_text)
    results = []
    for tx in split_transactions(segments):
        if tx.set_id != "271":
            raise X12ParseError(f"expected a 271 transaction but found {tx.set_id!r}")
        results.append(_read_271(tx))
    return results
