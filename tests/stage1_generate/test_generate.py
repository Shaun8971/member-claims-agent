"""Tests for Stage 1 (X12 generator): file layout, envelope counts, determinism.

Where it sits: Phase 2 tests (mirrors src/stage1_generate/). Offline.

Table of contents
  SECTION 1: Imports and fixtures
  SECTION 2: Generator tests
"""

# =============================================================================
# SECTION 1: Imports and fixtures
# =============================================================================
from decimal import Decimal

import pytest  # test runner

from src.models.scenario_loader import load_scenario
from src.models.x12 import Delimiters
from src.stage1_generate.run import generate_x12, write_x12_files
from src.stage1_generate.x12_writer import build_segment
from src.stage2_parse import parse_835


@pytest.fixture(scope="module")
def scenario():
    """The real synthetic scenario, loaded once for this file."""
    return load_scenario()


# =============================================================================
# SECTION 2: Generator tests
# =============================================================================
def test_one_271_per_member_and_one_835_per_clinic_payment(scenario):
    # The clinic receives one payment report per payment date; every member gets one benefits answer.
    files = generate_x12(scenario)
    assert sum(n.startswith("271_") for n in files) == 10
    pairs = {(c.clinic_id, c.payment_date) for m in scenario.members for c in m.claims}
    assert sum(n.startswith("835_") for n in files) == len(pairs)


def test_an_835_can_cover_several_members(scenario):
    # A clinic payment covers different members at once, as real payers batch payments (spec: "covering several members").
    multi = 0
    for name, text in generate_x12(scenario).items():
        if name.startswith("835_"):
            members = {c.member_id for r in parse_835(text) for c in r.claims}
            multi += len(members) >= 2
    assert multi >= 3


def test_isa_is_exactly_106_characters_and_marked_test(scenario):
    # ISA is fixed width (106 chars with terminator) and flagged T (test data) because everything is synthetic.
    for name, text in generate_x12(scenario).items():
        isa = text.split("\n")[0]
        assert len(isa) == 106, name
        assert isa.split("*")[15] == "T", name


def test_se_count_and_control_numbers_are_correct_in_every_file(scenario):
    # SE01 counts ST..SE, SE02 repeats ST02, IEA02 repeats ISA13, in every generated file.
    for name, text in generate_x12(scenario).items():
        segs = [s for s in text.strip().split("~\n")]
        tags = [s.split("*")[0] for s in segs]
        st, se = tags.index("ST"), tags.index("SE")
        assert segs[se].split("*")[1] == str(se - st + 1), name
        assert segs[0].split("*")[13] == segs[-1].rstrip("~").split("*")[2], name


def test_generation_is_repeatable(scenario):
    # Running the generator twice gives byte-identical files (no clock or randomness inside).
    assert generate_x12(scenario) == generate_x12(scenario)


def test_835_payment_total_equals_sum_of_claim_payments(scenario):
    # BPR02 (payment total) must equal the sum of CLP04 (claim payments) in the same file.
    for name, text in generate_x12(scenario).items():
        if name.startswith("835_"):
            for rem in parse_835(text):
                assert rem.payment_total == sum((c.paid for c in rem.claims), Decimal("0.00")), name


def test_delimiter_in_a_value_is_refused():
    # A clinic name containing "*" would corrupt the file, so the writer refuses it.
    with pytest.raises(ValueError, match="delimiter"):
        build_segment(["N1", "PE", "Bad*Name"], Delimiters())


def test_write_creates_files_and_cleans_old_ones(scenario, tmp_path):
    # Files land in the chosen folder; a stale .x12 file from an earlier run is removed, other files are left alone.
    (tmp_path / "stale.x12").write_text("old")
    (tmp_path / "notes.txt").write_text("keep")
    paths = write_x12_files(scenario, tmp_path)
    assert len(paths) == 16 and not (tmp_path / "stale.x12").exists() and (tmp_path / "notes.txt").exists()
