# Validation and retries

We don’t show every draft answer blindly. A **validator** checks it against what the sub-agents actually returned.

## What the validator checks (`nodes/validate.py`)

A fast (router) LLM scores the draft answer:

| Check | Meaning |
|---|---|
| **grounded** | Numbers and claims trace back to `sql_*`, `code_*`, or `rag_*` — nothing invented |
| **complete** | Every part of the question was addressed |
| **format_ok** | Tables, units (₹ Lakh / Cr), citations where needed |

It also catches weak comparisons — e.g. treating a **strike revenue loss** the same as a **post-campaign taper** without explaining the method, or marketing spend that doesn’t match SQL.

## What happens on failure

1. **Validation fails** → increment `retry_count` → **planner runs again** with validator feedback (max 1 retry in `config/settings.yaml`)
2. **Still fails** → **degrade** (`nodes/degrade.py`) — partial answer with honest limits
3. **SQL agent** — up to 2 self-fix attempts on syntax/execution errors
4. **Code agent** — up to 2 self-fix attempts; must produce `result`
5. **RAG** — one query rewrite if too few relevant chunks

## Telemetry

Every LLM call is logged to `runs/telemetry.jsonl` (tokens, latency, cost, which node). The demo notebook rolls this up into a cost table.
