"""Prepare SQL result frames for the code agent with stable, documented keys."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CodeFrameBundle:
    """Frames passed to the sandbox plus metadata for prompts and debugging."""

    frames: dict[str, list[dict[str, Any]]]
    plan_index_to_key: dict[int, str]
    keys: tuple[str, ...]
    schema_preview: str
    access_hint: str


def _resolve_dep_key(dep: Any, results: dict[str, Any]) -> str | None:
    """Map depends_on entry (plan index or sql_N) to a results key with rows."""
    raw = str(dep).strip()
    if raw.startswith("sql_"):
        key = raw
        if key in results and results[key].get("rows"):
            return key
        return None
    if raw.isdigit():
        idx = int(raw)
        key = f"sql_{idx}"
        if key in results and results[key].get("rows"):
            return key
    return None


def _schema_line(key: str, rows: list[dict[str, Any]]) -> str:
    if not rows:
        return f"- {key}: empty"
    cols = list(rows[0].keys())
    sample = {c: rows[0].get(c) for c in cols[:8]}
    return f"- {key}: columns={cols} n_rows={len(rows)} sample_row={sample}"


def prepare_code_frames(
    results: dict[str, Any],
    plan: list[dict[str, Any]],
    depends_on: list[Any] | None,
) -> CodeFrameBundle:
    """Build a consistent dfs payload for run_code / code_agent prompts.

    Keys follow plan indices: ``sql_0`` = SQL task at plan index 0.
    Friendly aliases ``data``, ``data_a``, ``data_b`` are added when helpful.
    The sandbox also injects each key as a top-level variable (e.g. ``sql_0``).
    """
    plan_index_to_key: dict[int, str] = {}
    for idx, task in enumerate(plan):
        if task.get("agent") == "sql":
            key = f"sql_{idx}"
            if key in results and results[key].get("rows"):
                plan_index_to_key[idx] = key

    frames: dict[str, list[dict[str, Any]]] = {}

    deps = list(depends_on or [])
    if deps:
        for dep in deps:
            key = _resolve_dep_key(dep, results)
            if key and key not in frames:
                frames[key] = list(results[key]["rows"])
    else:
        for idx, key in sorted(plan_index_to_key.items()):
            frames[key] = list(results[key]["rows"])
        if not frames:
            for key, val in results.items():
                if key.startswith("sql_") and val.get("rows"):
                    frames[key] = list(val["rows"])

    if not frames:
        frames = {"empty": []}

    # Friendly aliases (also injected as top-level names in the sandbox).
    keys_sorted = sorted(frames.keys())
    if len(frames) == 1:
        only_key = keys_sorted[0]
        if only_key != "empty":
            frames["data"] = frames[only_key]
    elif len(frames) >= 2:
        frames["data_a"] = frames[keys_sorted[0]]
        frames["data_b"] = frames[keys_sorted[1]]

    schema_lines = [_schema_line(k, frames[k]) for k in sorted(frames.keys())]
    access_lines = [
        "Use dfs['key'] or the top-level alias with the same name.",
        f"Available keys: {', '.join(sorted(frames.keys()))}.",
    ]
    if plan_index_to_key:
        mapping = ", ".join(f"plan[{i}]→{k}" for i, k in sorted(plan_index_to_key.items()))
        access_lines.append(f"Plan SQL mapping: {mapping}.")

    return CodeFrameBundle(
        frames=frames,
        plan_index_to_key=plan_index_to_key,
        keys=tuple(sorted(frames.keys())),
        schema_preview="\n".join(schema_lines),
        access_hint="\n".join(access_lines),
    )
