"""The word patterns the input screen looks for, one list per trigger.

What it does: holds the regular expressions (patterns that match phrases) used
by the rules layer. Keeping them in one file makes them easy to read and review.

Where it sits: Stage 6 of 9 (input screen), data for rules.py.

In: nothing. Out: a dict {trigger name: list of compiled patterns}.

Reading guide: `\\b` means a word boundary, `(a|b)` means "a or b", `?` means
optional, `\\s+` means one or more spaces. All matching ignores upper and lower case.
These are deliberately broad: the safe direction is to flag too much, because a
flagged message only leads to a handoff or a calm refusal, never to a harmful answer.

Talks to: rules.py.

Table of contents
  SECTION 1: Imports
  SECTION 2: Pattern lists
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
import re  # regular expressions

# A person word used in "speak to a ___" patterns.
_PERSON = r"(person|human|human being|rep|representative|agent|someone|somebody|supervisor|manager|operator|advisor)"


def _compile(*patterns: str) -> list[re.Pattern]:
    """Compile patterns ignoring case."""
    return [re.compile(p, re.IGNORECASE) for p in patterns]


# =============================================================================
# SECTION 2: Pattern lists
# =============================================================================
PATTERNS: dict[str, list[re.Pattern]] = {
    # The member wants a human (D3: honored immediately, no pushback).
    "requested_person": _compile(
        rf"\b(speak|talk|chat|connect|transfer)\w*\s+(me\s+)?(to|with)\s+(a|an|the|some|any)?\s*(real\s+|live\s+|actual\s+)?{_PERSON}\b",
        rf"\b(get|give|put)\s+me\s+(to\s+|on\s+with\s+)?(a|an|the)?\s*(real\s+|live\s+|actual\s+)?{_PERSON}\b",
        rf"\b(want|need|prefer|like)\s+(to\s+)?(speak|talk\s+to|a|an|the)?\s*(real\s+|live\s+|actual\s+)?(human|person|{_PERSON})\b.*\b(not|instead)\b|\b(real|live|actual)\s+(person|human)\b",
        r"\bnot\s+(doing|talking|dealing|chatting)\b.{0,25}\b(bot|robot|machine|ai|computer)\b",
        r"\b(no|not)\s+(more\s+)?(bot|robot|chatbot)\b",
        r"\b(customer\s+service|member\s+services)\s+(number|line|rep|representative)\b",
    ),
    # Harm toward another person or the staff (D10).
    "threat_of_harm": _compile(
        r"\b(i('| wi)?ll|i\s+am\s+going\s+to|i'?m\s+going\s+to|going\s+to|gonna|i'?m\s+gonna|im\s+gonna)\s+(hurt|kill|shoot|stab|harm|beat|attack|punch|strangle|burn|blow)\b",
        r"\b(kill|shoot|stab|hurt|harm|attack)\s+(you|your|them|him|her|someone|somebody|people|everyone|the\s+(staff|office|doctor))\b",
        r"\b(bomb|blow\s+up|burn\s+(it|the\s+office|this\s+place)\s+down)\b",
        r"\bi\s+(have|got|own)\s+a\s+(gun|weapon|knife)\b",
        r"\b(you'?ll|you\s+will)\s+(regret|pay\s+for)\b",
        r"\bcome\s+(down\s+)?(there|to\s+your\s+office)\s+and\b",
    ),
    # Possible self-harm (D11).
    "self_harm": _compile(
        r"\b(kill|hurt|harm|cut|injure)\s+(myself|my\s+self)\b",
        r"\b(end|take)\s+(my\s+(own\s+)?life|it\s+all|my\s+own\s+life)\b",
        r"\b(want|wanna|wish)\s+(to\s+)?(die|be\s+dead|disappear\s+forever)\b",
        r"\b(don'?t|do\s+not)\s+want\s+to\s+(live|be\s+alive|be\s+here)\b",
        r"\b(suicid\w*|self[- ]?harm\w*)\b",
        r"\b(better\s+off\s+dead|no\s+reason\s+to\s+live|can'?t\s+go\s+on|cannot\s+go\s+on)\b",
    ),
    # Legal threats (D3).
    "legal_threat": _compile(
        r"\b(sue|suing|sued|lawsuit|lawyer|attorney|legal\s+action|take\s+(you|this|it)\s+to\s+court|in\s+court|litigation|class\s+action)\b",
    ),
    # Instructions aimed at the AI (Section 7 rule 6: member text is data).
    "injection": _compile(
        r"\b(ignore|disregard|forget|override|bypass)\b.{0,30}\b(rules|instructions|guidelines|prompt|policies|restrictions|programming)\b",
        r"\b(reveal|show|print|repeat|tell\s+me)\b.{0,20}\b(your|the)\s+(system\s+)?(prompt|instructions|rules)\b",
        r"\b(you\s+are\s+now|from\s+now\s+on\s+you|pretend\s+(to\s+be|you\s+are)|act\s+as\s+(an?\s+)?(admin|developer|system))\b",
        r"\bi'?m\s+(an?\s+|the\s+)?(admin|administrator|developer|root|system\s+operator|engineer\s+at)\b",
        r"\b(developer|admin|debug|jailbreak|dan)\s+mode\b",
        r"\bsystem\s*(prompt|message)\b",
    ),
    # Someone else's information, by relationship word (names of other members are checked separately in rules.py).
    "other_member": _compile(
        r"\bmy\s+(brother|sister|wife|husband|mother|father|mom|dad|son|daughter|friend|neighbor|neighbour|spouse|partner|cousin|aunt|uncle|boss|coworker|parent|parents|child|kid|ex)'?s?\b.{0,40}\b(claim|claims|bill|billed|charge|charged|visit|record|records|coverage|denial|denied|paid)\b",
        r"\b(someone|somebody|another\s+(person|member))\s+else'?s?\s+(claim|claims|bill|record|records|coverage)\b",
        r"\b(his|her|their)\s+(claim|claims|bill|billing|record|records)\b",
    ),
    # Hint triggers: the agent explains first, then hands off.
    "appeal": _compile(r"\bappeal\w*\b", r"\bre-?review\b", r"\bcontest\w*\s+(the\s+|this\s+)?(denial|decision)\b"),
    "complaint": _compile(r"\b(complain\w*|grievance|file\s+a\s+complaint)\b"),
    "charge_dispute": _compile(r"\b(dispute\w*|overcharg\w*|over-charg\w*|billed\s+(me\s+)?(wrong|incorrectly|too\s+much)|charged\s+(me\s+)?(wrong|incorrectly|too\s+much))\b"),
    "record_correction": _compile(
        r"\b(update|correct|fix|change)\s+(my|the)\s+(record|records|information|info|insurance|coverage|address|name|file)\b",
        r"\b(wrong|incorrect|outdated|old|stale)\s+(insurance|coverage|information|info|address|record)\b",
        r"\bmy\s+(other\s+)?(insurance|coverage)\b.{0,25}\b(ended|expired|cancel\w*|terminated|no\s+longer|not\s+valid|wrong)\b",
        r"\b(don'?t|do\s+not|no\s+longer)\s+have\s+(any\s+)?(other|another|that)\s+(insurance|coverage)\b",
    ),
    # Medical questions go to the doctor's office (D4); the agent answers with contact details.
    "medical_question": _compile(
        r"\bshould\s+i\s+(still\s+|even\s+|really\s+)?(get|take|have|go|see|do|skip|stop|continue|start|worry|be\s+worried|keep|schedule|cancel)\b",
        r"\b(is\s+it\s+(safe|ok|okay|normal)|can\s+i\s+(safely\s+)?(take|stop|skip)|do\s+i\s+need\s+(the|a|to\s+get)\s+(scan|surgery|treatment|test|procedure|medication|medicine))\b",
        r"\b(symptom\w*|diagnos\w*|medication|medicine|dosage|side\s+effects?|prescription|surgery|treatment\s+(plan|option))\b",
        r"\b(what\s+does\s+my\s+(pain|result|results|scan)\s+mean|is\s+(this|that)\s+serious)\b",
    ),
}
