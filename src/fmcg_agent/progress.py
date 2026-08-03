"""Live progress + per-question process logs."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from fmcg_agent.config import resolve_path

_lock = threading.Lock()
_console_cb: Callable[[str], None] | None = None
_turn_id: str = ""
_thread_id: str = ""
_question: str = ""


def set_console_callback(cb: Callable[[str], None] | None) -> None:
    """CLI sets this to print live status lines."""
    global _console_cb
    _console_cb = cb


def _log_paths() -> tuple[Path, Path]:
    root = resolve_path("telemetry").parent
    root.mkdir(parents=True, exist_ok=True)
    return root / "process.log", root / "process.jsonl"


def start_turn(*, question: str, thread_id: str, turn_id: str) -> None:
    global _turn_id, _thread_id, _question
    _turn_id = turn_id
    _thread_id = thread_id
    _question = question
    _write(
        "turn_start",
        f"Question: {question}",
        {"question": question},
    )


def end_turn(*, ok: bool, detail: str = "") -> Path:
    path, _ = _log_paths()
    _write(
        "turn_end",
        f"{'OK' if ok else 'ERROR'} {detail}".strip(),
        {"ok": ok, "detail": detail},
    )
    return path


def step(stage: str, message: str, **extra: Any) -> None:
    """Record and optionally print one pipeline step."""
    _write(stage, message, extra)


def _write(stage: str, message: str, extra: dict[str, Any] | None = None) -> None:
    ts = datetime.now(timezone.utc).isoformat()
    line = f"[{ts}] turn={_turn_id} thread={_thread_id} | {stage}: {message}"
    payload = {
        "ts": ts,
        "turn_id": _turn_id,
        "thread_id": _thread_id,
        "question": _question,
        "stage": stage,
        "message": message,
        **(extra or {}),
    }
    text_path, json_path = _log_paths()
    with _lock:
        with text_path.open("a") as f:
            f.write(line + "\n")
        with json_path.open("a") as f:
            f.write(json.dumps(payload, default=str) + "\n")
    if _console_cb:
        try:
            _console_cb(f"{stage}: {message}")
        except Exception:
            pass


NODE_LABELS = {
    "memory": "Checking conversation memory",
    "preprocess": "Understanding question (language, entities, time)",
    "intent": "Classifying intent",
    "smalltalk": "Preparing greeting / capability reply",
    "clarify": "Asking a clarifying question",
    "metadata": "Looking up available KPIs / catalog",
    "planner": "Planning which sub-agents to call",
    "execute": "Running sub-agents",
    "synthesize": "Synthesizing final answer",
    "validate": "Validating answer quality",
    "bump_retry": "Retrying with validator feedback",
    "degrade": "Building partial answer (degraded path)",
    "followups": "Suggesting follow-ups",
}
