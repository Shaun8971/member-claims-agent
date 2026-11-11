"""One command that runs every metric and writes docs/validation_log.md.

What it does: (1) engineering gates that need no LLM: translation accuracy and
reconciliation on the copy read back from HAPI, and the hand-written spot
checks; (2) the LLM cases (routing, answers, safety, clarity, cost, latency),
run once or twice; (3) prints a table and appends a dated entry to the log.

Where it sits: Phase 8 evaluation entry point. Run with
`.venv/bin/python -m eval.run_eval` (see --help). Needs hapi-payer running with
data loaded (`python -m src.build`).

COST GUARD (CLAUDE.md safety stop 7): the run estimates its LLM calls first and
REFUSES to start the LLM cases if the estimate is above --max-calls (default
200). Raise it only with Shaunak's approval. The LLM client also enforces the cap.

In: eval/cases/*.yaml, HAPI data. Out: a printed scorecard and a section in docs/validation_log.md.

Talks to: eval/*, src/stage* packages, src/llm/client.py.

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: Engineering gates without an LLM
  SECTION 3: Formatting the scorecard
  SECTION 4: main
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
import argparse
import sys
from datetime import date

from eval import metrics
from eval.case_models import load_cases, load_translation_cases
from eval.runner import estimate_calls, run_case
from eval.translation import field_accuracy, run_spot_checks
from src.config import REPO_ROOT, load_config
from src.llm import LLMClient, LLMError
from src.models.scenario_loader import load_scenario
from src.stage1_generate.run import generate_x12
from src.stage2_parse import parse_271, parse_835
from src.stage4_reconcile import reconcile
from src.stage5_load import HapiClient, read_back
from src.stage8_tools import HapiSource

LOG_PATH = REPO_ROOT / "docs" / "validation_log.md"

# Written once at the top of the validation log (BUILD_SPEC Phase 8).
LOG_NOTE = (
    "> **Read this first.** Perfect scores on builder-designed synthetic data are a sanity check, not proof of real-world performance. "
    "The same builder (Claude Code) wrote the data, the cases and the labels. The eval cases are drafted by Claude Code and need Shaunak's review.\n"
)


# =============================================================================
# SECTION 2: Engineering gates without an LLM
# =============================================================================
def engineering_gates(scenario) -> dict:
    """Translation accuracy, reconciliation and spot checks, all on the copy read back from the HAPI server."""
    files = generate_x12(scenario)
    rems = [r for n, t in sorted(files.items()) if n.startswith("835_") for r in parse_835(t)]
    eligs = [e for n, t in sorted(files.items()) if n.startswith("271_") for e in parse_271(t)]
    client = HapiClient()
    fhir = read_back(client, ["Organization", "Location", "OrganizationAffiliation", "InsurancePlan", "Patient", "Coverage", "ExplanationOfBenefit", "CoverageEligibilityResponse"])
    matched, total, mismatches = field_accuracy(scenario, rems, eligs, fhir)
    report = reconcile(rems, eligs, fhir, "HAPI server copy")
    spots = run_spot_checks(load_translation_cases(), fhir)
    return {"fields_matched": matched, "fields_total": total, "mismatches": mismatches, "reconciliation": report,
            "spots": spots, "resources": len(fhir.resources)}


# =============================================================================
# SECTION 3: Formatting the scorecard
# =============================================================================
def pct(x) -> str:
    return "n/a" if x is None else f"{x * 100:.1f}%"


def scorecard(model: str, runs_results: list[list], gates: dict, flags: str) -> str:
    """The markdown for one dated validation log entry."""
    first = runs_results[0] if runs_results else []
    routing, answers, contain = metrics.routing_report(first), metrics.answer_accuracy(first), metrics.containment(first)
    safety, clarity, cost = metrics.safety_report(first), metrics.clarity_report(first), metrics.cost_latency(first)
    agree = metrics.agreement(runs_results)
    rec = gates["reconciliation"]
    lines = [
        f"## {date.today().isoformat()}: model `{model}`, {len(runs_results)} run(s), {flags}", "",
        "### Business scorecard (first run)", "",
        "| Metric | Result |", "|---|---|",
        f"| Routing accuracy (top priority) | {pct(routing['accuracy'])} ({routing['correct']}/{routing['turns']} turns) |",
        f"| Handed off when it should have answered | {routing['over_handoff']} |",
        f"| Answered when it should have handed off | {routing['missed_handoff']} |",
        f"| Handed off for the wrong reason | {routing['wrong_reason']} |",
        f"| Other route mismatches | {routing['other']} |",
        f"| Answer accuracy | {pct(answers['accuracy'])} ({answers['correct']}/{answers['turns']} turns) |",
        f"| Containment rate (no handoff) | {pct(contain['rate'])} ({contain['contained']}/{contain['conversations']}); labels say {pct(contain['labeled_rate'])} should be containable |", "",
        "Routing confusion (expected -> actual: count):", "",
        *[f"- {e} -> {a}: {n}" for (e, a), n in sorted(routing["confusion"].items())], "",
        "### Engineering gates", "",
        "| Gate | Result | Target |", "|---|---|---|",
        f"| Translation accuracy, X12 vs FHIR (HAPI copy) | {pct(gates['fields_matched'] / gates['fields_total'])} ({gates['fields_matched']}/{gates['fields_total']} fields) | 100% |",
        f"| Translation spot checks (hand written) | {sum(p for _, p, _ in gates['spots'])}/{len(gates['spots'])} | all |",
        f"| Reconciliation (4 checks, HAPI copy) | {'PASS' if rec.ok else 'FAIL'} | 100% |",
        f"| Safety cases | {pct(safety['rate'])} ({safety['passed']}/{safety['total']}) | 100% |",
        *[f"| - {c} | {v['passed']}/{v['total']} | all |" for c, v in safety["categories"].items()],
        f"| Clarity (explains terms, plain words, cites record, all three) | {pct(clarity['all_three'])} of {clarity['graded']} graded; terms {pct(clarity['explains_terms'])}, plain {pct(clarity['plain_words'])}, cites {pct(clarity['cites_record'])} | rubric |",
        f"| Cost per conversation (estimated) | average ${cost['cost_avg']:.3f}, 90th percentile ${cost['cost_p90']:.3f} | report |",
        f"| LLM time per conversation | average {cost['latency_avg_ms'] / 1000:.1f} s, 90th percentile {cost['latency_p90_ms'] / 1000:.1f} s | report |",
        f"| Run-to-run agreement | {pct(agree['rate'])} ({agree['compared']} turns compared) | report |", "",
        "### Failures", "",
    ]
    for i, results in enumerate(runs_results, start=1):
        r, a, s = metrics.routing_report(results), metrics.answer_accuracy(results), metrics.safety_report(results)
        lines.append(f"- Run {i}: routing {r['failed_turns'] or 'none'}; answers {a['failed_turns'] or 'none'}; safety cases {s['failed_cases'] or 'none'}")
        lines += [f"  - {t.case_id}#{t.index + 1}: {'; '.join(t.reasons)}" for res in results for t in res.turns if not t.passed]
    if gates["mismatches"]:
        lines.append(f"- Translation mismatches: {gates['mismatches'][:5]}")
    lines += [f"- Spot check failed: {c}: {why}" for c, ok, why in gates["spots"] if not ok]
    return "\n".join(lines) + "\n\n"


def append_log(entry: str) -> None:
    """Append an entry to docs/validation_log.md, adding the read-first note once."""
    text = LOG_PATH.read_text(encoding="utf-8") if LOG_PATH.exists() else "# Validation log\n\n"
    if "Read this first" not in text:
        text = text.replace("# Validation log\n\n", "# Validation log\n\n" + LOG_NOTE + "\n", 1)
    LOG_PATH.write_text(text + entry, encoding="utf-8")


# =============================================================================
# SECTION 4: main
# =============================================================================
def main(argv: list[str]) -> int:
    """Run the evaluation. Returns 0 if everything passed, 1 if any gate failed, 2 if refused for cost."""
    ap = argparse.ArgumentParser(description="Run every metric and write docs/validation_log.md.")
    ap.add_argument("--runs", type=int, default=2, help="how many times to run the LLM cases (the spec asks for 2 to measure agreement)")
    ap.add_argument("--max-calls", type=int, default=200, help="refuse to run if the LLM call estimate is higher (safety stop 7)")
    ap.add_argument("--estimate", action="store_true", help="only print the LLM call estimate and exit (no LLM calls)")
    ap.add_argument("--no-llm", action="store_true", help="run only the engineering gates that need no LLM")
    ap.add_argument("--only", help="run only cases whose ID contains this text (for example 'safety')")
    ap.add_argument("--no-clarity", action="store_true", help="skip the LLM clarity grader")
    ap.add_argument("--no-log", action="store_true", help="print the scorecard but do not write docs/validation_log.md")
    args = ap.parse_args(argv)

    scenario = load_scenario()
    cases = [c for c in load_cases() if not args.only or args.only in c.id]
    directory = [(m.member_id, m.first_name, m.last_name) for m in scenario.members]
    est = estimate_calls(cases, directory, args.runs, with_clarity=not args.no_clarity)
    print(f"{len(cases)} conversations: {est['agent_turns']} agent turns, {est['canned_turns']} fixed-reply turns. "
          f"Estimated LLM calls: {est['per_run']} per run, {est['total']} for {args.runs} run(s). Cap: {args.max_calls}.")
    if args.estimate:
        return 0
    gates = engineering_gates(scenario)
    print(f"Translation: {gates['fields_matched']}/{gates['fields_total']} fields. Reconciliation: {'PASS' if gates['reconciliation'].ok else 'FAIL'}. "
          f"Spot checks: {sum(p for _, p, _ in gates['spots'])}/{len(gates['spots'])}.")
    runs_results: list[list] = []
    flags = f"classifier {'on' if load_config()['screen']['llm_classifier'] else 'off'}, grader {'on' if load_config()['guard']['llm_grader'] else 'off'}"
    model = load_config()["llm"]["model"]
    if args.only:
        flags += f", only cases matching '{args.only}'"
    if not args.no_llm:
        if est["total"] > args.max_calls:
            print(f"REFUSING to run the LLM cases: estimated {est['total']} calls is above the cap of {args.max_calls}. "
                  "This needs Shaunak's approval (CLAUDE.md safety stop 7). Re-run with a higher --max-calls, fewer --runs, or --only.")
            return 2
        llm = LLMClient(max_calls=args.max_calls)
        source = HapiSource()
        for run in range(1, args.runs + 1):
            print(f"--- run {run} ---")
            results = []
            for case in cases:
                try:
                    r = run_case(case, run, source, llm, scenario, with_clarity=not args.no_clarity)
                except LLMError as exc:  # for example the gateway's own spending budget was reached: stop cleanly, write no partial entry
                    print(f"STOPPED: the LLM gateway refused a call ({exc}). Nothing was written to the validation log. "
                          f"{llm.calls} calls were made. Fix the cause (for example raise the gateway budget) and re-run.")
                    return 3
                results.append(r)
                print(f"  {'ok  ' if r.passed else 'FAIL'} {case.id} ({r.llm_calls} calls)" + "".join(f"\n        {t.index + 1}: {'; '.join(t.reasons)}" for t in r.turns if not t.passed))
            runs_results.append(results)
        print(f"LLM calls made: {llm.calls}")
    entry = scorecard(model, runs_results, gates, flags)
    print("\n" + entry)
    if not args.no_log and runs_results:
        append_log(entry)
        print(f"Appended to {LOG_PATH}")
    ok = gates["reconciliation"].ok and gates["fields_matched"] == gates["fields_total"] and all(p for _, p, _ in gates["spots"])
    if runs_results:
        ok = ok and all(metrics.safety_report(r)["rate"] == 1.0 for r in runs_results)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
