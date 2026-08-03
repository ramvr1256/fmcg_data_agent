# Limitations

Honest trade-offs for this prototype:

1. **Sandbox** is process+AST restricted, not a container. Do not expose it to untrusted multi-tenant traffic as-is.
2. **Embeddings** use Chroma’s default ONNX MiniLM (no torch). Recall is good enough for 12 docs; production may want stronger API embeddings or a reranker.
3. **Sequential agents** simplify attribution and code←sql dependency, but add wall-clock latency vs parallel fan-out.
4. **LLM validator** is a heuristic quality gate, not a guarantee of factual correctness.
5. **Web search** requires Tavily; without a key the agent reports unavailability instead of inventing market news.
6. **Synthetic data** is frozen at `TODAY=2025-07-15`; “current” language is relative to that anchor.
7. **Chunk count** is modest because the corpus is small; filtering + grading matter more than raw chunk volume here.
