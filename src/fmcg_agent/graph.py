"""LangGraph wiring for the enterprise QnA agent."""

from __future__ import annotations

from typing import Any, Literal

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from fmcg_agent.config import get_settings, resolve_path
from fmcg_agent.nodes.clarify import clarify
from fmcg_agent.nodes.degrade import degrade
from fmcg_agent.nodes.execute import run_subagents
from fmcg_agent.nodes.followups import followups
from fmcg_agent.nodes.intent import intent_gate
from fmcg_agent.nodes.memory import maybe_trim_memory
from fmcg_agent.nodes.planner import planner
from fmcg_agent.nodes.preprocess import preprocess
from fmcg_agent.nodes.smalltalk import smalltalk
from fmcg_agent.nodes.synthesize import metadata_answer, synthesize
from fmcg_agent.nodes.validate import validate
from fmcg_agent.state import AgentState


def _route_intent(state: AgentState) -> Literal[
    "smalltalk", "clarify", "metadata", "planner"
]:
    intent = state.get("intent") or "data_query"
    if intent in {"greeting", "capability", "out_of_scope"}:
        return "smalltalk"
    if intent == "needs_clarification":
        return "clarify"
    if intent == "metadata":
        return "metadata"
    return "planner"


def _route_validation(state: AgentState) -> Literal["followups", "planner", "degrade"]:
    validation = state.get("validation") or {}
    if validation.get("verdict") == "pass":
        return "followups"
    retries = int(state.get("retry_count") or 0)
    max_retries = int(get_settings()["retries"]["validation"])
    if retries < max_retries:
        return "planner"
    return "degrade"


def _bump_retry(state: AgentState) -> dict[str, Any]:
    return {"retry_count": int(state.get("retry_count") or 0) + 1}


def build_graph(checkpointer: Any | None = None):
    """Compile the supervisor graph."""
    g = StateGraph(AgentState)
    g.add_node("memory", maybe_trim_memory)
    g.add_node("preprocess", preprocess)
    g.add_node("intent", intent_gate)
    g.add_node("smalltalk", smalltalk)
    g.add_node("clarify", clarify)
    g.add_node("metadata", metadata_answer)
    g.add_node("planner", planner)
    g.add_node("execute", run_subagents)
    g.add_node("synthesize", synthesize)
    g.add_node("validate", validate)
    g.add_node("bump_retry", _bump_retry)
    g.add_node("degrade", degrade)
    g.add_node("followups", followups)

    g.add_edge(START, "memory")
    g.add_edge("memory", "preprocess")
    g.add_edge("preprocess", "intent")
    g.add_conditional_edges(
        "intent",
        _route_intent,
        {
            "smalltalk": "smalltalk",
            "clarify": "clarify",
            "metadata": "metadata",
            "planner": "planner",
        },
    )
    g.add_edge("smalltalk", END)
    g.add_edge("clarify", END)
    g.add_edge("metadata", "followups")
    g.add_edge("planner", "execute")
    g.add_edge("execute", "synthesize")
    g.add_edge("synthesize", "validate")
    g.add_conditional_edges(
        "validate",
        _route_validation,
        {
            "followups": "followups",
            "planner": "bump_retry",
            "degrade": "degrade",
        },
    )
    g.add_edge("bump_retry", "planner")
    g.add_edge("degrade", "followups")
    g.add_edge("followups", END)

    if checkpointer is None:
        import sqlite3

        path = resolve_path("checkpoints")
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), check_same_thread=False)
        checkpointer = SqliteSaver(conn)

    return g.compile(checkpointer=checkpointer)


_APP = None


def get_app():
    global _APP
    if _APP is None:
        _APP = build_graph()
    return _APP


def ask(question: str, *, thread_id: str = "default") -> dict[str, Any]:
    """Convenience API for CLI/notebook — streams node updates for live progress."""
    import uuid

    from langchain_core.messages import HumanMessage

    from fmcg_agent.progress import NODE_LABELS, end_turn, start_turn, step

    turn_id = str(uuid.uuid4())[:8]
    start_turn(question=question, thread_id=thread_id, turn_id=turn_id)
    app = get_app()
    config = {"configurable": {"thread_id": thread_id}}
    payload = {
        "messages": [HumanMessage(content=question)],
        "retry_count": 0,
        "assumptions": [],
        "followups": [],
        "sub_results": {},
        "plan": [],
        "conversation_summary": "",
        "final_answer": "",
    }

    result: dict[str, Any] = {}
    try:
        for update in app.stream(payload, config=config, stream_mode="updates"):
            for node_name, node_state in update.items():
                label = NODE_LABELS.get(node_name, node_name)
                detail = ""
                if isinstance(node_state, dict):
                    if node_name == "intent" and node_state.get("intent"):
                        detail = f"→ {node_state['intent']}"
                    elif node_name == "planner" and node_state.get("plan"):
                        agents = [t.get("agent") for t in node_state["plan"]]
                        detail = f"→ {agents}"
                    elif node_name == "validate" and node_state.get("validation"):
                        detail = f"→ {node_state['validation'].get('verdict')}"
                step(node_name, f"{label} {detail}".strip())
                if isinstance(node_state, dict):
                    result.update(node_state)
        # Final full state (messages etc.) via get_state when available
        try:
            snap = app.get_state(config)
            if snap and snap.values:
                result = dict(snap.values)
        except Exception:
            pass
        end_turn(ok=True)
    except Exception as e:  # noqa: BLE001
        end_turn(ok=False, detail=str(e))
        raise
    return result
