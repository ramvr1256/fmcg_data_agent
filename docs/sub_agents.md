# Sub-agents

## SQL (`agents/sql_agent.py`)

Worker model writes one SELECT. `tools/sql_safety.py` rejects non-SELECT / unknown tables / stacked statements. Read-only SQLite URI + row cap + timeout. Empty results may trigger hierarchy-aware fallback messaging.

## RAG (`agents/rag_agent.py`)

Chroma retrieval with metadata filters, router-model relevance grading, one query rewrite if too few relevant chunks. Citations `[D:doc_id §heading]`.

## Web (`agents/web_agent.py`)

Tavily when `TAVILY_API_KEY` is set; otherwise returns a clear “unavailable” error for synthesis to surface.

## Code (`agents/code_agent.py`)

Generates short pandas/numpy code; `tools/sandbox.py` validates AST (blocks `os`/`open`/etc.) and runs in a subprocess with timeout. Result must land in `result`.

## Metadata (`agents/metadata_agent.py`)

Pure Python catalog answers — no LLM SQL generation (cheap and exact).
