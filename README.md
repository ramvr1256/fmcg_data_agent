# NovaCare FMCG Enterprise QnA Agent

A conversational analytics agent for a fictional Indian FMCG company (**NovaCare Consumer Goods**). It answers business questions by combining:

- **SQL** — sales, marketing, inventory from a warehouse  
- **Documents** — QBRs, incident reports, campaign post-mortems (with citations)  
- **Web** — optional external search (Tavily)  
- **Python** — YoY, ROI, rankings, and cross-table math in a sandbox  

Built for the AI Engineer assignment — see `ASSIGNMENT.md` and `DESIGN.md`.

---

## Quickstart (5 commands)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Add ANTHROPIC_API_KEY (worker) and a router key — see .env.example
make data              # CSVs + docs + SQLite warehouse
make index             # document search index
make chat              # interactive CLI
make test              # unit tests (most work without API keys)
```

**Demo notebook (pre-run examples):** open `notebooks/demo.ipynb` — 14 assignment demos plus **complex multi-agent queries** for reviewers.

---

## Try it: drop-folder ingest

Put FMCG CSVs and docs in `inbox/<dataset>/`:

```bash
python scripts/generate_inbox_novacare_fmcg.py   # sample NovaCare pack
make ingest-list
make ingest DIR=./inbox/novacare_fmcg
make ingest-accept
make chat
```

SQL guardrails block unsafe multi-fact joins without proper month alignment.  
Fast offline path: `INGEST_FLAGS="--skip-llm --auto-accept"`.

---

## Optional: live SQL Server

Point at a read-only warehouse (credentials in `.env` only):

```bash
# .env
WAREHOUSE_URL=mssql+pyodbc://user:pass@host:1433/db?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=yes
pip install sqlalchemy pyodbc

make ingest DIR=./inbox/novacare_fmcg   # profiles remote tables; docs from inbox
make ingest-accept
make chat
```

Filters: `config/settings.yaml` → `warehouse:` or `inbox/<dataset>/domain.yaml`.

---

## How a question flows

```
You ask → memory → preprocess → intent
  → greeting / clarify / metadata / OR full data path
  → planner → sql → rag → web → code → synthesize → validate → answer + follow-ups
```

| Agent | What it does |
|---|---|
| `sql` | Safe SELECT on SQLite or SQL Server |
| `rag` | Hybrid doc search + citations |
| `web` | Tavily (or honest “unavailable”) |
| `code` | Pandas math across SQL results |
| `metadata` | “What KPIs do you have?” — no LLM SQL |

Details: **[docs/README.md](docs/README.md)**

---

## The data story

Synthetic star schema (24 months, 5 brands, 4 regions) plus 12 markdown docs. **The same events appear in both** — so you can ask “why did South dip?” and get SQL numbers *and* an incident report citation.

| Event | In the numbers | In documents |
|---|---|---|
| AquaFizz South strike (Apr–May 2025) | Units ~×0.55 | distributor incident memo |
| CrunchOn IPL West (Mar–May 2025) | Spend ×3, units ×1.4 | campaign post-mortem |
| PureHome East flood (Sep–Oct 2024) | Units ×0.6 | supply incident |
| GlowVeda relaunch | Units +25% | strategy doc |
| Dentyl launch | Ramp Jan–Apr 2025 | launch plan |
| PureHome price +3% | Mild elasticity | pricing policy |

---

## Assignment traceability

Pre-run demos: `notebooks/demo.ipynb`. Full mapping:

| Assignment bullet | Where | Demo # |
|---|---|---|
| Single & multi-turn | checkpointer + `thread_id` | 3–5 |
| Greeting / capability / OOS | `intent_gate` + `smalltalk` | 1, 13 |
| Intent validation before retrieval | intent before planner | 11 |
| Clarification | `clarify` node | 11 |
| Contextual follow-ups | preprocess coref | 4, 5 |
| Aliases / typos | `entity_registry` + rapidfuzz | 3 |
| Multilingual / mixed | preprocess + synthesize | 6 |
| Context preservation | checkpointer | 4, 14 |
| SQL safety | `sql_safety` + read-only DB | tests |
| Structured + unstructured | sql / rag / web / code | 5, 7 |
| Citations | synthesize | 5, 7, 10 |
| Hybrid retrieval | planner multi-task | 5, 7 |
| Validation / retry | validate → planner | graph |
| Markdown tables + units | `formatting.py` | 4, 7 |
| Temporal reasoning | temporal resolver + FY | 3, 4, 9 |
| Follow-up suggestions | `followups` | all |
| Memory optimization | `memory` summarize | 14 |
| Metadata / discovery | `metadata_agent` | 2 |
| Multi-KPI / hierarchy | star schema + meta | 4, 7 |
| Analytical comparisons | planner + code | 4, 7, **complex** |
| Hierarchy fallback | sql city→state | 8 |
| Doc filtering | RAG filters | 12 |
| Assumptions / limits | assumptions + degrade | 3, 8, 10 |
| Graceful unsupported | degrade + keyless web | 10, 13 |

---

## Documentation

Start at **[docs/README.md](docs/README.md)**.

| File | Topic |
|---|---|
| `docs/architecture.md` | Graph flow |
| `docs/conversation_layer.md` | Intent, clarify, memory |
| `docs/sub_agents.md` | SQL / RAG / web / code |
| `docs/data_design.md` | Schema + planted events |
| `docs/validation_and_retries.md` | Quality loop |
| `docs/security.md` | SQL + sandbox |
| `docs/cost_latency_models.md` | Models + measured cost |
| `docs/limitations.md` | Trade-offs |
| `docs/ingest.md` | Drop-folder ingest |

---

## Design highlights

- **LangGraph** — explicit graph so intent gates and retry loops are visible in code  
- **Two model tiers** — fast router (intent/validate) + strong worker (plan/SQL/synth) via LiteLLM  
- **Local embeddings** — Chroma + MiniLM (no torch) for a light install  
- **Fixed clock** — `TODAY=2025-07-15`, Indian FY Apr–Mar — “last quarter” is deterministic in demos  

Optional: `TAVILY_API_KEY` for web. Override models in `.env` (`ROUTER_MODEL`, `WORKER_MODEL`).
