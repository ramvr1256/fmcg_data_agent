# Sub-agents

The **planner** (`nodes/planner.py`) decides *what* to fetch. The **execute** node (`nodes/execute.py`) runs tasks in this order:

**sql → rag → web → code**

RAG runs after SQL so numbers come from the warehouse first; documents explain *why* during synthesis. For “why did sales drop?” questions, the planner usually schedules both SQL and RAG.

---

## SQL (`agents/sql_agent.py`)

**Job:** Write and run a single `SELECT` against the warehouse.

- Safety checks in `tools/sql_safety.py`: read-only connection, allowed tables only, row cap, timeout
- Default database: local SQLite at `data/warehouse.db`
- Optional live **SQL Server** via `WAREHOUSE_URL` in `.env`
- **City → state fallback:** We don’t have city-level sales; “Mumbai revenue” rolls up to Maharashtra with a clear assumption

**Important rule:** One `fact_*` table per SQL task. If the question needs sales *and* marketing, the planner creates two SQL tasks and often a **code** task to combine them.

---

## RAG (`agents/rag_agent.py`)

**Job:** Find relevant document chunks and cite them.

- **Hybrid search:** dense embeddings (Chroma) + keyword (BM25) — see `config/settings.yaml`
- Filters: brand, region, tags, publish date
- Router LLM reranks and grades relevance; one query rewrite if results are thin
- Citations look like: `[D:doc_id §heading]`

---

## Web (`agents/web_agent.py`)

**Job:** Search the public web when internal data isn’t enough.

- Uses Tavily when `TAVILY_API_KEY` is set
- Without a key: returns “unavailable” honestly — the synthesizer won’t invent news

---

## Code (`agents/code_agent.py`)

**Job:** Math across multiple SQL result tables — YoY %, ROI, rankings, strike shortfall vs baseline.

- Runs in a restricted subprocess (`tools/sandbox.py`)
- SQL results are prepared by `tools/code_frames.py` with stable keys: `sql_0`, `sql_1`, … plus friendly aliases `data_a`, `data_b`
- Each key is also a **top-level variable** in the sandbox (so `sql_0.copy()` works)
- Generated code must set `result = {...}` with clear keys, e.g. `disruption_shortfall`, `post_campaign_taper`

**Comparative questions need different math:**

| Situation | What we compute |
|---|---|
| Strike / supply disruption | Revenue shortfall vs pre-event baseline across affected months |
| Post-campaign taper | Peak campaign month minus the month after — *not* the same as a strike loss |
| Marketing ROI | `(revenue − baseline) / total spend` for the campaign window |

---

## Metadata (`agents/metadata_agent.py`)

**Job:** Answer “what data do you have?” from the catalog.

No LLM-generated SQL — deterministic answers from `meta_kpi`, brands, periods, etc.
