"""Greeting / capability / out-of-scope replies."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage

from fmcg_agent.agents.metadata_agent import capability_card
from fmcg_agent.domain import get_domain
from fmcg_agent.llm import chat
from fmcg_agent.prompts import SMALLTALK_GREETING, SMALLTALK_OOS


def smalltalk(state: dict[str, Any]) -> dict[str, Any]:
    language = state.get("user_language") or "en"
    intent = state.get("intent")
    card = capability_card()
    domain = get_domain()
    vars_ = domain.prompt_vars()
    if intent == "out_of_scope":
        prompt = SMALLTALK_OOS.format(
            language=language,
            query=state.get("normalized_query"),
            **vars_,
        )
    else:
        prompt = SMALLTALK_GREETING.format(
            capability_card=card or "_No capability card yet — run ingest first._",
            language=language,
            **vars_,
        )

    text = chat(
        [
            {"role": "system", "content": prompt},
            {"role": "user", "content": state.get("normalized_query") or "hi"},
        ],
        tier="router",
        node="smalltalk",
        thread_id=str(state.get("thread_id") or ""),
    )
    return {
        "final_answer": text,
        "messages": [AIMessage(content=text)],
        "followups": list(domain.example_questions),
    }
