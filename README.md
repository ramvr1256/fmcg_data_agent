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

### Drop-folder ingest (CSV + PDF/MD/DOCX)

```bash
# Put files in ./inbox (or omit DIR to use data/raw + data/documents)
make ingest DIR=./inbox
# Review data/semantic/manifest.yaml + data/ingest_report.md
make ingest-accept
make chat
```

`make ingest` runs Phase A (profile/load/chunk) + Phase B (semantic layer), then indexes with Contextual Retrieval prefixes, BM25, and hybrid+rerank retrieval. Use `INGEST_FLAGS="--skip-llm --auto-accept"` for a fast offline path.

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
| `sql` | Text-only SQLite SELECT with AST safety checks |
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

See `DESIGN.md` §9.3. Demo questions live in `notebooks/demo.ipynb`.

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
