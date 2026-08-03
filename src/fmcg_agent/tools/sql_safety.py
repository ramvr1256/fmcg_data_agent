"""SQL safety: AST checks, allowlist, row cap helpers."""

from __future__ import annotations

import sqlite3
import threading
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


def check(sql: str, tables: set[str] | None = None) -> str | None:
    """Return error message if unsafe, else None."""
    if not sql or not sql.strip():
        return "Empty SQL"
    if ";" in sql.strip().rstrip(";"):
        return "Multiple statements are not allowed"
    if "--" in sql or "/*" in sql:
        # still parse, but reject comment tricks with semicolons inside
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
