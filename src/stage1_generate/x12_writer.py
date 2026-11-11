"""Low-level X12 text writer: builds segments and wraps them in the ISA/GS/ST envelope.

What it does: turns lists of values into correctly punctuated X12 text, and
adds the header and trailer segments with the right counts and control numbers.

Where it sits: Stage 1 of 9 (X12 generator), the bottom layer used by
gen_835.py and gen_271.py.

In: segments as lists of strings, for example ["CLP", "CLM-1001", "1", "400.00"].
Out: one string of X12 text.

Talks to: src/models/x12.py (Delimiters). The parser (Stage 2) reads this output.

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: Money and date formatting
  SECTION 3: Building one segment
  SECTION 4: Wrapping segments in an envelope (ISA, GS, ST ... SE, GE, IEA)
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
from datetime import date
from decimal import Decimal

from src.models.x12 import Delimiters

# Fixed ID the payer uses as sender in every file. Synthetic. ISA06 is padded to 15 characters.
SENDER_ID = "GRANITEHP"

# Marks the interchange as TEST data. In real X12, ISA15 "T" means test, "P" production.
# Always "T" here because everything is synthetic. Changing it to "P" would be wrong.
USAGE_INDICATOR = "T"


# =============================================================================
# SECTION 2: Money and date formatting
# =============================================================================
def fmt_money(value: Decimal) -> str:
    """Write dollars with two decimals, e.g. Decimal("130") -> "130.00"."""
    return f"{value:.2f}"


def fmt_date(value: date) -> str:
    """Write a date as CCYYMMDD (the X12 D8 format), e.g. 2026-10-20 -> "20261020"."""
    return value.strftime("%Y%m%d")


# =============================================================================
# SECTION 3: Building one segment
# =============================================================================
def build_segment(parts: list[str], delims: Delimiters) -> str:
    """Join a tag and its elements into one segment string ending with the terminator.

    Trailing empty elements are dropped (X12 allows that). A value that contains
    one of the file's delimiter characters would corrupt the file, so it is refused.

    Example: build_segment(["SVC", "HC:99213", "220.00", "0.00", "", "1"], d)
             -> "SVC*HC:99213*220.00*0.00**1~"
    """
    for value in parts:
        if any(ch and ch in value for ch in (delims.element, delims.segment)):
            raise ValueError(f"value {value!r} contains an X12 delimiter character")
    trimmed = list(parts)
    while len(trimmed) > 1 and trimmed[-1] == "":
        trimmed.pop()
    return delims.element.join(trimmed) + delims.segment


# =============================================================================
# SECTION 4: Wrapping segments in an envelope
# =============================================================================
def build_interchange(
    *,
    set_id: str,  # ST01: "835" or "271"
    group_code: str,  # GS01: "HP" for 835, "HB" for 271
    version: str,  # GS08 and ST03: the implementation guide version ID, e.g. "005010X221A1"
    receiver_id: str,  # who the file is addressed to (ISA08, GS03)
    file_date: date,  # date stamped in ISA09 and GS04 (we pass a fixed date so output is repeatable)
    control_number: int,  # ISA13 and IEA02: unique number for this file
    body: list[list[str]],  # the transaction's own segments, WITHOUT ST and SE
    delims: Delimiters,
) -> str:
    """Return a complete X12 file: ISA, GS, ST, body, SE, GE, IEA, one segment per line.

    The counts are computed here, not typed by hand: SE01 = number of segments
    from ST to SE inclusive, GE01 = 1 transaction in the group, IEA01 = 1 group.
    """
    ctrl9 = str(control_number).zfill(9)  # ISA13 must be exactly 9 digits
    st_ctrl = "0001"  # ST02: transaction control number (one transaction per file)
    e = delims.element
    isa = e.join(
        [
            "ISA",
            "00", " " * 10,  # ISA01/02: no authorization info
            "00", " " * 10,  # ISA03/04: no security info
            "ZZ", SENDER_ID.ljust(15),  # ISA05/06: sender qualifier and ID (padded to 15)
            "ZZ", receiver_id.ljust(15),  # ISA07/08: receiver qualifier and ID (padded to 15)
            file_date.strftime("%y%m%d"),  # ISA09: date as YYMMDD (2-digit year, as the format requires)
            "1200",  # ISA10: time HHMM (fixed, so reruns give identical files)
            "^",  # ISA11: repetition separator
            "00501",  # ISA12: interchange version 5010
            ctrl9,  # ISA13: interchange control number
            "0",  # ISA14: no acknowledgement requested
            USAGE_INDICATOR,  # ISA15: T = test data
            delims.component,  # ISA16: THE component separator (this is where the parser learns it)
        ]
    ) + delims.segment
    segments = [
        isa,
        build_segment(["GS", group_code, SENDER_ID, receiver_id, fmt_date(file_date), "1200", "1", "X", version], delims),
        build_segment(["ST", set_id, st_ctrl, version], delims),
        *[build_segment(seg, delims) for seg in body],
        # SE01 counts ST through SE inclusive: body segments + ST + SE
        build_segment(["SE", str(len(body) + 2), st_ctrl], delims),
        build_segment(["GE", "1", "1"], delims),  # GE01: 1 transaction set; GE02 matches GS06 ("1")
        build_segment(["IEA", "1", ctrl9], delims),  # IEA01: 1 group; IEA02 matches ISA13
    ]
    return "\n".join(segments) + "\n"
