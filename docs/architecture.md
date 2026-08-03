# Architecture

The agent is built as a **LangGraph** workflow in `src/fmcg_agent/graph.py`. Think of it as a pipeline: each step does one job, and you can see every branch in the code (no hidden “magic supervisor” library).

## The flow (in plain English)

When you ask a question:

1. **Memory** — If the chat is very long, older turns get summarized so we don’t run out of context.
2. **Preprocess** — Fix typos, resolve brand names (“aquafiz” → AquaFizz), figure out dates (“last quarter”).
3. **Intent** — Decide *what kind* of question this is *before* touching the database or documents.
4. Then one of these paths:
   - **Small talk** — Hello, “what can you do?”, or politely decline off-topic requests.
   - **Clarify** — Ask one follow-up question when the query is too vague.
   - **Metadata** — Answer “what KPIs do you have?” from the catalog (no SQL).
   - **Data query** — Plan work, run sub-agents, write the answer, validate it.

For data questions, sub-agents run **one after another** in a fixed order: **SQL → RAG → web → code**. That order is intentional: numbers first, then documents for context, then optional web, then Python for math across multiple SQL results.

```
START → memory → preprocess → intent
  ├─ greeting / capability / out-of-scope → smalltalk → END
  ├─ needs clarification → clarify → END
  ├─ metadata → metadata_answer → followups → END
  └─ data query → planner → execute (sql → rag → web → code)
                         → synthesize → validate
                              ├─ pass → followups → END
                              ├─ fail (retries left) → planner again
                              └─ still fail → degrade (honest partial answer) → END
```

## What each step does

| Step | Role |
|---|---|
| **memory** | After 12 user turns, summarize older messages into `conversation_summary` |
| **preprocess** | Entities, aliases, dates, language, pronouns (“how does *that* compare?”) |
| **intent** | Route before any retrieval — avoids running SQL on “Hi!” |
| **planner** | Stronger LLM breaks the question into tasks: `sql`, `rag`, `web`, `code` |
| **execute** | Runs those tasks; code can use SQL results via `depends_on` |
| **synthesize** | One markdown answer merging all sub-results |
| **validate** | Fast LLM checks grounding, completeness, format |
| **followups** | Suggests 2–3 sensible next questions |

## Multi-turn chats

State lives in `src/fmcg_agent/state.py`: messages, entities, plan, sub-agent results, validation, assumptions, final answer.

Each chat thread has an ID (`thread_id`). The CLI command `/new` starts a fresh thread. History is stored in `runs/checkpoints.db` (SQLite checkpointer).

## Two model tiers

We use **two** LLM tiers on purpose — fast for routing, strong for hard work:

| Tier | Typical use | Env var |
|---|---|---|
| **Router** (fast, cheap) | Intent, grading, validation, follow-ups, memory | `ROUTER_MODEL` |
| **Worker** (stronger) | Planning, SQL, code, final synthesis | `WORKER_MODEL` |

Details and measured costs: [cost_latency_models.md](cost_latency_models.md).
