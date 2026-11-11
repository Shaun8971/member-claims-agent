"""Tests for src/models/reference.py and the reference/*.yaml files.

Where it sits: Phase 1 tests (mirrors src/models/). Offline.

Table of contents
  SECTION 1: Imports
  SECTION 2: Reference files cover the data
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
import re

from src.models.reference import REFERENCE_DIR, load_adjustment_reference, load_glossary
from src.models.scenario_loader import load_scenario


# =============================================================================
# SECTION 2: Reference files cover the data
# =============================================================================
def test_every_code_used_in_members_is_explained():
    # The agent must be able to explain every group and reason code that appears in any claim.
    ref = load_adjustment_reference()
    for m in load_scenario().members:
        for c in m.claims:
            for ln in c.lines:
                for a in ln.adjustments:
                    assert a.group in ref.group_codes, f"{c.claim_id}: group {a.group} unexplained"
                    assert a.carc in ref.codes, f"{c.claim_id}: CARC {a.carc} unexplained"


def test_no_unused_codes_in_reference_file():
    # The spec says "only the codes the data uses": nothing extra should sneak in.
    used = {a.carc for m in load_scenario().members for c in m.claims for ln in c.lines for a in ln.adjustments}
    assert set(load_adjustment_reference().codes) == used


def test_glossary_has_the_core_terms_and_finds_aliases():
    # A member types "co-pay" or "EOB" and the lookup still finds the right entry.
    g = load_glossary()
    for word in ["deductible", "copay", "coinsurance", "allowed amount", "out-of-pocket maximum", "in-network"]:
        assert g.find(word) is not None, word
    assert g.find("Co-Pay").term == "copay"
    assert g.find("EOB").term == "explanation of benefits"
    assert g.find("unicorn") is None


def test_reference_text_has_no_em_dashes():
    # CLAUDE.md: no em dashes in docs or UI text; reference text is shown to members.
    for name in ["adjustment_codes.yaml", "glossary.yaml"]:
        assert "—" not in (REFERENCE_DIR / name).read_text(encoding="utf-8")


def test_definitions_are_short_plain_sentences():
    # About a 6th-grade level: rough guard that no definition is a wall of text or full of long words.
    for t in load_glossary().terms:
        words = re.findall(r"[A-Za-z']+", t.definition)
        assert len(words) <= 60, t.term
        long_words = [w for w in words if len(w) > 14]
        assert not long_words, (t.term, long_words)
