"""Tests for src/handoff: the package (D9), priority (D10, D11), queue file, card.

Where it sits: Phase 5 tests. Offline.

Table of contents
  SECTION 1: Imports
  SECTION 2: Tests
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
import json

import pytest  # test runner

from src.handoff import create_handoff
from src.handoff.builder import queue_path


def make(reason, **kw):
    """Create a handoff with sensible defaults for a test."""
    return create_handoff(member_id="GHP-SYN-100004", claim_ids=["CLM-1004", "CLM-1004"], question="I want to appeal",
                          agent_said=["a", "b", "c", "d"], reason=reason, note="wants appeal", **kw)


# =============================================================================
# SECTION 2: Tests
# =============================================================================
def test_package_has_everything_a_rep_needs():
    # D9: member ID, claim IDs, the member's own words, what the agent said, reason, priority.
    p = make("appeal").package
    assert (p.member_id, p.claim_ids, p.question, p.reason, p.priority) == ("GHP-SYN-100004", ["CLM-1004"], "I want to appeal", "appeal", "NORMAL")
    assert p.agent_said == ["b", "c", "d"] and p.handoff_id.startswith("HO-")


@pytest.mark.parametrize("reason,title", [("threat_of_harm", "URGENT: threat of harm"), ("self_harm", "URGENT: possible self-harm")])
def test_threat_and_self_harm_are_urgent_with_urgent_title(reason, title):
    # D10 and D11: urgent priority and the title starts with URGENT.
    card = make(reason)
    assert card.priority == "URGENT" and card.title == title


@pytest.mark.parametrize("reason", ["appeal", "complaint", "requested_person", "legal_threat", "other_member_claims", "record_correction"])
def test_other_reasons_are_normal_priority(reason):
    # Only threat and self-harm are urgent; the spec defines no other priority.
    assert make(reason).priority == "NORMAL"


def test_handoff_is_appended_to_the_queue_file():
    # The local queue file gets one JSON line per handoff.
    make("appeal"), make("complaint")
    lines = queue_path().read_text().splitlines()
    assert [json.loads(l)["reason"] for l in lines] == ["appeal", "complaint"]


def test_unknown_reason_is_refused():
    # Only the reasons in D3 exist.
    with pytest.raises(ValueError):
        make("because")
