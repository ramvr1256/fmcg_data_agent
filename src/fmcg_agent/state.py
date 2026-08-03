"""Shared LangGraph state types."""

from __future__ import annotations

from typing import Any, Literal, TypedDict

from langgraph.graph import MessagesState


class SubTask(TypedDict, total=False):
    agent: Literal["sql", "rag", "web", "code"]
    task: str
    filters: dict[str, Any]
    depends_on: list[int]


class AgentState(MessagesState):
    """Full conversation + planning state for one thread."""

    normalized_query: str
    user_language: str
    resolved_entities: dict[str, Any]
    assumptions: list[str]
    intent: str
    clarification_question: str | None
    plan: list[SubTask]
    sub_results: dict[str, Any]
    validation: dict[str, Any] | None
    retry_count: int
    followups: list[str]
    conversation_summary: str
    final_answer: str
    turn_cost_usd: float
    turn_latency_ms: int
