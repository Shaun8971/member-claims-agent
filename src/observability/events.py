"""Event log: one JSON line per event, never containing message text or record contents (D8).

What it does: records WHAT happened (tool called, claim IDs, routing decision,
tokens, latency, cost) but never WHAT was said. The rule is enforced by code:
only approved field names are accepted, and string values must be short and
space-free (identifiers and labels, not sentences).

Where it sits: shared by all stages; used heavily by Stage 6 to 9.

In: an event kind and fields. Out: one line appended to data/logs/events.jsonl.

Talks to: src/config.py (log folder), and every stage that logs.

Table of contents
  SECTION 1: Imports and constants
  SECTION 2: log_event
  SECTION 3: Reading events back
"""

# =============================================================================
# SECTION 1: Imports and constants
# =============================================================================
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from src.config import data_dir

# The only field names an event may contain. Anything else (like "text" or "message") is refused,
# so message text cannot be logged by accident. Adding a name here is a privacy decision.
ALLOWED_FIELDS = {
    "member_id", "claim_ids", "tool", "route", "trigger", "reason", "priority", "model", "purpose",
    "prompt_tokens", "completion_tokens", "latency_ms", "cost_usd", "ok", "violation", "layer",
    "conversation_id", "calls", "ended", "count", "step", "status",
}

# A string value must look like an identifier or label: letters, digits and . _ : / - only, at most 60 characters.
LABEL = re.compile(r"^[\w.:/\-]{1,60}$")

# Tests point this at a temp file so they never write to data/logs. None means use the configured folder.
LOG_PATH_OVERRIDE: Path | None = None


# =============================================================================
# SECTION 2: log_event
# =============================================================================
def _check_value(name: str, value) -> None:
    """Refuse values that could carry sentences. Numbers, booleans and short labels are fine."""
    if isinstance(value, (bool, int, float)) or value is None:
        return
    if isinstance(value, str):
        if not LABEL.match(value):
            raise ValueError(f"event field {name!r} must be a short label, not free text")
        return
    if isinstance(value, (list, tuple)):
        for v in value:
            _check_value(name, v)
        return
    raise ValueError(f"event field {name!r} has unsupported type {type(value).__name__}")


def log_event(kind: str, **fields) -> None:
    """Append one event line. Raises ValueError if a field name or value could leak text.

    Example: log_event("tool_called", tool="get_claim_details", claim_ids=["CLM-1001"], ok=True)
    """
    _check_value("kind", kind)
    for name, value in fields.items():
        if name not in ALLOWED_FIELDS:
            raise ValueError(f"event field {name!r} is not allowed in logs (only identifiers and numbers, never text)")
        _check_value(name, value)
    path = LOG_PATH_OVERRIDE or data_dir("log_dir") / "events.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    line = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kind": kind, **fields}
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")


# =============================================================================
# SECTION 3: Reading events back
# =============================================================================
def read_events(path: Path | None = None) -> list[dict]:
    """Read every event from the log file (empty list if it does not exist yet)."""
    path = path or LOG_PATH_OVERRIDE or data_dir("log_dir") / "events.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
