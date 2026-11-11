"""Small helpers that turn one X12 element into a typed value (money, date) with clear errors.

What it does: parses element text such as "130.00" or "20261020" and, when
the text is bad, raises an error that names the segment and element.

Where it sits: Stage 2 of 9 (X12 parser), used by reader_835.py and reader_271.py.

In: a Segment and an element number. Out: Decimal, date, or str.

Talks to: src/models/x12.py (Segment), errors.py.

Table of contents
  SECTION 1: Imports
  SECTION 2: Field parsers
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from src.models.x12 import Segment
from src.stage2_parse.errors import X12ParseError


# =============================================================================
# SECTION 2: Field parsers
# =============================================================================
def money(seg: Segment, n: int, *, required: bool = True) -> Decimal | None:
    """Read element `n` as dollars. Missing gives an error if `required`, else None.

    Example: CLP04 "130.00" -> Decimal("130.00"); "abc" -> X12ParseError.
    """
    raw = seg.get(n)
    if raw == "":
        if required:
            raise X12ParseError(f"{seg.tag}{n:02d} (an amount) is missing", seg.index, seg.tag)
        return None
    try:
        return Decimal(raw)
    except InvalidOperation:
        raise X12ParseError(f"{seg.tag}{n:02d} should be a number but is {raw!r}", seg.index, seg.tag) from None


def text(seg: Segment, n: int, *, required: bool = True) -> str:
    """Read element `n` as text. Raises if it is empty and `required`."""
    raw = seg.get(n)
    if raw == "" and required:
        raise X12ParseError(f"{seg.tag}{n:02d} is missing", seg.index, seg.tag)
    return raw


def day(seg: Segment, n: int, *, required: bool = True) -> date | None:
    """Read element `n` as a CCYYMMDD date, e.g. "20261020" -> date(2026, 10, 20)."""
    raw = seg.get(n)
    if raw == "":
        if required:
            raise X12ParseError(f"{seg.tag}{n:02d} (a date) is missing", seg.index, seg.tag)
        return None
    return parse_day(raw, seg)


def parse_day(raw: str, seg: Segment) -> date:
    """Convert an 8-digit CCYYMMDD string to a date; raise a clear error if it is not one."""
    try:
        return datetime.strptime(raw, "%Y%m%d").date()
    except ValueError:
        raise X12ParseError(f"{seg.tag} has an invalid date {raw!r} (expected CCYYMMDD)", seg.index, seg.tag) from None
