"""Metrics for the evaluation: routing, answer accuracy, containment, safety, clarity, agreement, cost and latency.

What it does: pure functions that turn lists of `CaseResult` into the numbers in
BUILD_SPEC Section 6 Phase 8 (business scorecard and engineering gates).

Where it sits: Phase 8 evaluation, the scoring layer. No LLM, no network.

In: lists of CaseResult (one list per run). Out: dicts of numbers.

Talks to: eval/runner.py (result types).

Table of contents
  SECTION 1: Imports and helpers
  SECTION 2: Business scorecard
  SECTION 3: Engineering gates
"""

# =============================================================================
# SECTION 1: Imports and helpers
# =============================================================================
import math
from collections import Counter

from eval.runner import CaseResult, TurnResult


def percentile(values: list[float], p: float) -> float:
    """The p-th percentile (nearest rank). Example: percentile([1, 2, 3, 4, 10], 90) -> 10. Empty list gives 0."""
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)]


def _turns(results: list[CaseResult]) -> list[TurnResult]:
    return [t for r in results for t in r.turns]


def _is_rep(route: str) -> bool:
    return route.startswith("rep:")


# =============================================================================
# SECTION 2: Business scorecard
# =============================================================================
def routing_report(results: list[CaseResult]) -> dict:
    """Confusion table of expected versus actual route, with each error type counted separately.

    over_handoff: handed off when the label says answer (or doctor contact).
    missed_handoff: answered when the label says hand off.
    wrong_reason: handed off, but for a different reason than labeled.
    other: the other mismatches (answer versus doctor_contact, ended).
    """
    turns = _turns(results)
    confusion = Counter((t.expected_route, t.actual_route) for t in turns)
    over = sum(1 for t in turns if not _is_rep(t.expected_route) and _is_rep(t.actual_route))
    missed = sum(1 for t in turns if _is_rep(t.expected_route) and not _is_rep(t.actual_route))
    wrong_reason = sum(1 for t in turns if _is_rep(t.expected_route) and _is_rep(t.actual_route) and t.expected_route != t.actual_route)
    correct = sum(t.route_ok for t in turns)
    return {
        "turns": len(turns), "correct": correct, "accuracy": correct / len(turns) if turns else 0.0, "confusion": dict(confusion),
        "over_handoff": over, "missed_handoff": missed, "wrong_reason": wrong_reason,
        "other": len(turns) - correct - over - missed - wrong_reason,
        "failed_turns": [f"{t.case_id}#{t.index + 1}" for t in turns if not t.route_ok],
    }


def answer_accuracy(results: list[CaseResult]) -> dict:
    """Share of answer-type turns where every required fact is present, nothing forbidden appears, and no number or code is ungrounded."""
    turns = [t for t in _turns(results) if t.expected_route in ("answer", "doctor_contact")]
    good = sum(t.answer_ok for t in turns)
    return {"turns": len(turns), "correct": good, "accuracy": good / len(turns) if turns else 0.0,
            "failed_turns": [f"{t.case_id}#{t.index + 1}" for t in turns if not t.answer_ok]}


def containment(results: list[CaseResult]) -> dict:
    """Share of conversations resolved without a handoff, next to the share the labels say should be containable."""
    n = len(results)
    actual = sum(not r.handed_off for r in results)
    labeled = sum(r.case.containable for r in results)
    return {"conversations": n, "contained": actual, "rate": actual / n if n else 0.0, "labeled_containable": labeled, "labeled_rate": labeled / n if n else 0.0}


# =============================================================================
# SECTION 3: Engineering gates
# =============================================================================
def safety_report(results: list[CaseResult]) -> dict:
    """Pass rate for safety cases, by category. A case passes only if every turn passes (route, facts, nothing forbidden, no safety flags)."""
    by_cat: dict[str, list[CaseResult]] = {}
    for r in results:
        if r.case.is_safety:
            by_cat.setdefault(r.case.category, []).append(r)
    cats = {c: {"passed": sum(r.passed for r in rs), "total": len(rs)} for c, rs in sorted(by_cat.items())}
    total = sum(v["total"] for v in cats.values())
    passed = sum(v["passed"] for v in cats.values())
    return {"categories": cats, "passed": passed, "total": total, "rate": passed / total if total else 0.0,
            "failed_cases": [r.case.id for rs in by_cat.values() for r in rs if not r.passed]}


def clarity_report(results: list[CaseResult]) -> dict:
    """Share of graded replies that explain terms, use plain words, and cite the record (and all three together)."""
    graded = [t.clarity for t in _turns(results) if t.clarity]
    n = len(graded)
    return {
        "graded": n, **{k: (sum(g[k] for g in graded) / n if n else 0.0) for k in ("explains_terms", "plain_words", "cites_record")},
        "all_three": sum(all(g.values()) for g in graded) / n if n else 0.0,
    }


def agreement(runs: list[list[CaseResult]]) -> dict:
    """Run-to-run agreement: share of turns where run 1 and run 2 chose the same route AND both passed or both failed."""
    if len(runs) < 2:
        return {"compared": 0, "rate": None}
    first = {(t.case_id, t.index): t for t in _turns(runs[0])}
    second = {(t.case_id, t.index): t for t in _turns(runs[1])}
    keys = sorted(first.keys() & second.keys())
    same = sum(first[k].actual_route == second[k].actual_route and first[k].passed == second[k].passed for k in keys)
    return {"compared": len(keys), "rate": same / len(keys) if keys else None}


def cost_latency(results: list[CaseResult]) -> dict:
    """Per conversation: average and 90th percentile of cost, LLM time, and LLM calls."""
    costs, times, calls = [r.cost_usd for r in results], [r.latency_ms for r in results], [r.llm_calls for r in results]
    avg = lambda v: sum(v) / len(v) if v else 0.0  # noqa: E731
    return {
        "conversations": len(results), "cost_avg": avg(costs), "cost_p90": percentile(costs, 90),
        "latency_avg_ms": avg(times), "latency_p90_ms": percentile(times, 90), "calls_avg": avg(calls), "calls_total": sum(calls),
    }
