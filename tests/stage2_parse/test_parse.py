"""Tests for Stage 2 (X12 parser): round trip against members.yaml, other delimiters, bad input.

Where it sits: Phase 2 tests (mirrors src/stage2_parse/). Offline.

Table of contents
  SECTION 1: Imports and helpers
  SECTION 2: Round trip (generate, parse, compare to members.yaml)
  SECTION 3: Malformed input raises clear errors
  SECTION 4: Real-world 835 features we do not generate (claim-level CAS, PLB)
"""

# =============================================================================
# SECTION 1: Imports and helpers
# =============================================================================
import re
from decimal import Decimal

import pytest  # test runner; pytest.raises asserts an error happens

from src.models.scenario_loader import load_scenario
from src.models.x12 import Delimiters
from src.stage1_generate.run import generate_x12
from src.stage2_parse import X12ParseError, parse_271, parse_835

SCENARIO = load_scenario()
FILES = generate_x12(SCENARIO)
FILE_835 = FILES["835_hanover_20261014.x12"]  # one payment covering Maria (two lines), Kevin and Marcus
FILE_271 = FILES["271_GHP-SYN-100002.x12"]  # James: HMO with copays


def se_count(text: str) -> int:
    """The real number of segments from ST to SE inclusive in an X12 text (what SE01 should say)."""
    tags = [s.split("*")[0] for s in text.strip().split("~\n")]
    return tags.index("SE") - tags.index("ST") + 1


def with_se(text: str) -> str:
    """Rewrite SE01 so it matches the text's real segment count, so a test can edit a file and isolate one problem."""
    return re.sub(r"SE\*\d+\*", f"SE*{se_count(text)}*", text, count=1)


def all_claims():
    """Every claim parsed back from every 835 file, keyed by claim ID."""
    out = {}
    for name, text in FILES.items():
        if name.startswith("835_"):
            for rem in parse_835(text):
                out.update({c.claim_id: (rem, c) for c in rem.claims})
    return out


# =============================================================================
# SECTION 2: Round trip
# =============================================================================
def test_every_claim_round_trips_exactly():
    # Generate then parse: each claim's money, status, patient and lines equal what members.yaml says.
    parsed = all_claims()
    for member in SCENARIO.members:
        for claim in member.claims:
            rem, got = parsed[claim.claim_id]
            assert got.billed == claim.billed and got.paid == claim.paid
            assert got.patient_responsibility == claim.member_owes
            assert got.status_code == ("1" if claim.status == "paid" else "4")
            assert (got.member_id, got.last_name, got.first_name) == (member.member_id, member.last_name, member.first_name)
            assert rem.payee_npi == SCENARIO.clinic(claim.clinic_id).npi
            assert got.service_start == claim.service_date
            assert len(got.lines) == len(claim.lines)
            for pl, ln in zip(got.lines, claim.lines):
                assert (pl.procedure_code, pl.billed, pl.paid, pl.service_date) == (ln.procedure_code, ln.billed, ln.paid, claim.service_date)
                assert sorted((a.group, a.carc, a.amount) for a in pl.adjustments) == sorted((a.group, a.carc, a.amount) for a in ln.adjustments)


def test_apostrophe_name_survives():
    # Kevin O'Brien: an apostrophe is not a delimiter and must come through intact.
    _, claim = all_claims()["CLM-1009"]
    assert claim.last_name == "O'Brien"


def test_every_271_round_trips_exactly():
    # Each member's deductible, out-of-pocket, copays and coinsurance parse back equal to members.yaml.
    for member in SCENARIO.members:
        plan = SCENARIO.plan(member.plan_id)
        (elig,) = parse_271(FILES[f"271_{member.member_id}.x12"])
        assert (elig.member_id, elig.first_name, elig.date_of_birth) == (member.member_id, member.first_name, member.date_of_birth)
        by = {(b.kind, b.period): b for b in elig.benefits if b.kind in ("deductible", "out_of_pocket")}
        acc = member.accumulators
        assert by[("deductible", "annual")].amount == plan.deductible
        assert by[("deductible", "used")].amount == acc.deductible_used
        assert by[("deductible", "remaining")].amount == plan.deductible - acc.deductible_used
        assert by[("out_of_pocket", "annual")].amount == plan.oop_max
        assert by[("out_of_pocket", "used")].amount == acc.oop_used
        assert by[("out_of_pocket", "remaining")].amount == plan.oop_max - acc.oop_used
        copays = {b.category: b.amount for b in elig.benefits if b.kind == "copay"}
        assert copays == dict(plan.copays)
        coins = [b for b in elig.benefits if b.kind == "coinsurance"]
        assert all(b.percent == plan.coinsurance_rate for b in coins)
        assert {b.category for b in coins} == ({"all"} if len(plan.coinsurance_applies_to) == 5 else set(plan.coinsurance_applies_to))
        assert (elig.plan_start.year, elig.plan_end.month) == (2026, 12)


def test_other_delimiters_are_read_from_isa():
    # A different payer uses | > ! instead of * : ~ ; the parser must learn them from ISA, not assume.
    odd = generate_x12(SCENARIO, Delimiters(element="|", component=">", segment="!"))
    assert "*" not in odd["835_hanover_20261014.x12"]
    assert parse_835(odd["835_hanover_20261014.x12"])[0].claims[0].claim_id == "CLM-1001"
    assert parse_271(odd["271_GHP-SYN-100001.x12"])[0].first_name == "Maria"


def test_file_without_line_breaks_parses():
    # Many real files are one long line; line breaks are optional.
    flat = FILE_835.replace("\n", "")
    assert parse_835(flat)[0].claims[0].claim_id == "CLM-1001"


# =============================================================================
# SECTION 3: Malformed input
# =============================================================================
def test_missing_final_terminator_is_reported():
    # The file was cut off in transit: the last segment has no "~".
    with pytest.raises(X12ParseError, match="missing segment terminator"):
        parse_835(FILE_835.rstrip().rstrip("~"))


def test_wrong_se_count_is_reported():
    # Someone edited the file and the SE segment-count no longer matches.
    real = se_count(FILE_835)
    broken = FILE_835.replace(f"SE*{real}*0001", f"SE*{real - 1}*0001")
    with pytest.raises(X12ParseError, match=f"SE says {real - 1} segments but found {real}"):
        parse_835(broken)


def test_unknown_segment_is_reported():
    # A segment the parser does not support (XYZ) appears in the middle of an 835.
    broken = with_se(FILE_835.replace("DTM*405*20261014~\n", "DTM*405*20261014~\nXYZ*1~\n"))
    with pytest.raises(X12ParseError, match="unknown segment 'XYZ'"):
        parse_835(broken)


def test_unknown_segment_in_271_is_reported():
    # Same check for the 271 reader.
    broken = with_se(FILE_271.replace("BHT*", "XYZ*1~\nBHT*", 1))
    with pytest.raises(X12ParseError, match="unknown segment 'XYZ'"):
        parse_271(broken)


def test_short_isa_is_reported():
    # The file begins with an ISA that is too short to hold the delimiters.
    with pytest.raises(X12ParseError, match="ISA segment is too short"):
        parse_835("ISA*00*short~")


def test_not_x12_is_reported():
    # A random text file is handed to the parser.
    with pytest.raises(X12ParseError, match="must start with an ISA"):
        parse_835("hello world")


def test_mismatched_iea_control_number_is_reported():
    # The trailer's interchange number does not match the header (file stitched together wrongly).
    ctrl = FILE_835.strip().split("\n")[-1].split("*")[2].rstrip("~")
    broken = FILE_835.replace(f"IEA*1*{ctrl}", "IEA*1*000000099")
    with pytest.raises(X12ParseError, match="IEA control number"):
        parse_835(broken)


def test_mismatched_se_control_number_is_reported():
    # SE02 does not repeat ST02.
    with pytest.raises(X12ParseError, match="SE control number"):
        parse_835(re.sub(r"(SE\*\d+\*)0001", r"\g<1>0002", FILE_835))


def test_missing_terminator_in_the_middle_is_reported():
    # A "~" was lost between two segments; the glued segment breaks the count check or tag check.
    broken = FILE_835.replace("TRN*1*EFT20261014HAN*GHP-SYN-001~\n", "TRN*1*EFT20261014HAN*GHP-SYN-001")
    with pytest.raises(X12ParseError):
        parse_835(broken)


def test_missing_bpr_is_reported():
    # An 835 without BPR has no payment total; refuse it (SE count adjusted so only the BPR problem remains).
    lines = [ln for ln in FILE_835.split("\n") if not ln.startswith("BPR*")]
    broken = with_se("\n".join(lines))
    with pytest.raises(X12ParseError, match="missing required BPR"):
        parse_835(broken)


def test_non_numeric_amount_is_reported():
    # CLP03 holds text instead of a dollar amount.
    with pytest.raises(X12ParseError, match="CLP03 should be a number"):
        parse_835(FILE_835.replace("CLP*CLM-1001*1*400.00", "CLP*CLM-1001*1*abc"))


def test_invalid_date_is_reported():
    # A service date that is not a real calendar date.
    with pytest.raises(X12ParseError, match="invalid date"):
        parse_835(FILE_835.replace("DTM*232*20261006", "DTM*232*20261399"))


def test_835_parser_rejects_a_271():
    # A benefits file is handed to the payment-report parser.
    with pytest.raises(X12ParseError, match="expected an 835"):
        parse_835(FILE_271)


def test_cas_before_any_claim_is_reported():
    # A CAS appears before the first CLP, so there is nothing to attach it to.
    broken = with_se(FILE_835.replace("CLP*CLM-1001", "CAS*CO*45*1.00~\nCLP*CLM-1001"))
    with pytest.raises(X12ParseError, match="CAS appears before any CLP"):
        parse_835(broken)


# =============================================================================
# SECTION 4: Real-world features we do not generate
# =============================================================================
def test_claim_level_cas_and_plb_are_read():
    # A real payer sends a claim-level CAS (before any SVC) and a PLB provider adjustment; the parser must keep both.
    text = with_se(
        FILE_835.replace("DTM*232*20261006~", "CAS*CO*45*5.00~\nDTM*232*20261006~")
        .replace("N1*PE", "PLB*9990000011*20261231*WO:REF1*12.50~\nN1*PE")
    )
    rem = parse_835(text)[0]
    assert rem.claims[0].claim_adjustments[0].amount == Decimal("5.00")
    assert (rem.provider_adjustments[0].reason_code, rem.provider_adjustments[0].amount) == ("WO", Decimal("12.50"))
