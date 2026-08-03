# Cost, latency, and models

## Why two model tiers?

Most turns trigger several **small** LLM calls (intent, grading, validation). Those use a **fast router** model. Hard work — planning, SQL, code, writing the final answer — uses a **stronger worker** model.

| Tier | Default (override in `.env`) | Used for |
|---|---|---|
| **Router** | `openai/gpt-4o-mini` or Cerebras / Haiku | preprocess, intent, RAG grade, validate, followups, memory |
| **Worker** | `anthropic/claude-sonnet-4-6` | planner, SQL, code, synthesis |

**Tip:** If Cerebras rate-limits you, set `ROUTER_MODEL=openai/gpt-4o-mini` in `.env` (as in the sample `.env`).

Most *calls* hit the router; most *spend* is on the worker. That’s by design.

---

## Measured numbers (from `runs/telemetry.jsonl`)

Snapshot after generating the pre-run demo notebook (demo Q1–Q14 + smoke runs):

| Metric | Value |
|---|---|
| LLM calls logged | ~520 |
| Estimated total cost | **~$2.61** |
| Total model time | ~51 min of LLM latency (wall clock is lower — some steps run in sequence) |

### Spend by model

| Model | Cost (USD) | Latency (ms) |
|---|---:|---:|
| `anthropic/claude-sonnet-4-6` (worker) | ~2.19 | ~1.70M |
| `anthropic/claude-haiku-4-5` (router alt) | ~0.34 | ~0.37M |
| `cerebras/gpt-oss-120b` (router) | ~0.08 | ~0.98M |

Worker ≈ **84%** of spend — expected, because planner/SQL/synthesis have the longest prompts.

### Typical latency per node (mean)

| Node | Mean latency | Mean cost |
|---|---:|---:|
| `synthesize` | ~20s | ~$0.022 |
| `code_agent` | ~16–19s | ~$0.020–0.029 |
| `planner` | ~6.5s | ~$0.007 |
| `sql_agent` | ~3.2s | ~$0.007 |
| `validate` / `intent` | ~2–2.5s | ~$0.001–0.003 |

**Per question (rough):** a greeting might be **&lt;$0.01** and a few seconds; a heavy SQL + RAG + code question might be **$0.05–0.20** and 30–90 seconds (retries add more).

Recompute: telemetry cell in `notebooks/demo.ipynb`, or inspect `runs/telemetry.jsonl`.

---

## Design trade-offs

1. **Tiering** — Cuts cost vs using Sonnet for everything, without hurting SQL/synthesis much.
2. **Sequential sub-agents** — Easier to debug and attribute cost; slower than parallel fan-out.
3. **One validation retry** — Can double cost on a bad turn; capped in settings.
4. **Local embeddings** (Chroma MiniLM) — Free and offline; weaker on huge corpora than paid embedding APIs.

## Future: prompt caching

Static DDL and KPI blocks in the SQL prompt are good candidates for provider-side caching — would shrink worker input tokens on repeat SQL questions.
