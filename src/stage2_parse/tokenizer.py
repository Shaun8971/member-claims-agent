"""Generic X12 tokenizer: finds the file's punctuation in ISA, then splits the text into segments.

What it does: reads the three delimiter characters out of the ISA header
(instead of assuming `*`, `:`, `~`) and returns the file as a list of Segments.

Where it sits: Stage 2 of 9 (X12 parser), the first step. Works for any X12
file, 835 or 271.

In: the raw file text. Out: (Delimiters, list of Segment).

Talks to: src/models/x12.py (Segment, Delimiters), errors.py, and envelope.py
(which checks the headers and counts on the result).

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: Reading the delimiters from ISA
  SECTION 3: Splitting text into segments
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
import re  # regular expressions; used to check a segment tag looks like a tag

from src.models.x12 import Delimiters, Segment
from src.stage2_parse.errors import X12ParseError

# The ISA segment has fixed-width fields, so it is always exactly 106 characters
# including its terminator. This fixed width is what lets us find the delimiters
# before knowing them: element separator = char 4 (index 3), component separator
# = char 105 (index 104, ISA16), segment terminator = char 106 (index 105).
ISA_LENGTH = 106

# ISA has 16 elements, so it contains exactly 16 element separators.
ISA_ELEMENT_COUNT = 16

# A segment tag is 2 or 3 capital letters or digits (CLP, SVC, N1, ST, ...).
TAG_PATTERN = re.compile(r"^[A-Z0-9]{2,3}$")


# =============================================================================
# SECTION 2: Reading the delimiters from ISA
# =============================================================================
def read_delimiters(text: str) -> Delimiters:
    """Return the file's delimiters, read from the fixed-width ISA header.

    Raises X12ParseError if the file does not start with a complete ISA.
    Example: text starting "ISA*00*..." ending "...*:~" -> Delimiters("*", ":", "~").
    """
    if not text.startswith("ISA"):
        raise X12ParseError("file must start with an ISA segment")
    if len(text) < ISA_LENGTH:
        raise X12ParseError(f"ISA segment is too short ({len(text)} characters, needs {ISA_LENGTH})", 1, "ISA")
    element = text[3]  # the character right after "ISA" is the element separator
    if text[:ISA_LENGTH].count(element) != ISA_ELEMENT_COUNT:
        raise X12ParseError("ISA does not have 16 elements of the required width", 1, "ISA")
    return Delimiters(element=element, component=text[104], segment=text[105])


# =============================================================================
# SECTION 3: Splitting text into segments
# =============================================================================
def tokenize(text: str) -> tuple[Delimiters, list[Segment]]:
    """Split a whole X12 file into Segments.

    Steps: read delimiters from ISA, cut the text at every segment terminator,
    drop line breaks between segments, split each piece into tag and elements.

    Raises X12ParseError if the final segment has no terminator (a cut-off
    file) or a tag looks wrong.
    """
    text = text.lstrip("﻿ \r\n\t")  # a byte-order mark or blank lines before ISA are harmless
    delims = read_delimiters(text)
    pieces = text.split(delims.segment)
    trailing = pieces.pop()  # whatever follows the last terminator; must be only whitespace
    if trailing.strip():
        raise X12ParseError(f"missing segment terminator {delims.segment!r} at end of file (text after the last one: {trailing.strip()[:20]!r})")
    segments: list[Segment] = []
    for number, piece in enumerate(pieces, start=1):
        # ISA keeps its padding spaces (they are data); other segments lose line breaks around them.
        cleaned = piece if number == 1 else piece.strip("\r\n")
        parts = cleaned.split(delims.element)
        tag = parts[0]
        if not TAG_PATTERN.match(tag):
            raise X12ParseError(f"invalid segment tag {tag[:20]!r} (is a terminator missing before it?)", number)
        segments.append(Segment(tag=tag, elements=tuple(parts[1:]), index=number, component_separator=delims.component))
    return delims, segments
