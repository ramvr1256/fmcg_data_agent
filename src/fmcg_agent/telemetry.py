"""Append-only JSONL telemetry for LLM calls."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fmcg_agent.config import resolve_path

_lock = threading.Lock()


def log_event(event: dict[str, Any]) -> None:
    """Write one telemetry event to runs/telemetry.jsonl."""
    path = resolve_path("telemetry")
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "ts": datetime.now(timezone.utc).isoformat(),
        **event,
    }
    line = json.dumps(payload, default=str)
    with _lock:
        with path.open("a") as f:
            f.write(line + "\n")


def read_events(limit: int | None = None) -> list[dict[str, Any]]:
    """Read telemetry events (newest last)."""
    path = resolve_path("telemetry")
    if not path.exists():
        return []
    events: list[dict[str, Any]] = []
    with path.open() as f:
        for line in f:
            line = line.strip()
            if line:
                events.append(json.loads(line))
    if limit is not None:
        return events[-limit:]
    return events
