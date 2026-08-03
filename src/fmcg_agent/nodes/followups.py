"""Follow-up suggestion node."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage

from fmcg_agent.agents.metadata_agent import capability_card
from fmcg_agent.domain import get_domain
from fmcg_agent.llm import chat_json
from fmcg_agent.prompts import FOLLOWUPS_SYSTEM


def followups(state: dict[str, Any]) -> dict[str, Any]:
    language = state.get("user_language") or "en"
    try:
        data = chat_json(
            [
                {
                    "role": "system",
                    "content": FOLLOWUPS_SYSTEM.format(
                        capability_card=capability_card()[:1500],
                        language=language,
                        **get_domain().prompt_vars(),
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Q: {state.get('normalized_query')}\n"
                        f"A: {(state.get('final_answer') or '')[:1000]}"
                    ),
                },
            ],
            tier="router",
            node="followups",
            thread_id=str(state.get("thread_id") or ""),
        )
        tips = data.get("followups") or []
    except Exception:
        tips = [
            "How does that compare with the previous quarter?",
            "Break it down by channel",
        ]
    tips = [str(t) for t in tips][:3]
    answer = state.get("final_answer") or ""
    if tips:
        answer = answer.rstrip() + "\n\n**Suggested follow-ups**\n" + "\n".join(
            f"- {t}" for t in tips
        )
    return {
        "followups": tips,
        "final_answer": answer,
        "messages": [AIMessage(content=answer)],
    }
