"""Checks the X12 envelope (ISA/GS/ST ... SE/GE/IEA) and cuts the file into transactions.

What it does: confirms the headers and trailers match (control numbers and
segment counts) and hands back each transaction's own segments.

Where it sits: Stage 2 of 9 (X12 parser), step 2, right after the tokenizer.

In: the list of Segments from tokenize(). Out: a list of `Transaction`.

Background: an X12 file is nested boxes. ISA...IEA is the interchange (the
whole file). GS...GE is a functional group. ST...SE is one transaction (one 835
or one 271). Each trailer repeats its header's control number and counts what
it holds, so a cut-off or edited file is detected.

Talks to: tokenizer.py (input), reader_835.py and reader_271.py (consumers).

Table of contents
  SECTION 1: Imports and the Transaction type
  SECTION 2: Splitting and validating the envelope
"""

# =============================================================================
# SECTION 1: Imports and the Transaction type
# =============================================================================
from dataclasses import dataclass

from src.models.x12 import Segment
from src.stage2_parse.errors import X12ParseError


@dataclass(frozen=True)
class Transaction:
    """One ST...SE transaction.

    Fields:
        set_id: ST01, the kind of transaction ("835" or "271").
        control_number: ST02.
        segments: the segments strictly between ST and SE (the transaction's content).
        segment_count: SE01, the count the file claims and we verified.
    """

    set_id: str
    control_number: str
    segments: list[Segment]
    segment_count: int


# =============================================================================
# SECTION 2: Splitting and validating the envelope
# =============================================================================
def split_transactions(segments: list[Segment]) -> list[Transaction]:
    """Validate ISA/IEA, GS/GE and ST/SE pairs and return the transactions inside.

    Checks: the file starts with ISA and ends with IEA; IEA02 equals ISA13;
    GE02 equals GS06; SE02 equals ST02; SE01 equals the real number of
    segments from ST to SE inclusive. Raises X12ParseError on any mismatch.
    """
    if not segments or segments[0].tag != "ISA":
        raise X12ParseError("file must start with ISA")
    last = segments[-1]
    if last.tag != "IEA":
        raise X12ParseError("file must end with IEA (is it cut off?)", last.index, last.tag)
    if last.get(2) != segments[0].get(13):  # IEA02 must repeat ISA13
        raise X12ParseError(f"IEA control number {last.get(2)!r} does not match ISA13 {segments[0].get(13)!r}", last.index, "IEA")

    transactions: list[Transaction] = []
    group: Segment | None = None  # the open GS, if any
    group_tx_count = 0  # how many transactions the open group holds
    open_st: Segment | None = None  # the open ST, if any
    body: list[Segment] = []
    for seg in segments[1:-1]:
        if seg.tag == "GS":
            if group is not None or open_st is not None:
                raise X12ParseError("GS inside another GS or ST", seg.index, "GS")
            group, group_tx_count = seg, 0
        elif seg.tag == "GE":
            if group is None or open_st is not None:
                raise X12ParseError("GE without a matching open GS", seg.index, "GE")
            if seg.get(2) != group.get(6):  # GE02 must repeat GS06
                raise X12ParseError(f"GE control number {seg.get(2)!r} does not match GS06 {group.get(6)!r}", seg.index, "GE")
            if seg.get(1) != str(group_tx_count):  # GE01 = number of transactions in the group
                raise X12ParseError(f"GE says {seg.get(1)} transactions but the group has {group_tx_count}", seg.index, "GE")
            group = None
        elif seg.tag == "ST":
            if group is None or open_st is not None:
                raise X12ParseError("ST must be inside a GS group and not inside another ST", seg.index, "ST")
            open_st, body = seg, []
        elif seg.tag == "SE":
            if open_st is None:
                raise X12ParseError("SE without a matching ST", seg.index, "SE")
            transactions.append(_close_transaction(open_st, seg, body))
            group_tx_count += 1
            open_st = None
        elif open_st is not None:
            body.append(seg)
        else:
            raise X12ParseError("segment found outside any ST...SE transaction", seg.index, seg.tag)
    if open_st is not None or group is not None:
        raise X12ParseError("file ended with an open ST or GS (missing SE or GE)")
    return transactions


def _close_transaction(st: Segment, se: Segment, body: list[Segment]) -> Transaction:
    """Check one ST/SE pair (control number and count) and build the Transaction."""
    if se.get(2) != st.get(2):  # SE02 must repeat ST02
        raise X12ParseError(f"SE control number {se.get(2)!r} does not match ST02 {st.get(2)!r}", se.index, "SE")
    actual = len(body) + 2  # body plus the ST and SE themselves
    if se.get(1) != str(actual):  # SE01 = segments from ST to SE inclusive
        raise X12ParseError(f"SE says {se.get(1)} segments but found {actual}", se.index, "SE")
    return Transaction(set_id=st.get(1), control_number=st.get(2), segments=body, segment_count=actual)
