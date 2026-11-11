"""Reads config.yaml (the non-secret settings) and resolves its folder paths.

What it does: gives every stage one place to ask "where does generated data go?".

Where it sits: shared helper used by all stages (not a pipeline stage itself).

In: config.yaml at the repo root. Out: a dict, or an absolute folder Path.

Talks to: config.yaml, and any stage that reads or writes the data/ folders.

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: load_config and data_dir
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
from pathlib import Path

import yaml  # PyYAML: reads config.yaml into a dict

# The repo root: two folders above this file (src/config.py -> repo). Paths in config.yaml are relative to it.
REPO_ROOT = Path(__file__).resolve().parents[1]


# =============================================================================
# SECTION 2: load_config and data_dir
# =============================================================================
def load_config() -> dict:
    """Read config.yaml and return it as a dict. Example: load_config()["fhir"]["base_url"]."""
    return yaml.safe_load((REPO_ROOT / "config.yaml").read_text(encoding="utf-8"))


def data_dir(name: str) -> Path:
    """Absolute folder for a `paths:` entry in config.yaml, e.g. data_dir("x12_dir") -> <repo>/data/x12."""
    return REPO_ROOT / load_config()["paths"][name]
