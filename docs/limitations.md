# Limitations

This is an assignment prototype. These are the main honest limits:

1. **Code sandbox** — AST checks + subprocess timeout only; not Docker-level isolation.
2. **Sequential sub-agents** — SQL always before RAG; simpler to reason about, slower than parallel runs.
3. **Docs don’t feed SQL** — Documents explain answers at synthesis time; they don’t change generated SQL.
4. **LLM validator** — A useful quality gate, not a mathematical proof.
5. **Small document set** — ~12 docs with local MiniLM + BM25 works well here; a 100k-doc corpus would need stronger embeddings and eval.
6. **Web search** — Needs `TAVILY_API_KEY`; without it the agent says so explicitly.
7. **Fixed “today”** — `TODAY=2025-07-15` so relative dates are reproducible in demos.
8. **SQL Server** — Supported as a stretch path; the graded demo runs on SQLite.

More on cost/latency trade-offs: [cost_latency_models.md](cost_latency_models.md).
