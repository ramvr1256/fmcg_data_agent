"""Conversation memory: summarize-and-trim for long sessions."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from fmcg_agent.config import get_settings
from fmcg_agent.llm import chat
from fmcg_agent.prompts import MEMORY_SUMMARY_SYSTEM


def maybe_trim_memory(state: dict[str, Any]) -> dict[str, Any]:
    """If too many turns, summarize older messages into conversation_summary."""
    settings = get_settings()["memory"]
    messages = list(state.get("messages") or [])
    # count human turns
    human_n = sum(
        1
        for m in messages
        if isinstance(m, HumanMessage) or getattr(m, "type", None) == "human"
    )
    if human_n <= int(settings["summarize_after_turns"]):
        return {}

    keep = int(settings["keep_last_turns"]) * 2  # approx human+ai pairs
    old, recent = messages[:-keep], messages[-keep:]
    if not old:
        return {}

    transcript = []
    for m in old:
        role = getattr(m, "type", None) or "msg"
        content = getattr(m, "content", "")
        transcript.append(f"{role}: {content}")

    summary = chat(
        [
            {"role": "system", "content": MEMORY_SUMMARY_SYSTEM},
            {
                "role": "user",
                "content": (state.get("conversation_summary") or "")
                + "\n"
                + "\n".join(transcript),
            },
        ],
        tier="router",
        node="memory",
        thread_id=str(state.get("thread_id") or ""),
        max_tokens=200,
    )
    # LangGraph MessagesState usually appends; replacing requires careful handling.
    # We store summary and keep recent messages only by returning a trimmed list
    # prefixed with a system note — checkpointer will store what we return if we
    # use an overwrite reducer. Our state uses MessagesState add reducer, so we
    # cannot easily delete. Keep summary field; preprocess already reads it.
    return {
        "conversation_summary": summary,
        "messages": [SystemMessage(content=f"[conversation_summary] {summary}")],
    }
