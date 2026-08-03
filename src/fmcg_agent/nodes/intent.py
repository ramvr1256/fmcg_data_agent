"""Intent gate."""

from __future__ import annotations

from typing import Any

from fmcg_agent.domain import get_domain
from fmcg_agent.llm import chat_json
from fmcg_agent.prompts import INTENT_SYSTEM


def intent_gate(state: dict[str, Any]) -> dict[str, Any]:
    q = state.get("normalized_query") or ""
    try:
        data = chat_json(
            [
                {
                    "role": "system",
                    "content": INTENT_SYSTEM.format(**get_domain().prompt_vars()),
                },
                {
                    "role": "user",
                    "content": (
                        f"Query: {q}\nEntities: {state.get('resolved_entities')}\n"
                        f"Language: {state.get('user_language')}"
                    ),
                },
            ],
            tier="router",
            node="intent",
            thread_id=str(state.get("thread_id") or ""),
        )
    except Exception:
        data = {"intent": "data_query", "clarification_question": None}

    intent = data.get("intent") or "data_query"
    if intent not in {
        "greeting",
        "capability",
        "metadata",
        "data_query",
        "out_of_scope",
        "needs_clarification",
    }:
        intent = "data_query"
    return {
        "intent": intent,
        "clarification_question": data.get("clarification_question"),
    }
