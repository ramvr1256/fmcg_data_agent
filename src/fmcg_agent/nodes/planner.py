"""Planner: decompose into SubTasks."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage

from fmcg_agent.config import get_settings
from fmcg_agent.domain import get_domain
from fmcg_agent.llm import chat_json
from fmcg_agent.prompts import PLANNER_SYSTEM


def _conversation_context(state: dict[str, Any]) -> str:
    """Short thread context for follow-up scope (brand/region/period)."""
    bits: list[str] = []
    summary = (state.get("conversation_summary") or "").strip()
    if summary:
        bits.append(f"Summary: {summary[:400]}")
    messages = state.get("messages") or []
    for m in messages[-6:]:
        if isinstance(m, HumanMessage) or getattr(m, "type", None) == "human":
            bits.append(f"user: {m.content}")
        elif getattr(m, "type", None) in {"ai", "assistant"}:
            content = str(getattr(m, "content", ""))[:200]
            if content:
                bits.append(f"assistant: {content}…")
    return "\n".join(bits) if bits else "(first turn)"


def planner(state: dict[str, Any]) -> dict[str, Any]:
    feedback = ""
    if state.get("validation") and state["validation"].get("feedback"):
        feedback = state["validation"]["feedback"]
    entities = state.get("resolved_entities") or {}
    period = entities.get("period") or {}
    domain = get_domain()
    today = get_settings()["time"]["today"]
    data = chat_json(
        [
            {
                "role": "system",
                "content": PLANNER_SYSTEM.format(
                    entities=entities,
                    period=period,
                    assumptions=state.get("assumptions"),
                    feedback=feedback or "none",
                    today=today,
                    conversation_context=_conversation_context(state),
                    **domain.prompt_vars(),
                ),
            },
            {"role": "user", "content": state.get("normalized_query") or ""},
        ],
        tier="worker",
        node="planner",
        thread_id=str(state.get("thread_id") or ""),
    )
    tasks = data.get("tasks") or []
    clean = []
    for t in tasks:
        agent = t.get("agent")
        if agent not in {"sql", "rag", "web", "code"}:
            continue
        clean.append(
            {
                "agent": agent,
                "task": t.get("task") or state.get("normalized_query"),
                "filters": t.get("filters") or {},
                "depends_on": t.get("depends_on") or [],
            }
        )
    if not clean:
        clean = [
            {
                "agent": "sql",
                "task": state.get("normalized_query") or "",
                "filters": {},
                "depends_on": [],
            }
        ]
    return {"plan": clean, "sub_results": {}}
