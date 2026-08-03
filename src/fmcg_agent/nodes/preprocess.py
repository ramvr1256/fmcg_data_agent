"""Preprocess: entity resolution, temporal, language/coref via LLM."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage

from fmcg_agent.config import get_settings
from fmcg_agent.domain import get_domain
from fmcg_agent.entity_registry import resolve_query
from fmcg_agent.llm import chat_json
from fmcg_agent.prompts import PREPROCESS_SYSTEM
from fmcg_agent.temporal import resolve_temporal


def _last_user_text(messages: list[Any]) -> str:
    for m in reversed(messages):
        if isinstance(m, HumanMessage) or getattr(m, "type", None) == "human":
            return str(m.content)
        if isinstance(m, dict) and m.get("role") == "user":
            return str(m.get("content", ""))
    return ""


def preprocess(state: dict[str, Any]) -> dict[str, Any]:
    """Normalize query, resolve entities/period, detect language."""
    messages = state.get("messages") or []
    text = _last_user_text(messages)
    thread_id = str(state.get("thread_id") or "")
    # Exact/alias first; LLM gates which leftovers may be fuzzy-matched (never "last"→East).
    entities, assumptions = resolve_query(text, use_llm=True, thread_id=thread_id)
    period = resolve_temporal(text)

    # Build short history for coref
    history_bits = []
    for m in messages[-8:]:
        role = getattr(m, "type", None) or (m.get("role") if isinstance(m, dict) else "unknown")
        content = getattr(m, "content", None) or (m.get("content") if isinstance(m, dict) else "")
        history_bits.append(f"{role}: {content}")
    history = "\n".join(history_bits)
    summary = state.get("conversation_summary") or ""

    today = get_settings()["time"]["today"]
    try:
        llm_out = chat_json(
            [
                {
                    "role": "system",
                    "content": PREPROCESS_SYSTEM.format(
                        today=today, **get_domain().prompt_vars()
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Summary: {summary}\nHistory:\n{history}\n\n"
                        f"Latest user message: {text}\n"
                        f"Deterministic entities: {entities}\n"
                        f"Deterministic period: {period}"
                    ),
                },
            ],
            tier="router",
            node="preprocess",
            thread_id=str(state.get("thread_id") or ""),
        )
    except Exception:
        llm_out = {
            "language": "en",
            "normalized_query": text,
            "period": period,
            "notes": [],
        }

    language = llm_out.get("language") or "en"
    normalized = llm_out.get("normalized_query") or text
    llm_period = llm_out.get("period") or period
    if period and (not llm_period or not llm_period.get("start")):
        llm_period = period
    notes = list(llm_out.get("notes") or [])
    assumptions = assumptions + notes

    # City→state already in registry (mumbai→Maharashtra)
    resolved = {
        **entities,
        "period": llm_period,
        "assumptions": assumptions,
    }

    # Prefer LLM-normalized entities if it names brands etc. — keep deterministic as source of truth
    return {
        "normalized_query": normalized,
        "user_language": language,
        "resolved_entities": resolved,
        "assumptions": assumptions,
    }
