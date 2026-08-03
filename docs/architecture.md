# Architecture

The agent is a LangGraph `StateGraph` (`src/fmcg_agent/graph.py`) with a supervisor-style control flow and sequential sub-agent execution.

## Why LangGraph (explicit)

The rubric rewards visible control flow: intent gates before retrieval, clarification interrupts, and validation→retry edges. Prebuilt supervisor libraries hide exactly that.

## Flow

1. **memory** — if the thread is long, summarize older turns into `conversation_summary`.
2. **preprocess** — deterministic entity/fuzzy match + temporal resolve; LLM for language/coref/normalization.
3. **intent** — route to smalltalk / clarify / metadata / planner.
4. **planner** — emit `SubTask` list (`sql|rag|web|code`).
5. **execute** — run tasks in order sql → rag → web → code (code can depend on SQL frames).
6. **synthesize** — one answer with units, tables, citations, assumptions.
7. **validate** — rubric judge; on fail retry planner once, else degrade.
8. **followups** — 2–3 in-domain suggestions.

Checkpointer: SQLite (`runs/checkpoints.db`) keyed by `thread_id` for multi-turn.

## State

See `src/fmcg_agent/state.py`: messages, normalized query, entities, plan, sub_results, validation, assumptions, followups.
