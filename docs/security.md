# Security

## SQL

- Pluggable warehouse backends: local SQLite (`data/warehouse.db`) or live SQL Server via `WAREHOUSE_URL`
- SQLite: `file:…?mode=ro` + `PRAGMA query_only=ON`
- SQL Server: use a **read-only** login; URL stays in `.env` (never written to `manifest.yaml`)
- `sqlglot` AST walk rejects Insert/Update/Delete/Create/Drop/Alter/Attach/Pragma
- Table allowlist from ingest manifest / live catalog
- Agent SQL stays SQLite-dialect; MSSQL backend transpiles to T-SQL and applies `TOP` row cap
- No stacked statements; timeout; FMCG join-grain guardrails
- Covered by `tests/test_sql_safety.py`, `tests/test_warehouse.py`

## RAG

Document chunks wrapped in `<document>` tags; synthesis prompt treats them as data, not instructions.

## Code sandbox

AST import/builtin deny-list + subprocess timeout. Not container-grade isolation — see `limitations.md`.
