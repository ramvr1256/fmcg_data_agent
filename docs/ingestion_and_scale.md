# Document ingestion & scale (quality / cost)

This note captures two design targets for evolving the NovaCare QnA agent into a **drop-folder → ready agent** system:

1. How ingestion should work when raw files are placed in one folder  
2. How to keep **quality** and **cost** healthy when the document corpus (and tables) get very large  

---

## 1. Ingestion: raw folder → ready agent

### Goal

User drops files into one directory, runs one command, and the agent can answer using:

- structured tables (CSV → warehouse)
- unstructured docs (PDF / DOCX / MD → searchable chunks + catalog)
- a **semantic layer** (metadata the planner/SQL/RAG prompts actually use)

```bash
make ingest DIR=./inbox
make chat
```

Suggested inbox layout (flexible):

```
inbox/
├── *.csv              # tables
├── *.pdf *.docx *.md  # documents
└── domain.yaml        # optional hints (domain name, timezone, FY)
```

### Pipeline (two phases)

#### Phase A — Deterministic (no LLM required)

| Step | Structured (CSV **or** live SQL Server) | Documents (PDF/DOCX/MD) |
|---|---|---|
| Discover | List CSVs, sanitize table names **or** `INFORMATION_SCHEMA` via `WAREHOUSE_URL` | List docs, hash for versioning |
| Load / extract | Infer types from samples; load into SQLite **or** profile remote tables (no full copy) | Extract text (pdfminer/unstructured/python-docx) |
| Profile | null%, cardinality, top values, date candidates, PK/FK guesses | page/section counts, language guess |
| Chunk | n/a | Split by headings / pages / ~400–800 token windows with overlap |
| Persist | `data/warehouse.db` (+ raw copies) **or** `manifest.warehouse` pointer (URL in env only) | `data/documents/` normalized text + source pointers |

**Live SQL Server:** set `WAREHOUSE_URL` (SQLAlchemy, e.g. `mssql+pyodbc://…`). Ingest scans schemas/tables, writes the same semantic artifacts, and chat executes read-only SELECTs against the server (SQLite-dialect SQL is transpiled to T-SQL). See README + `docs/security.md`.

Artifacts written even if LLM is offline:

- `data/ingest/<ingest_id>/schema_profile.json`
- `data/ingest/<ingest_id>/doc_inventory.json`
- `data/ingest_report.md` (what was found, warnings)

#### Phase B — LLM semantic enrichment (router/worker)

Using profiles + sample rows + doc excerpts, generate a reviewable semantic layer:

| Artifact | Purpose at query time |
|---|---|
| Table/column descriptions | SQL generation context |
| Metrics (formula, unit, grain) | KPI discovery + safe aggregations |
| Dimensions + hierarchies | Fallbacks (e.g. city → state) |
| Entity registry + aliases | Typos/abbreviations |
| Join graph (allowlisted) | Stop hallucinated joins |
| Doc catalog (type, tags, entities, period, published) | Metadata filters before vector search |
| Capability card | Greeting / “what can you answer?” |

Output (human-reviewable):

```
data/semantic/
├── manifest.yaml          # accept / edit / reject UI-friendly
├── metrics.yaml
├── entities.json
└── documents_catalog.json
```

Then index:

- Embed doc chunks → Chroma (or equivalent) under `chroma/`
- Point agent prompts at the semantic layer instead of hard-coded NovaCare DDL

### Supported document types

Ingest should accept a mixed inbox; normalize everything to **text + structure**, then one common chunk/embed path.

| Format | Extractor (typical) | What we preserve |
|---|---|---|
| `.md` / `.markdown` | Read as-is | Headings (`#`), lists, tables as text |
| `.pdf` | `pymupdf` / pdfplumber / unstructured | Page number, optional outline/bookmarks; text order best-effort |
| `.docx` | `python-docx` | Paragraphs + heading styles |
| `.txt` / `.csv` as doc | Plain read | Optional: treat long CSV narratives as docs (rare) |
| `.html` (optional later) | BeautifulSoup / trafilatura | Main content, strip nav |

**Normalization rule:** every file becomes a canonical record:

```text
doc_id, source_path, source_type (pdf|md|docx), title, raw_text, structure[]
```

`structure[]` = ordered blocks with `{heading_path, page?, text}` so chunking is format-agnostic after extract.

Scanned PDFs (image-only): OCR pass (e.g. tesseract) or flag in `ingest_report.md` as low-quality extract.

---

### How the whole document path works (end-to-end)

```text
 inbox/*.pdf | *.md | *.docx
              │
              ▼
        1. Extract     → plain text + page/heading structure
              │
              ▼
        2. Chunk       → small passages + metadata (strategy below)
              │
              ▼
        3. Enrich      → tags, entities, doc_type, period (rules + LLM)
              │
              ▼
        4. Embed       → one vector per chunk
              │
              ▼
        5. Index       → Chroma (vectors) + doc catalog (filters)
              │
              ▼
         ready for chat
              │
              ▼  (each question)
   filters → vector top-k → (hybrid/rerank) → grade → cite in answer
```

Yes: chunks are stored as **vector embeddings**. At answer time only the nearest / filtered chunks enter the LLM — not the whole PDF.

---

### Chunking strategy (recommended)

Use a **structure-first, size-second** strategy. Same logic for PDF/MD/DOCX after extraction.

#### Principles

1. **Prefer natural boundaries** (headings, pages, paragraphs) over blind character cuts.  
2. **Target size** ~400–800 tokens per chunk (≈300–600 words). Too small → no context; too big → noisy retrieval + costly prompts.  
3. **Overlap** ~50–80 tokens between adjacent windows so sentences on boundaries aren’t lost.  
4. **Carry metadata on every chunk** so filters and citations work without reading neighbors.  
5. **Keep tables/figures as atomic as possible** (don’t split a markdown/HTML table mid-row).

#### Algorithm (default)

```text
for each document:
  1. Build a section tree from headings
     - MD: ATX heading lines
     - DOCX: Heading 1/2/3 styles
     - PDF: bookmarks/outline if present, else form sections by page
            or by whitespace/title heuristics

  2. For each leaf section (heading path + body):
     a. If section ≤ max_tokens → one chunk
     b. Else split on paragraphs
     c. If a paragraph still too long → sliding window with overlap
     d. Prefix each chunk text with breadcrumb:
        "[Doc Title] > Section > Subsection"

  3. Special cases:
     - Title page / TOC → skip or one tiny metadata chunk
     - Bullet-only sections → keep with parent heading
     - Very short docs (< max_tokens) → single chunk
```

#### Per-format nuances

| Format | Chunking nuance |
|---|---|
| **Markdown** | Best case: split on `##` / `###` first (what we do today in `vectorstore.py`), then window long sections. Front-matter → doc-level metadata, not a chunk. |
| **PDF** | Always store `page_start` / `page_end` on the chunk for citations. If no outline, chunk by page groups (e.g. 1 page if dense, or merge short pages). Avoid cutting mid-sentence when possible. |
| **DOCX** | Use style-based headings like MD; if styles missing, paragraph windows. |

#### Chunk metadata (minimum)

```yaml
doc_id: DOC-003
source_path: inbox/aquafizz_incident.pdf
source_type: pdf
title: AquaFizz South Distributor Disruption
heading: Impact
heading_path: ["Incident Report", "Impact"]
page_start: 2
page_end: 2
doc_type: incident_report          # from catalog / LLM
brands: [AquaFizz]
regions: [South]
period_start: 2025-04
period_end: 2025-05
published: 2025-06-02
tags: [supply-chain, distribution]
ingest_id: 2026-08-02T12-00
```

Citations at answer time can then look like:  
`[D:DOC-003 §Impact p.2]` for PDF, or `[D:DOC-003 §Impact]` for MD.

#### Strategies we explicitly avoid as defaults

| Strategy | Why not default |
|---|---|
| Fixed 500-char cuts only | Splits mid-thought; weak for policies/QBRs |
| One embedding per whole file | Fails on long PDFs; retrieval too coarse |
| Sentence-only tiny chunks | Loses “why” context; more chunks to search |
| LLM-chunk every page at ingest | Expensive at scale; use rules first, LLM for catalog |

Optional later: **parent–child chunking** (small child for search, return larger parent for synthesis) when corpus gets large.

---

### Project-suited retrieval stack (locked plan)

For this agent (hybrid SQL + docs, FMCG/enterprise QnA), the default RAG stack is:

**structure-aware chunking → Contextual Retrieval (Anthropic) → hybrid recall → reranker → small prompt set**

This matches Anthropic’s [Contextual Retrieval](https://www.anthropic.com/engineering/contextual-retrieval) findings and fits our need for accurate “why did X happen?” answers grounded in incident/QBR/policy docs.

#### A. Structured metadata (filters) — keep

Chroma/catalog fields: `doc_id`, `doc_type`, brands, regions, tags, period, published, page/heading.  
Used to **narrow** search before/with vectors. Does not replace situating context inside the embedding text.

#### B. Contextual Retrieval (ingest-time) — default ON

Problem: a bare chunk like `Units fell sharply in April–May` loses brand/region/doc identity after splitting.

**Plan (best suited here):**

1. After chunking, for each chunk call a cheap model (router tier: Cerebras / Haiku) with:
   - full document text (or large prefix + section tree), prompt-cached per doc  
   - the chunk text  
2. Model returns a **50–100 token situating prefix**, e.g.  
   `This chunk is from AquaFizz South distributor incident report (DOC-003), Impact section, Apr–May 2025.`  
3. Build `contextual_text = prefix + "\n\n" + chunk_text`  
4. **Embed `contextual_text`** (Contextual Embeddings)  
5. Also index `contextual_text` for **BM25 / keyword** (Contextual BM25)  
6. Store separately: `raw_chunk` (for clean citation display) + `context_prefix` + metadata  

**Cost control:** one full-doc cache per file; only chunk-specific suffix varies. Skip contextualization for tiny single-chunk docs (breadcrumb title/heading is enough).

**Fallback if LLM contextualize fails:** prepend deterministic breadcrumb  
`[Title] > heading_path | brands=… | period=…` so we never embed a fully anonymous chunk.

#### C. Hybrid recall (query-time) — default ON when corpus grows; ON for production path

- Dense: embed query → Chroma ANN (over contextual embeddings)  
- Sparse: BM25 over contextual texts (SKU codes, policy IDs, exact names)  
- Merge (e.g. RRF) → candidate pool **top_n = 30–50**

For the current tiny NovaCare demo, dense + metadata filters is enough; hybrid becomes mandatory as soon as ingest supports arbitrary PDF/MD drops.

#### D. Reranker — default ON

Do **not** dump top-50 into the synthesizer. After hybrid recall:

1. Rerank candidates with a cross-encoder (preferred: local `BAAI/bge-reranker-base` or similar) **or** a batched router-LLM score if no local GPU/CPU budget.  
2. Keep **top_k = 5–8** for synthesis / grading.  
3. Optional light LLM relevance grade only on the reranked set (cheaper than grading 50).

**Why rerank is in the plan for this project:** enterprise docs (QBR vs incident vs policy) are semantically close; ANN alone often surfaces “related but wrong section.” Rerank is the highest leverage query-time accuracy fix after contextual embeddings (Anthropic: contextual + BM25 + rerank ≈ **67%** fewer top-20 failures in their eval).

#### E. End-to-end query path (target)

```text
question
  → preprocess (entities, period)
  → planner may open RAG with filters
  → metadata filter (optional)
  → hybrid recall: dense + BM25 over contextual chunks → top 40
  → reranker → top 6
  → (optional) LLM grade / one rewrite if < min_relevant
  → synthesize with citations [D:doc_id §heading p.N]
```

The LLM never receives the full PDF/MD corpus in one prompt.

#### Defaults to put in `config/settings.yaml`

```yaml
ingest:
  chunk:
    target_tokens: 512
    max_tokens: 800
    overlap_tokens: 64
    pdf_fallback: page
    md_split_on: ["h2", "h3"]
  contextualize:
    enabled: true
    model: ${ROUTER_MODEL}          # cheap situating prefix
    max_prefix_tokens: 100
    use_prompt_cache: true
    fallback: breadcrumb            # title > heading + key entities
  embed:
    model: chroma-default-minilm    # upgrade later (Voyage/etc.) if needed
  bm25:
    enabled: true                   # index contextual_text

retrieve:
  hybrid: true
  candidate_n: 40                   # after hybrid merge
  rerank:
    enabled: true
    model: BAAI/bge-reranker-base   # local cross-encoder
    # fallback: router_llm          # if local rerank unavailable
  top_k: 6                          # into synthesis after rerank
  min_relevant: 2
  rewrite_once: true
```

### Review gate (important)

Auto-ingest should not silently trust:

- join keys  
- metric definitions (net vs gross, etc.)  
- ambiguous date columns  

Emit uncertainties in `ingest_report.md` and require accept/edit on `manifest.yaml` before marking the agent “ready.”

### Versioning

Every ingest gets an `ingest_id` snapshot:

- warehouse copy / migration note  
- chroma collection version  
- semantic layer version  

So answers stay reproducible and you can diff what changed.

### Smoke eval after ingest

Auto-generate 10–20 questions from the semantic layer (“top values of X”, “docs mentioning Y”) and run once. Fail the ingest (or warn) if too many break.

---

## 2. Quality and cost at scale

### What scales how

| Concern | Grows with #docs / #chunks? | Notes |
|---|---|---|
| Ingest + embedding cost | **Yes (≈ linear)** | Pay when files are added/updated, not per chat |
| Vector storage | **Yes** | Disk / Chroma size ∝ chunks |
| Per-question LLM cost | **Mostly no** | Still prompt with top‑k chunks + SQL results |
| Per-question retrieval CPU | Mildly | ANN search stays cheap vs LLM if indexed well |
| Answer quality | **Risk rises** without good metadata/rerank | Similar chunks collide |

### How quality stays good at scale

1. **Metadata-first retrieval**  
   Filter by entity, doc type, tags, published/period *before* or with vector search so you never search the whole pile blindly.

2. **Contextual Retrieval (Anthropic)**  
   Situating prefixes on chunks before embed + BM25 so anonymous slices stay findable (“whose units? which quarter?”).

3. **Hybrid search**  
   Contextual dense vectors + Contextual BM25 (exact IDs, policy numbers, SKU codes).

4. **Reranker (required in this plan)**  
   Hybrid top ~40 → cross-encoder rerank → top 6 in the prompt. Primary guard against near-miss enterprise docs.

5. **Hierarchical index** (later, very large corpora)  
   Doc summary → section → chunk. Route to the right doc first, then chunk.

6. **Version / recency fields**  
   Prefer latest policy; keep superseded docs filtered unless asked historically.

7. **Allowlisted joins + metrics**  
   Large warehouses fail when the model invents joins; ingest-time join graph fixes that.

8. **Eval harness**  
   Golden questions per domain; track retrieval hit-rate and groundedness as corpus grows.

### How cost stays good at scale

1. **Never stuff the corpus into the prompt**  
   Keep synthesis context = small top‑k (+ SQL tables), independent of corpus size.

2. **Tiered models**  
   Cheap/fast router for classify/grade; strong worker only for plan/SQL/synth (as today with Cerebras router + Anthropic worker).

3. **Cache static prompt blocks**  
   Schema/DDL/metric cards change only on ingest — prompt-cache or local prefix reuse.

4. **Incremental ingest**  
   Re-embed only new/changed files (content hash), not the whole folder every time.

5. **Avoid retry storms**  
   Better retrieval → fewer validate→retry loops → lower LLM spend.

6. **Cap prompt size**  
   Hard limits on rows returned (SQL `LIMIT`) and chunk characters into synthesis.

### Target cost shape

```
One-time / on change:  O(chunks) embed + profile + semantic LLM
Per question:          O(1) retrieval + O(#agent_calls) LLM
                       (not O(#documents))
```

If per-question cost grows with corpus size, something is wrong (usually over-fetching or re-scanning docs each turn).

### Practical thresholds (rule of thumb)

| Corpus size | Minimum | This project’s target stack |
|---|---|---|
| Tens of docs (demo) | Dense + filters (today) | Add contextualize + rerank even here — cheap and improves “why” demos |
| Hundreds–thousands | + catalog metadata | Contextual embeddings + BM25 + rerank |
| Tens/hundreds of thousands | + sharding, incremental ingest | Above + hierarchical index + eval/monitoring |

---

## 3. Mapping to the current codebase

| Today | Tomorrow (ingest vision) |
|---|---|
| Hand-written `generate_documents.py` + MD corpus | `make ingest` from `inbox/` (CSV + PDF + MD + DOCX) |
| MD heading chunk → Chroma MiniLM | Structure chunk → **contextualize** → embed contextual text |
| No BM25 / no rerank | Hybrid BM25 + **cross-encoder rerank** → top_k |
| LLM grade on raw top_k | Grade only post-rerank set (optional) |
| Hard-coded NovaCare DDL in prompts | Generated semantic layer + DDL from CSVs |
| Fixed `entity_registry.json` | Built/updated at ingest (+ review) |

Current retrieval path (baseline):  
`src/fmcg_agent/tools/vectorstore.py` → Chroma → filtered `retrieve()` → LLM grade in `rag_agent.py`.

Target modules (to add):

- `tools/contextualize.py` — situating prefix generation + cache  
- `tools/bm25_index.py` — keyword index over contextual text  
- `tools/rerank.py` — cross-encoder rerank  
- `rag_agent.py` — wire filter → hybrid → rerank → grade  

---

## 4. Suggested rollout order

1. CSV folder → profile → warehouse → semantic draft → chat  
2. PDF/MD/DOCX extract + structure-aware chunk + embed  
3. **Contextual Retrieval** (prefix + embed/BM25) with prompt cache + breadcrumb fallback  
4. **Reranker** in `rag_agent` (local `bge-reranker-base`; LLM fallback)  
5. Hybrid merge (dense + BM25) + manifest review + ingest_report  
6. Incremental ingest + retrieval eval suite  

Contextualize + rerank are **not** optional stretch goals for the production path — they are the default quality stack for this project. Hybrid BM25 can land in the same milestone as contextualize.

---

## 5. Implementation (this repo)

| Command | What it does |
|---|---|
| `make ingest` / `make ingest DIR=./inbox` | Phase A+B + contextualize + Chroma + BM25 |
| `make ingest INGEST_FLAGS="--skip-llm --auto-accept"` | Offline profile/load/index (breadcrumb context) |
| `make ingest-accept` | Set `data/semantic/manifest.yaml` status → `accepted` |
| `make chat` | Uses semantic DDL/joins/entities + hybrid RAG |

Code map:

- `src/fmcg_agent/ingest/` — discover, CSV load, extract, chunk, semantic enrich, pipeline
- `src/fmcg_agent/semantic/layer.py` — runtime DDL / metrics / capability / ready gate
- `src/fmcg_agent/tools/contextualize.py`, `bm25_index.py`, `rerank.py`
- `src/fmcg_agent/tools/vectorstore.py` — hybrid RRF retrieve → rerank

Reranker tries local `BAAI/bge-reranker-base` when `sentence-transformers` is installed; otherwise uses router-LLM ranking (`rag.rerank.fallback`).
