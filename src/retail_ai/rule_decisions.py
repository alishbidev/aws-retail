"""Remember which suggested rules you approved or rejected, in one local file. It never changes the pipeline."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path

from retail_ai.quality_rules import Rule

APPROVED, REJECTED = "approved", "rejected"


def load(file: Path) -> dict[str, dict]:
    """A damaged file raises an error, so it is never silently replaced by an empty one."""
    return json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}


def decision(saved: dict[str, dict], rule: Rule) -> str | None:
    """The decision on exactly this rule. If its limits or values changed since, it needs a new decision."""
    entry = saved.get(rule.id)
    return entry["decision"] if entry and entry["definition"] == rule.definition else None


def changed(saved: dict[str, dict], rule: Rule) -> bool:
    return rule.id in saved and saved[rule.id]["definition"] != rule.definition


def save(file: Path, rule: Rule, choice: str | None) -> dict[str, dict]:
    """Record a decision, or remove it when `choice` is None."""
    saved = load(file)
    if choice is None:
        saved.pop(rule.id, None)
    elif choice in (APPROVED, REJECTED):
        saved[rule.id] = {"decision": choice, "rule": rule.text, "definition": rule.definition, "bad_row": rule.bad_row,
                          "key": rule.key, "limit": rule.limit, "evidence": rule.evidence, "broken": rule.broken,
                          "trial_days": rule.trial_days, "trial_alarms": rule.trial_alarms,
                          "decided_at": datetime.now(UTC).isoformat(timespec="seconds")}
    else:
        raise ValueError(f"Unknown decision: {choice}")
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = file.with_suffix(".tmp")
    temporary.write_text(json.dumps(saved, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, file)
    return saved
