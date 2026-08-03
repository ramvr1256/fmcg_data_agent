# Ingest (drop-folder)

Besides `make data` / `make index`, you can load a **new FMCG dataset** from a folder under `inbox/`.

## Folder layout

```
inbox/novacare_fmcg/
├── domain.yaml      # hints, optional warehouse filters
├── csv/*.csv        # star-schema tables
└── docs/*.md        # markdown corpus
```

## Commands

```bash
python scripts/generate_inbox_novacare_fmcg.py   # create sample pack
make ingest DIR=./inbox/novacare_fmcg
make ingest-accept                               # approve semantic manifest
make chat
```

**Offline / no LLM during ingest:**

```bash
make ingest DIR=./inbox/novacare_fmcg INGEST_FLAGS="--skip-llm --auto-accept"
```

## What ingest does

| Phase | Output |
|---|---|
| **A — deterministic** | Load CSVs → `warehouse.db` *or* profile live DB via `WAREHOUSE_URL`; chunk docs; schema inventory |
| **B — semantic (LLM)** | `data/semantic/` — metrics, entities, join hints, doc catalog |
| **Index** | Chroma embeddings + BM25 |

You get `data/ingest_report.md` and `data/semantic/manifest.yaml` to review before `make ingest-accept`.

## Live SQL Server

Set `WAREHOUSE_URL` in `.env`. Ingest **profiles** remote tables (it does not copy all data locally). Chat still runs read-only SELECTs. See [security.md](security.md).

## Which path to use?

| Path | When |
|---|---|
| `make data && make index` | Default demo — regenerates NovaCare synthetic data |
| `make ingest` | New inbox folder or refresh SQL Server metadata |

Scale ideas (100k+ docs): `DESIGN.md` §11 and [ingestion_and_scale.md](ingestion_and_scale.md).
