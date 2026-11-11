"""Stage 1 entry point: reads members.yaml and writes all X12 files into data/x12/.

What it does: runs the 835 and 271 generators and saves the text files.

Where it sits: Stage 1 of 9 (X12 generator). Run with
`.venv/bin/python -m src.stage1_generate.run`.

In: scenarios/members.yaml. Out: files in the folder set by `paths.x12_dir` in config.yaml.

Talks to: src/models/scenario_loader.py, gen_835.py, gen_271.py, src/config.py.

Table of contents
  SECTION 1: Imports
  SECTION 2: generate_x12 (pure) and write_x12_files (touches disk)
"""

# =============================================================================
# SECTION 1: Imports
# =============================================================================
from pathlib import Path

from src.config import data_dir
from src.models.scenario import Scenario
from src.models.scenario_loader import load_scenario
from src.models.x12 import Delimiters
from src.stage1_generate.gen_271 import generate_271_files
from src.stage1_generate.gen_835 import generate_835_files


# =============================================================================
# SECTION 2: generate_x12 and write_x12_files
# =============================================================================
def generate_x12(scenario: Scenario, delims: Delimiters | None = None) -> dict[str, str]:
    """Build all 835 and 271 files in memory. Returns {file name: X12 text}.

    Args:
        scenario: validated synthetic data.
        delims: punctuation to use; defaults to `*`, `:`, `~`. Tests pass others to prove the parser reads them from ISA.
    """
    delims = delims or Delimiters()
    return {**generate_835_files(scenario, delims), **generate_271_files(scenario, delims)}


def write_x12_files(scenario: Scenario, out_dir: Path | None = None) -> list[Path]:
    """Write every generated file to `out_dir` (default data/x12/) and return the paths.

    Old .x12 files in the folder are removed first so the folder always matches members.yaml.
    """
    out_dir = out_dir or data_dir("x12_dir")
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.x12"):  # only our own generated files; nothing else is touched
        old.unlink()
    paths = []
    for name, text in generate_x12(scenario).items():
        path = out_dir / name
        path.write_text(text, encoding="utf-8")
        paths.append(path)
    return paths


if __name__ == "__main__":
    written = write_x12_files(load_scenario())
    print(f"Wrote {len(written)} X12 files to {written[0].parent}")
