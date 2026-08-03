"""SQL safety: AST checks, allowlist, join-grain guardrails, row cap helpers."""

from __future__ import annotations

import sqlite3
import threading
from functools import lru_cache
from typing import Any

import sqlglot
from sqlglot import exp

from fmcg_agent.config import get_settings, resolve_path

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


def allowed_tables(conn: sqlite3.Connection | None = None) -> set[str]:
    close = False
    if conn is None:
        conn = open_readonly()
        close = True
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        return {r[0] for r in rows}
    finally:
        if close:
            conn.close()


def open_readonly() -> sqlite3.Connection:
    db = resolve_path("warehouse")
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.execute("PRAGMA query_only=ON")
    conn.row_factory = sqlite3.Row
    return conn


@lru_cache(maxsize=1)
def _table_columns() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    try:
        conn = open_readonly()
    except Exception:
        return out
    try:
        tables = allowed_tables(conn)
        for t in tables:
            cols = {
                str(r[1]).lower()
                for r in conn.execute(f"PRAGMA table_info({t})").fetchall()
            }
            out[t.lower()] = cols
    finally:
        conn.close()
    return out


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
        # using can be a list of columns
        try:
            parts.append(using.sql(dialect="sqlite").lower())
        except Exception:
            parts.append(str(using).lower())
    return " ".join(parts)


def check_join_grain(sql: str) -> str | None:
    """Reject joins that risk Cartesian fan-out on time grains.

    If two joined tables both have a shared time column (e.g. month) but the
    join predicate does not equate that column, the query is unsafe for FMCG
    multi-fact analytics.
    """
    try:
        parsed = sqlglot.parse_one(sql, read="sqlite")
    except Exception:
        return None  # parse errors handled elsewhere

    cols = _table_columns()
    if not cols:
        return None

    amap = _alias_map(parsed)
    joins = list(parsed.find_all(exp.Join))
    if not joins:
        return None

    # Walk joins: each join has a table being joined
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
        # Compare against every other known table in the query that already appeared
        for left_alias, left_table in amap.items():
            if left_table == right_table:
                continue
            left_cols = cols.get(left_table, set())
            shared_time = (left_cols & right_cols & TIME_COLS)
            if not shared_time:
                continue
            # If these two tables are connected in this join (mentioned in ON) or
            # always check any join where both have time cols — conservative:
            # require time equality whenever both sides have the same time col
            # AND the ON clause references an id-like key from either side.
            # Simpler rule: if ON mentions both tables' keys / any equality,
            # require time col equality when both have month.
            for tcol in shared_time:
                # already equated?
                if (
                    f".{tcol}" in on_txt
                    or f" {tcol} " in f" {on_txt} "
                    or f"using ({tcol})" in on_txt.replace(" ", "")
                    or f"using({tcol})" in on_txt.replace(" ", "")
                ):
                    # weak: presence of month in ON is enough
                    continue
                # Both have time col but ON doesn't mention it → fan-out risk
                # Only flag if ON is non-empty (explicit join) or USING without time
                if not on_txt.strip():
                    # comma join / cross — also bad if both have month
                    return (
                        f"Join grain error: tables `{left_table}` and `{right_table}` "
                        f"both have `{tcol}` but are joined without equating `{tcol}` "
                        f"(Cartesian risk). Use ON a.{tcol} = b.{tcol}."
                    )
                # ON exists but no time — flag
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

    for node in parsed.walk():
        if isinstance(node, FORBIDDEN):
            return f"Forbidden statement type: {type(node).__name__}"
        if isinstance(node, exp.Table):
            name = node.name
            allow = tables or allowed_tables()
            if name and name not in allow:
                return f"Table not allowed: {name}"

    grain_err = check_multi_fact_join(sql)
    if grain_err:
        return grain_err
    grain_err = check_join_grain(sql)
    if grain_err:
        return grain_err
    return None


def execute_safe(sql: str) -> dict[str, Any]:
    """Validate, wrap with LIMIT, execute with timeout."""
    settings = get_settings()
    row_cap = int(settings["limits"]["sql_row_cap"])
    timeout_s = int(settings["limits"]["sql_timeout_s"])
    tables = allowed_tables()
    err = check(sql, tables)
    if err:
        return {"error": err, "sql": sql, "rows": [], "columns": []}

    wrapped = f"SELECT * FROM ({sql.rstrip().rstrip(';')}) AS q LIMIT {row_cap}"
    result: dict[str, Any] = {"sql": sql, "rows": [], "columns": [], "error": None}
    holder: dict[str, Any] = {"conn": None}

    def _run() -> None:
        conn = open_readonly()
        holder["conn"] = conn
        try:
            cur = conn.execute(wrapped)
            cols = [d[0] for d in cur.description] if cur.description else []
            rows = [dict(zip(cols, r)) for r in cur.fetchall()]
            result["columns"] = cols
            result["rows"] = rows
        except BaseException as e:  # noqa: BLE001
            result["error"] = str(e)
        finally:
            conn.close()

    t = threading.Thread(target=_run)
    t.start()
    t.join(timeout_s)
    if t.is_alive():
        conn = holder.get("conn")
        if conn is not None:
            try:
                conn.interrupt()
            except Exception:
                pass
        result["error"] = f"Query timed out after {timeout_s}s"
        return result
    return result
