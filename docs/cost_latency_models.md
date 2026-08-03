# Cost, latency, and model usage

## Tiering (the cost POV)

| Tier | Default model | Used for |
|---|---|---|
| Router | `cerebras/gpt-oss-120b` (fallback `anthropic/claude-haiku-4-5`) | preprocess, fuzzy-entity gate, intent, grade, validate, followups, memory |
| Worker | `anthropic/claude-sonnet-4-6` | planner, SQL gen, code gen, synthesis |

**Why Cerebras on the router:** most graph turns make several classify/grade calls. Cerebras is optimized for low latency, so wall-clock drops without touching SQL/synthesis quality. Keep a strong worker for the rubric-visible reasoning steps. If Cerebras is rate-limited, point `ROUTER_MODEL` at Haiku.

Expect most *calls* on the router, but most *spend* on the worker (Anthropic). That split is intentional.

Override via `.env` (`ROUTER_MODEL`, `WORKER_MODEL`, `CEREBRAS_API_KEY`).

## Measured numbers (from `runs/telemetry.jsonl`)

Snapshot after generating the pre-run demo notebook (includes demo Q1–Q14 + earlier smoke turns):

| Metric | Value |
|---|---|
| LLM calls logged | ~520 |
| Est. total cost | **~$2.61** |
| Est. total model latency | ~51 min of LLM time (wall clock lower due to sequential graph) |

### Spend by model (sum)

| Model | Cost (USD) | Latency (ms) |
|---|---:|---:|
| `anthropic/claude-sonnet-4-6` (worker) | ~2.19 | ~1.70M |
| `anthropic/claude-haiku-4-5` (router alt) | ~0.34 | ~0.37M |
| `cerebras/gpt-oss-120b` (router) | ~0.08 | ~0.98M |

Worker is ~84% of spend — expected, because planner/SQL/synthesis are the long prompts.

### Latency by node (mean, indicative)

| Node | Mean latency (ms) | Mean cost (USD) |
|---|---:|---:|
| `synthesize` | ~20,000 | ~0.022 |
| `code_agent` / fix | ~16–19,000 | ~0.020–0.029 |
| `planner` | ~6,500 | ~0.007 |
| `sql_agent` | ~3,200 | ~0.007 |
| `validate` / `preprocess` / `intent` | ~2–2.5k | ~0.001–0.003 |
| `memory` (rare) | ~2,200 | ~0.016 (large transcript) |

**Per-turn ballpark:** a simple greeting/metadata turn is often **<$0.01** and a few seconds; a hybrid SQL+RAG+code question can land around **$0.05–0.20** and 30–90s depending on retries and code self-correct.

Recompute anytime: run the telemetry rollup cell in `notebooks/demo.ipynb`, or inspect `runs/telemetry.jsonl` / `runs/demo_cost_summary.json`.

## Latency budget (target)

- preprocess + intent: keep under ~1.5–3s combined on a fast router
- sequential sub-agents trade latency for deterministic telemetry attribution
- parallel `Send()` fan-out is a documented stretch goal

## Telemetry

Every LLM call logs to `runs/telemetry.jsonl`: tokens, latency_ms, cost_usd (`litellm.completion_cost`), node, model. The CLI prints a per-turn estimate; the demo notebook aggregates a table.

## Trade-offs

1. **Tiering** cuts cost vs an all-Sonnet graph without visibly hurting SQL/synthesis.
2. **Sequential agents** make attribution clear but add wall-clock vs parallel fan-out.
3. **Validation retry** can double a turn’s cost when it fires — capped at one retry in settings.
4. **Local embeddings** (Chroma MiniLM) are free/offline; weaker recall than paid embedding APIs on large corpora.

## Prompt caching

Static DDL / KPI blocks in the SQL prompt are good cache candidates on providers that support it — would cut worker input tokens on repeated SQL turns.
