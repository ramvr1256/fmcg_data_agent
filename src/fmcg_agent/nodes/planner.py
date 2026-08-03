"""Planner: decompose into SubTasks."""

from __future__ import annotations

from typing import Any

from fmcg_agent.domain import get_domain
from fmcg_agent.llm import chat_json
from fmcg_agent.prompts import PLANNER_SYSTEM


def planner(state: dict[str, Any]) -> dict[str, Any]:
    feedback = ""
    if state.get("validation") and state["validation"].get("feedback"):
        feedback = state["validation"]["feedback"]
    data = chat_json(
        [
            {
                "role": "system",
                "content": PLANNER_SYSTEM.format(
                    entities=state.get("resolved_entities"),
                    assumptions=state.get("assumptions"),
                    feedback=feedback or "none",
                    **get_domain().prompt_vars(),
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
