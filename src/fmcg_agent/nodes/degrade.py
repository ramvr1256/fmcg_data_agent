"""Graceful partial-answer path when validation retries are exhausted."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage


def degrade(state: dict[str, Any]) -> dict[str, Any]:
    errors = []
    for k, v in (state.get("sub_results") or {}).items():
        if v and v.get("error"):
            errors.append(f"- {k}: {v['error']}")
    feedback = (state.get("validation") or {}).get("feedback") or ""
    draft = state.get("final_answer") or ""
    text = (
        "## Partial answer\n\n"
        f"{draft}\n\n"
        "### What worked / what did not\n"
        + ("\n".join(errors) if errors else "- Some checks failed quality validation.")
        + (f"\n- Validator: {feedback}" if feedback else "")
        + "\n\nYou can retry with a narrower question (single brand, region, and KPI)."
    )
    return {
        "final_answer": text,
        "messages": [AIMessage(content=text)],
    }
