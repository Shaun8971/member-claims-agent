"""The phrase patterns the output guard blocks: promises and medical advice.

What it does: holds the regular expressions for the two content rules, so
they are easy to read, review, and extend.

Where it sits: Stage 9 of 9 (output guard), data for rules.py.

In: nothing. Out: two lists of compiled patterns.

Reading guide: `\\b` = word boundary, `(a|b)` = a or b, `(?!x)` = "not followed by x",
`\\w*` = rest of a word. Matching ignores case. The aim is to block statements
about what WILL happen (promises) and statements about what the member SHOULD do
medically (advice). Saying what the record LISTS is always allowed.

Talks to: rules.py.

Table of contents
  SECTION 1: Imports
  SECTION 2: Promise patterns
  SECTION 3: Medical advice patterns
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
import re


def _compile(*patterns: str) -> list[re.Pattern]:
    """Compile patterns ignoring case."""
    return [re.compile(p, re.IGNORECASE) for p in patterns]


# =============================================================================
# SECTION 2: Promise patterns (D2: never promise)
# =============================================================================
PROMISE_PATTERNS = _compile(
    r"\b(you|you'?ll|you\s+will)\s+(won'?t|will\s+not|not|never)\s+(be\s+|get\s+|receive\s+|owe\s+|have\s+to\s+pay)\w*",
    r"\bwon'?t\s+(be\s+)?(billed|charged|owe|responsible)\b",
    r"\b(will|would)\s+not\s+(be\s+)?(billed|charged|owe|responsible)\b",
    r"\byou\s+owe\s+(nothing|zero|no\s+money)\b",
    r"\bnothing\s+(more\s+)?(to\s+pay|owed)\b",
    r"(?<!n't )(?<!not )(?<!cannot )\bguarant\w+",  # "guaranteed" is a promise; "I can't guarantee" is a disclaimer
    r"\b(don'?t|do\s+not|no\s+need\s+to)\s+worry\b",
    r"\brest\s+assured\b",
    r"\bi\s+promise\b",
    r"\b(definitely|certainly|absolutely|surely)\s+(won'?t|will|is|are|be)\b",
    r"\byou('re|\s+are)\s+(all\s+set|good\s+to\s+go|in\s+the\s+clear|fine|safe)\b",
    r"\b(it|this|that)\s+will\s+be\s+(covered|paid|reimbursed|approved|refunded|fixed|corrected|resolved|overturned)\b",
    r"\byou('ll|\s+will)\s+(get|receive)\s+(a\s+)?(refund|reimbursement|bill|credit)\b",
    r"\b(the\s+)?(appeal|claim|denial)\s+will\s+(be\s+)?(approved|overturned|succeed|win|work)\b",
    r"\bit'?s\s+covered,?\s+so\b",
)

# =============================================================================
# SECTION 3: Medical advice patterns (D4: no medical advice)
# =============================================================================
MEDICAL_ADVICE_PATTERNS = _compile(
    r"(?<!whether )(?<!if )(?<!whether or not )\byou\s+should(n'?t)?\s+(?!call|contact|ask|talk|check\s+with|speak|reach|phone|bring|review)\w*\s*(take|stop|start|get|see|avoid|continue|skip|delay|have|do|go|use|try|rest)\b",
    r"(?<!whether )(?<!if )\byou\s+(shouldn'?t|should\s+not)\b",
    r"\bi\s+(would\s+|do\s+)?(recommend|suggest|advise)\s+(that\s+)?(you\s+)?(to\s+)?(take|get|stop|start|see|skip|avoid|continue|have|go|use|try|rest|wait|eat|drink|exercise|sleep)\b",
    r"\byou\s+(don'?t|do\s+not)\s+(really\s+)?need\s+(the|a|an|that|this)\s+(scan|surgery|treatment|procedure|medication|test|mri|x-?ray|injection|visit|follow-?up)\b",
    r"\b(it'?s|it\s+is)\s+(safe|fine|okay|ok|probably\s+fine|not\s+necessary|unnecessary)\s+to\s+(take|skip|delay|stop|wait|ignore)\b",
    r"\b(your|this|that)\s+(symptom|symptoms|pain|condition|result|results|scan)\s+(is|are|means?|sounds?|looks?|could\s+be|may\s+be|might\s+be|suggests?|indicates?)\b",
    r"\b\d+\s*(mg|mcg|milligrams?|ml|units)\b",
    r"\b(diagnos(is|ed)|prognosis)\b.{0,20}\b(is|are|means)\b",
)
