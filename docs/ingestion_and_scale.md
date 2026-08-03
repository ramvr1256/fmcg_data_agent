# Scale and retrieval (stretch goals)

> **Running ingest today:** see [ingest.md](ingest.md).  
> This page is optional context for reviewers — you don’t need it to run the demo.

## What we have now

- Drop-folder ingest (`make ingest`) with human review of the semantic manifest
- Structure-aware chunking, optional contextual prefixes
- Chroma dense search + **BM25** keyword search (hybrid)
- Cross-encoder / LLM reranking (`config/settings.yaml`)
- Incremental doc hashing during ingest

## If the corpus grows 10×–1000×

| Challenge | Likely direction |
|---|---|
| **Recall** | Shard by brand/region; hierarchical retrieval; stronger embedding API |
| **Cost** | Rule-based chunking first; LLM contextualize only for long PDFs; cache schema in prompts |
| **SQL** | Precompute join graph at ingest; never let the model invent unsafe multi-fact joins |
| **Quality** | Smoke Q&A after ingest; retrieval eval suite |

Full design notes: `DESIGN.md` §11.
