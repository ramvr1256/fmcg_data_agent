# NovaCare FMCG Enterprise QnA Agent

Supervisor + sub-agent prototype for a fictional Indian FMCG company (**NovaCare Consumer Goods**). Answers business questions by combining SQL warehouse retrieval, document RAG, optional web search, and sandboxed Python analytics.

Built for the AI Engineer assignment — see `ASSIGNMENT.md` and `DESIGN.md`.

## Quickstart

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Required for worker quality: ANTHROPIC_API_KEY (or change WORKER_MODEL)
# Required for fast router:    CEREBRAS_API_KEY
make data              # CSVs + docs + SQLite
make index             # Chroma index
make chat              # interactive CLI
make test              # unit tests (no API key needed for most)
```

### Drop-folder ingest (FMCG datasets)

This agent is an **FMCG-domain** QnA system. Put FMCG CSVs/docs in `inbox/<dataset>/`:

```bash
python scripts/generate_inbox_novacare_fmcg.py   # sample NovaCare FMCG pack
make ingest-list
make ingest DIR=./inbox/novacare_fmcg
make ingest-accept
make chat
```

SQL guardrails reject multi-fact joins without month alignment (prevents Cartesian fan-out).
Use `INGEST_FLAGS="--skip-llm --auto-accept"` for a fast offline path.

### Live SQL Server warehouse

Set a SQLAlchemy URL (read-only login) and ingest metadata from the server:

```bash
# .env
WAREHOUSE_URL=mssql+pyodbc://user:pass@host:1433/db?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=yes
pip install sqlalchemy pyodbc   # or pymssql for mssql+pymssql://

make ingest DIR=./inbox/novacare_fmcg   # docs from inbox; tables from SQL Server
make ingest-accept
make chat
```

Or pass once: `python scripts/ingest.py --dir ./inbox/novacare_fmcg --warehouse-url 'mssql+…'`.

Filters live in `config/settings.yaml` under `warehouse:` (schemas, include/exclude tables) or in `inbox/<dataset>/domain.yaml`:

```yaml
warehouse:
  url_env: WAREHOUSE_URL
  schemas: [dbo]
  include_tables: [fact_%, dim_%, meta_%]
  exclude_tables: [tmp_%, staging_%]
```

Chat-time SQL still uses the same safety layer; SQLite-dialect SELECTs are transpiled to T-SQL.


Optional: `TAVILY_API_KEY` for the web sub-agent (degrades gracefully without it).

Default models: router `cerebras/gpt-oss-120b`, worker `anthropic/claude-sonnet-4-6` (override in `.env`).

## Architecture

```
START → memory → preprocess → intent
  ├─ greeting / capability / OOS → smalltalk → END
  ├─ needs_clarification → clarify → END
  ├─ metadata → metadata_agent → followups → END
  └─ data_query → planner → [sql → rag → web → code]
                         → synthesize → validate
                              ├─ pass → followups → END
                              ├─ fail + retries left → planner
                              └─ exhausted → degrade → followups → END
```

Sub-agents:

| Agent | Role |
|---|---|
| `sql` | Text-only SELECT (SQLite or live SQL Server) with AST safety checks |
| `rag` | Hybrid dense+BM25 → rerank → grade + citations |
| `web` | Tavily search (or transparent unavailable) |
| `code` | Pandas math in a restricted subprocess |
| `metadata` | Deterministic catalog answers (no LLM SQL) |

## Data story

Synthetic star schema (24 months, 5 brands, 4 regions × 3 states, 3 channels) plus 12 markdown documents. Planted overlapping narratives:

| Event | Structured effect | Document |
|---|---|---|
| AquaFizz South distributor strike (Apr–May 2025) | Units ×0.55 | DOC-003 + QBR |
| CrunchOn IPL West campaign | Spend ×3, units ×1.4 | campaign postmortem |
| PureHome East flood (Sep–Oct 2024) | Units ×0.6 | supply incident |
| GlowVeda relaunch | Units +25%, MRP +5% | strategy |
| Dentyl Herbal launch | Ramp Jan–Apr 2025 | launch plan |
| PureHome +3% price | Mild elasticity | pricing policy |

## Requirement traceability

Demo questions: `notebooks/demo.ipynb` (pre-run outputs committed). Full matrix:

| Assignment bullet | Where | Demo # |
|---|---|---|
| Single & multi-turn | checkpointer + `thread_id` | 3–5 |
| Greeting / capability / OOS | `intent_gate` + `smalltalk` | 1, 13 |
| Intent validation before retrieval | intent before planner in graph | 11 |
| Clarification | `clarify` node | 11 |
| Contextual follow-ups (history) | preprocess coref | 4, 5 |
| Aliases / abbreviations / typos | `entity_registry` + rapidfuzz | 3 |
| Multilingual / mixed | preprocess + synthesize mirror | 6 |
| Context preservation | checkpointer state | 4, 14 |
| SQL safety | `sql_safety` + read-only backend | tests |
| Structured + unstructured, multi-source | sql / rag / web / code | 5, 7 |
| Citations | synthesize citation scheme | 5, 7, 10 |
| Hybrid retrieval | planner multi-task | 5, 7 |
| Validation / retry / quality eval | validate → planner loop | graph |
| Markdown tables + units | `formatting.py` + synth rules | 4, 7 |
| Temporal reasoning | temporal resolver + FY logic | 3, 4, 9 |
| Follow-up suggestions | `followups` node | all |
| Memory optimization | `memory` summarize/trim | 14 |
| Metadata queries / discovery | `metadata_agent` | 2 |
| Multi-KPI / dims / hierarchy | star schema + meta tables | 4, 7 |
| Analytical comparisons | planner + code agent | 4, 7 |
| Hierarchy-aware fallback | sql_agent city→state | 8 |
| Doc filtering (metadata/tags/recency) | RAG filters | 12 |
| Transparent assumptions/limits | assumptions block + degrade | 3, 8, 10 |
| Graceful unsupported handling | degrade + keyless web | 10, 13 |

## Docs

| File | Topic |
|---|---|
| `docs/architecture.md` | Graph topology |
| `docs/data_design.md` | Schema + planted events |
| `docs/conversation_layer.md` | Intent, clarify, multilingual |
| `docs/sub_agents.md` | SQL/RAG/web/code |
| `docs/validation_and_retries.md` | Quality loop |
| `docs/security.md` | SQL + sandbox |
| `docs/cost_latency_models.md` | Model tiering POV |
| `docs/limitations.md` | Honest trade-offs |
| `docs/ingestion_and_scale.md` | Folder ingest, chunking, Contextual Retrieval + reranker plan |

## Design highlights

- **LangGraph** explicit `StateGraph` (not a hidden supervisor lib) so intent gates and validate→retry edges are visible.
- **Model tiering** via LiteLLM: fast Cerebras router for classify/grade; stronger Anthropic worker for plan/SQL/code/synth.
- **Embeddings**: Chroma default ONNX MiniLM (no torch) for a light local install.
- **Time anchor**: `TODAY=2025-07-15`, Indian FY Apr–Mar, so “last quarter” is deterministic.
