"""Result objects and writers for the reconciliation checks.

What it does: holds the outcome of each check (how many things were compared,
which ones disagreed), prints a readable report, and turns any mismatch into a
build failure.

Where it sits: Stage 4 of 9 (reconcile).

In: check results. Out: a `ReconciliationReport`, a markdown file, or an exception.

Talks to: x12_checks.py and fhir_checks.py (they create CheckResults),
reconcile.py (assembles the report).

Table of contents
  SECTION 1: Imports
  SECTION 2: CheckResult and ReconciliationReport
  SECTION 3: Writing and enforcing
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from pathlib import Path

from pydantic import BaseModel


# =============================================================================
# SECTION 2: CheckResult and ReconciliationReport
# =============================================================================
class CheckResult(BaseModel):
    """The outcome of one reconciliation check.

    Fields:
        name: short name, such as "a. Each claim balances".
        compared: how many items were compared (so "0 compared" cannot pass as success).
        mismatches: one plain sentence per disagreement; empty means the check passed.
    """

    name: str
    compared: int
    mismatches: list[str]

    @property
    def passed(self) -> bool:
        """True when something was compared and nothing disagreed."""
        return self.compared > 0 and not self.mismatches


class ReconciliationReport(BaseModel):
    """All checks together. `ok` is true only if every check passed."""

    checks: list[CheckResult]
    source: str = "local mapping"  # where the FHIR side came from (later: "HAPI server copy")

    @property
    def ok(self) -> bool:
        """True when every check passed."""
        return all(c.passed for c in self.checks)

    def to_markdown(self) -> str:
        """Readable report: a table of checks and the list of every mismatch."""
        rows = ["| Check | Compared | Result |", "|---|---|---|"]
        for c in self.checks:
            result = "PASS" if c.passed else f"FAIL ({len(c.mismatches)} mismatches)" if c.mismatches else "FAIL (nothing compared)"
            rows.append(f"| {c.name} | {c.compared} | {result} |")
        lines = [f"# Reconciliation report ({self.source})", "", *rows, ""]
        for c in self.checks:
            for m in c.mismatches:
                lines.append(f"- {c.name}: {m}")
        return "\n".join(lines) + "\n"


# =============================================================================
# SECTION 3: Writing and enforcing
# =============================================================================
class ReconciliationError(RuntimeError):
    """Raised when any check fails. The build must stop (spec: any mismatch fails the build)."""


def write_report(report: ReconciliationReport, path: Path) -> None:
    """Save the markdown report, creating the folder if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report.to_markdown(), encoding="utf-8")


def assert_ok(report: ReconciliationReport) -> None:
    """Raise ReconciliationError (with the full report text) if any check failed."""
    if not report.ok:
        raise ReconciliationError("reconciliation failed:\n" + report.to_markdown())
