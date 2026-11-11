"""One command that runs pipeline stages 1 to 5, then the tests, and prints a status summary.

What it does: generate X12, parse it, map to FHIR, reconcile, load to HAPI,
read back and reconcile again, then run pytest. Stops on the first failure.

Where it sits: orchestrates Stages 1 to 5 of 9. Run with
`.venv/bin/python -m src.build` (add `--skip-load` to avoid the HAPI server, or
`--skip-tests` to skip pytest).

In: scenarios/members.yaml. Out: files in data/x12 and data/fhir, a report in
data/reconciliation_report.md, resources on HAPI, and a printed summary.

Talks to: every stage package, src/config.py, and the HAPI server (localhost:8081 only).

Table of contents
  SECTION 1: Imports
  SECTION 2: Steps
  SECTION 3: Running and printing
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
import json
import subprocess  # runs pytest as a child process so its output and exit code are captured
import sys
from dataclasses import dataclass
from pathlib import Path

from src.config import REPO_ROOT, data_dir
from src.models.fhir_set import FhirSet
from src.models.scenario_loader import load_scenario
from src.stage1_generate.run import write_x12_files
from src.stage2_parse import parse_271, parse_835
from src.stage3_map import map_to_fhir
from src.stage4_reconcile import assert_ok, reconcile, write_report
from src.stage5_load import HapiClient, compare_sets, load_fhir, read_back


@dataclass
class Step:
    """One line of the status summary: stage name, whether it passed, and a short detail."""

    name: str
    ok: bool
    detail: str


# =============================================================================
# SECTION 2: Steps
# =============================================================================
def _write_fhir_json(fhir: FhirSet, folder: Path) -> None:
    """Save each resource as data/fhir/<Type>_<id>.json so it can be inspected by hand."""
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.json"):
        old.unlink()
    for r in fhir.resources:
        (folder / f"{r['resourceType']}_{r['id']}.json").write_text(json.dumps(r, indent=2), encoding="utf-8")


def run_pipeline(skip_load: bool, steps: list[Step]) -> None:
    """Run stages 1 to 5, appending a Step per stage. Raises on the first failure."""
    scenario = load_scenario()
    paths = write_x12_files(scenario)
    steps.append(Step("Stage 1 generate", True, f"{len(paths)} X12 files"))
    texts = {p.name: p.read_text(encoding="utf-8") for p in paths}  # parse what was actually written to disk
    rems = [r for n, t in sorted(texts.items()) if n.startswith("835_") for r in parse_835(t)]
    eligs = [e for n, t in sorted(texts.items()) if n.startswith("271_") for e in parse_271(t)]
    steps.append(Step("Stage 2 parse", True, f"{len(rems)} remittances, {len(eligs)} eligibility answers"))
    fhir = map_to_fhir(scenario, rems, eligs)
    _write_fhir_json(fhir, data_dir("fhir_dir"))
    steps.append(Step("Stage 3 map", True, f"{len(fhir.resources)} FHIR resources"))
    report = reconcile(rems, eligs, fhir)
    write_report(report, REPO_ROOT / "data" / "reconciliation_report.md")
    assert_ok(report)
    steps.append(Step("Stage 4 reconcile", True, f"{len(report.checks)} checks pass"))
    if skip_load:
        steps.append(Step("Stage 5 load", True, "skipped (--skip-load)"))
        return
    client = HapiClient()
    steps.append(Step("HAPI server", client.fhir_version() == "4.0.1", f"FHIR {client.fhir_version()}"))
    load_fhir(client, fhir)
    back = read_back(client, sorted({r["resourceType"] for r in fhir.resources}))
    problems = compare_sets(fhir, back)
    server_report = reconcile(rems, eligs, back, "HAPI server copy")
    write_report(server_report, REPO_ROOT / "data" / "reconciliation_report_server.md")
    assert_ok(server_report)
    if problems:
        raise RuntimeError("server copy differs from what was sent:\n  " + "\n  ".join(problems[:10]))
    steps.append(Step("Stage 5 load", True, f"{len(back.resources)} resources on server, read back identical, reconciled"))


def run_tests(steps: list[Step]) -> None:
    """Run the whole pytest suite in a child process and record the result line."""
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=REPO_ROOT, capture_output=True, text=True)
    last = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "no output"
    steps.append(Step("Tests", proc.returncode == 0, last))


# =============================================================================
# SECTION 3: Running and printing
# =============================================================================
def main(argv: list[str]) -> int:
    """Run everything and print the summary. Returns 0 if all steps passed, 1 otherwise."""
    steps: list[Step] = []
    try:
        run_pipeline("--skip-load" in argv, steps)
        if "--skip-tests" not in argv:
            run_tests(steps)
    except Exception as exc:  # any failure stops the build and is shown plainly
        steps.append(Step("FAILED", False, str(exc)))
    print("\nBuild summary")
    for s in steps:
        print(f"  [{'ok' if s.ok else 'FAIL'}] {s.name}: {s.detail}")
    return 0 if all(s.ok for s in steps) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
