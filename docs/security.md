# Security

## SQL

- Connection: `file:data/warehouse.db?mode=ro` + `PRAGMA query_only=ON`
- `sqlglot` AST walk rejects Insert/Update/Delete/Create/Drop/Alter/Attach/Pragma
- Table allowlist from sqlite_master
- No stacked statements; row cap wrapper; interrupt on timeout
- Covered by `tests/test_sql_safety.py`

## RAG

Document chunks wrapped in `<document>` tags; synthesis prompt treats them as data, not instructions.

## Code sandbox

AST import/builtin deny-list + subprocess timeout. Not container-grade isolation — see `limitations.md`.
