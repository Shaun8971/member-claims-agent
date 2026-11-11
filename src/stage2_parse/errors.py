"""The one error type the parser raises, with a plain-language message.

What it does: defines `X12ParseError`, so callers can catch parser problems
without catching unrelated bugs.

Where it sits: Stage 2 of 9 (X12 parser), shared by tokenizer.py, envelope.py,
reader_835.py and reader_271.py.

In: a message and optionally the segment number. Out: an exception.

Talks to: every other file in src/stage2_parse/.

Table of contents
  SECTION 1: X12ParseError
"""


# =============================================================================
# SECTION 1: X12ParseError
# =============================================================================
class X12ParseError(ValueError):
    """Raised when X12 text is malformed. The message names the segment number and tag when known.

    Example: X12ParseError("SE says 12 segments but found 13", segment=20, tag="SE")
             -> "segment 20 (SE): SE says 12 segments but found 13"
    """

    def __init__(self, message: str, segment: int | None = None, tag: str | None = None):
        where = f"segment {segment} ({tag}): " if segment is not None else ""
        super().__init__(where + message)
