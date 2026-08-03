"""SQL safety: AST checks, allowlist, join-grain guardrails, backend execute."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import sqlglot
from sqlglot import exp

from fmcg_agent.config import get_settings

FORBIDDEN = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Create,
    exp.Drop,
    exp.Alter,
    exp.Command,
    exp.Pragma,
    exp.Attach,
    exp.Detach,
    exp.Grant,
    exp.Set,
)

TIME_COLS = {
    "month",
    "date",
    "period",
    "year_month",
    "fiscal_month",
    "week",
    "yr_month",
}


def _backend():
    from fmcg_agent.warehouse import get_backend

    return get_backend()


def _bare(name: str) -> str:
    return name.split(".")[-1] if name else name


def allowed_tables(conn: Any = None) -> set[str]:
    """Allowlisted table names (bare + qualified).

    Prefer semantic manifest tables when accepted; else live backend list.
    ``conn`` is ignored (kept for backward-compatible call sites).
    """
    del conn  # unused — backends replace raw sqlite connections
    names: set[str] = set()
    try:
        from fmcg_agent.semantic.layer import load_semantic_layer

        man = load_semantic_layer().get("manifest") or {}
        for t in man.get("tables") or []:
            if t:
                names.add(str(t))
                names.add(_bare(str(t)))
    except Exception:
        pass
    if names:
        return names
    try:
        backend = _backend()
        for t in backend.list_tables():
            names.add(t)
            names.add(_bare(t))
    except Exception:
        pass
    return names


def open_readonly():
    """Deprecated shim: returns a thin adapter for legacy callers.

    Prefer ``get_backend()`` / ``execute_safe``. Metadata agents should use
    backend.query() instead of sqlite_master.
    """
    return _LegacyConnAdapter(_backend())


class _LegacyConnAdapter:
    """Minimal adapter so older code using conn.execute(...).fetchall() keeps working
    for simple SELECTs against the active backend."""

    def __init__(self, backend) -> None:
        self._backend = backend

    def execute(self, sql: str, params: Any = None):
        # Translate sqlite_master introspection for non-sqlite backends
        low = sql.strip().lower()
        if "sqlite_master" in low and self._backend.backend_name != "sqlite":
            tables = self._backend.list_tables()
            bare = sorted({_bare(t) for t in tables})
            return _Rows([(n,) for n in bare])
        if low.startswith("pragma table_info") and self._backend.backend_name != "sqlite":
            # PRAGMA table_info(name)
            import re

            m = re.search(r"table_info\(([^)]+)\)", sql, re.I)
            table = (m.group(1).strip().strip("\"'") if m else "")
            cols = self._backend.table_columns(table) if table else []
            # cid, name, type, notnull, dflt, pk
            return _Rows([(i, c, "", 0, None, 0) for i, c in enumerate(cols)])
        result = self._backend.query(sql)
        if result.error:
            raise RuntimeError(result.error)
        if result.columns:
            return _DictRows(result.columns, result.rows)
        return _Rows([])

    def close(self) -> None:
        return None


class _Rows:
    def __init__(self, rows: list[tuple]) -> None:
        self._rows = rows

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class _DictRows:
    def __init__(self, columns: list[str], rows: list[dict[str, Any]]) -> None:
        self._columns = columns
        self._rows = rows

    def fetchall(self):
        # sqlite3.Row-like: support dict(r) and r[0]
        out = []
        for row in self._rows:
            out.append(_RowProxy(self._columns, row))
        return out

    def fetchone(self):
        all_rows = self.fetchall()
        return all_rows[0] if all_rows else None


class _RowProxy(dict):
    def __init__(self, columns: list[str], row: dict[str, Any]) -> None:
        super().__init__(row)
        self._columns = columns
        self._vals = [row.get(c) for c in columns]

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._vals[key]
        return super().__getitem__(key)


@lru_cache(maxsize=1)
def _table_columns() -> dict[str, set[str]]:
    try:
        return _backend().table_columns_map()
    except Exception:
        return {}


def clear_table_column_cache() -> None:
    _table_columns.cache_clear()


def _alias_map(parsed: exp.Expression) -> dict[str, str]:
    """Map alias/name → physical table name (lower)."""
    amap: dict[str, str] = {}
    for table in parsed.find_all(exp.Table):
        name = (table.name or "").lower()
        if not name:
            continue
        alias = (table.alias_or_name or name).lower()
        amap[alias] = name
        amap[name] = name
    return amap


def _on_sql(join: exp.Join) -> str:
    on = join.args.get("on")
    using = join.args.get("using")
    parts: list[str] = []
    if on is not None:
        parts.append(on.sql(dialect="sqlite").lower())
    if using is not None:
        try:
            parts.append(using.sql(dialect="sqlite").lower())
        except Exception:
            parts.append(str(using).lower())
    return " ".join(parts)


def check_join_grain(sql: str) -> str | None:
    """Reject joins that risk Cartesian fan-out on time grains."""
    try:
        parsed = sqlglot.parse_one(sql, read="sqlite")
    except Exception:
        return None

    cols = _table_columns()
    if not cols:
        return None

    amap = _alias_map(parsed)
    joins = list(parsed.find_all(exp.Join))
    if not joins:
        return None

    for join in joins:
        right = join.this
        if not isinstance(right, exp.Table):
            continue
        right_alias = (right.alias_or_name or right.name or "").lower()
        right_table = amap.get(right_alias, (right.name or "").lower())
        right_cols = cols.get(right_table, set())
        if not right_cols:
            continue

        on_txt = _on_sql(join)
        for left_alias, left_table in amap.items():
            if left_table == right_table:
                continue
            left_cols = cols.get(left_table, set())
            shared_time = left_cols & right_cols & TIME_COLS
            if not shared_time:
                continue
            for tcol in shared_time:
                if (
                    f".{tcol}" in on_txt
                    or f" {tcol} " in f" {on_txt} "
                    or f"using ({tcol})" in on_txt.replace(" ", "")
                    or f"using({tcol})" in on_txt.replace(" ", "")
                ):
                    continue
                if not on_txt.strip():
                    return (
                        f"Join grain error: tables `{left_table}` and `{right_table}` "
                        f"both have `{tcol}` but are joined without equating `{tcol}` "
                        f"(Cartesian risk). Use ON a.{tcol} = b.{tcol}."
                    )
                return (
                    f"Join grain error: `{left_table}` and `{right_table}` both have "
                    f"`{tcol}` but the join does not equate `{tcol}`. "
                    f"Add AND a.{tcol} = b.{tcol} (or query one fact table at a time)."
                )
    return None


def check_multi_fact_join(sql: str) -> str | None:
    """Warn/reject joining multiple fact_* tables in one SELECT."""
    try:
        parsed = sqlglot.parse_one(sql, read="sqlite")
    except Exception:
        return None
    facts = sorted(
        {
            (t.name or "").lower()
            for t in parsed.find_all(exp.Table)
            if (t.name or "").lower().startswith("fact_")
        }
    )
    if len(facts) >= 2 and list(parsed.find_all(exp.Join)):
        return (
            "Reliability guardrail: do not JOIN multiple fact tables "
            f"({', '.join(facts)}) in one query. Query each fact separately "
            "and merge in the code agent."
        )
    return None


def check(sql: str, tables: set[str] | None = None) -> str | None:
    """Return error message if unsafe, else None."""
    if not sql or not sql.strip():
        return "Empty SQL"
    if ";" in sql.strip().rstrip(";"):
        return "Multiple statements are not allowed"
    if "--" in sql or "/*" in sql:
        if ";" in sql:
            return "Semicolon in commented SQL is not allowed"

    try:
        parsed = sqlglot.parse_one(sql, read="sqlite")
    except Exception as e:
        return f"Parse error: {e}"

    if not isinstance(parsed, exp.Select):
        return "Only a single SELECT is allowed"

    allow = {_bare(t) for t in (tables or allowed_tables())}
    allow |= set(tables or allowed_tables())

    for node in parsed.walk():
        if isinstance(node, FORBIDDEN):
            return f"Forbidden statement type: {type(node).__name__}"
        if isinstance(node, exp.Table):
            name = node.name
            if name and name not in allow and _bare(name) not in allow:
                return f"Table not allowed: {name}"

    grain_err = check_multi_fact_join(sql)
    if grain_err:
        return grain_err
    grain_err = check_join_grain(sql)
    if grain_err:
        return grain_err
    return None


def execute_safe(sql: str) -> dict[str, Any]:
    """Validate, wrap with dialect row-cap, execute with timeout."""
    settings = get_settings()
    row_cap = int(settings["limits"]["sql_row_cap"])
    timeout_s = int(settings["limits"]["sql_timeout_s"])
    tables = allowed_tables()
    err = check(sql, tables)
    if err:
        return {"error": err, "sql": sql, "rows": [], "columns": []}

    try:
        backend = _backend()
    except Exception as e:
        return {
            "error": f"Warehouse unavailable: {e}",
            "sql": sql,
            "rows": [],
            "columns": [],
        }

    # Prefer threaded execute when backend supports it
    if hasattr(backend, "execute_capped_threaded"):
        result = backend.execute_capped_threaded(sql, row_cap, timeout_s)
    else:
        result = backend.execute_capped(sql, row_cap)

    return {
        "sql": sql,
        "executed_sql": getattr(result, "executed_sql", sql),
        "rows": result.rows,
        "columns": result.columns,
        "error": result.error,
        "backend": backend.backend_name,
    }
