"""Ask one clarification question and end the turn."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage


def clarify(state: dict[str, Any]) -> dict[str, Any]:
    q = state.get("clarification_question") or (
        "Could you clarify what you need? For example:\n"
        "1) Net revenue by brand last quarter\n"
        "2) Why a brand dipped in a region\n"
        "3) Marketing spend / ROI for a campaign"
    )
    return {
        "final_answer": q,
        "messages": [AIMessage(content=q)],
        "followups": [],
    }
