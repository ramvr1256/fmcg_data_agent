# Cost, latency, and model usage

## Tiering (the cost POV)

| Tier | Default model | Used for |
|---|---|---|
| Router | `cerebras/gpt-oss-120b` | preprocess, fuzzy-entity gate, intent, grade, validate, followups, memory |
| Worker | `anthropic/claude-sonnet-4-6` | planner, SQL gen, code gen, synthesis |

**Why Cerebras on the router:** most graph turns make several classify/grade calls. Cerebras is optimized for low latency, so wall-clock drops without touching SQL/synthesis quality. Keep a strong worker for the rubric-visible reasoning steps.

Expect most *calls* on the router, but most *spend* on the worker (Anthropic). That split is intentional.

Override via `.env` (`ROUTER_MODEL`, `WORKER_MODEL`, `CEREBRAS_API_KEY`). Other public Cerebras options: `cerebras/gemma-4-31b`. Or `anthropic/claude-haiku-4-5` if no Cerebras key.

Note: older Llama ids (`llama-3.3-70b`, `llama3.1-8b`) are no longer on Cerebras public endpoints.

## Latency budget (target)

- preprocess + intent: keep under ~1.5s combined when using Haiku
- sequential sub-agents trade latency for deterministic telemetry attribution
- parallel `Send()` fan-out is a documented stretch goal

## Telemetry

Every LLM call logs to `runs/telemetry.jsonl`: tokens, latency_ms, cost_usd (`litellm.completion_cost`), node, model. The CLI prints a per-turn estimate; the demo notebook aggregates a table.

## Prompt caching

Static DDL / KPI blocks in the SQL prompt are good cache candidates on providers that support it — would cut worker input tokens on repeated SQL turns.
