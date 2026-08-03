"""Local SQLite warehouse backend (CSV ingest + demo path)."""

from __future__ import annotations

import re
import sqlite3
import threading
from pathlib import Path
from typing import Any

from fmcg_agent.warehouse.base import QueryResult, WarehouseBackend, WarehouseConfig


class SqliteBackend(WarehouseBackend):
    def __init__(self, config: WarehouseConfig, db_path: Path) -> None:
        self.config = config
        self.db_path = Path(db_path)

    def _connect(self, *, readonly: bool = True) -> sqlite3.Connection:
        if not self.db_path.exists():
            raise FileNotFoundError(f"Warehouse DB not found: {self.db_path}")
        if readonly:
            conn = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True)
            conn.execute("PRAGMA query_only=ON")
        else:
            conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def list_tables(self) -> list[str]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
            names = [r[0] for r in rows]
            return self._filter_tables(names)
        finally:
            conn.close()

    def _filter_tables(self, names: list[str]) -> list[str]:
        include = [p.lower() for p in self.config.include_tables]
        exclude = [p.lower() for p in self.config.exclude_tables]
        out: list[str] = []
        for n in names:
            low = n.lower()
            if include and not any(_match(low, p) for p in include):
                continue
            if any(_match(low, p) for p in exclude):
                continue
            out.append(n)
        return out

    def table_columns(self, table: str) -> list[str]:
        conn = self._connect()
        try:
            cols = conn.execute(f"PRAGMA table_info({_quote_ident(table)})").fetchall()
            return [str(c[1]) for c in cols]
        finally:
            conn.close()

    def ddl_compact(self) -> str:
        lines: list[str] = []
        for table in self.list_tables():
            cols = self.table_columns(table)
            lines.append(f"{table}({', '.join(cols)})")
        return "\n".join(lines)

    def query(self, sql: str) -> QueryResult:
        result = QueryResult(sql=sql, executed_sql=sql)
        try:
            conn = self._connect()
        except Exception as e:
            result.error = str(e)
            return result
        try:
            cur = conn.execute(sql)
            cols = [d[0] for d in cur.description] if cur.description else []
            rows = [dict(zip(cols, r)) for r in cur.fetchall()]
            result.columns = cols
            result.rows = rows
        except Exception as e:
            result.error = str(e)
        finally:
            conn.close()
        return result

    def execute_capped(self, sql: str, row_cap: int) -> QueryResult:
        wrapped = f"SELECT * FROM ({sql.rstrip().rstrip(';')}) AS q LIMIT {int(row_cap)}"
        result = QueryResult(sql=sql, executed_sql=wrapped)
        holder: dict[str, Any] = {"conn": None}

        def _run() -> None:
            try:
                conn = self._connect()
                holder["conn"] = conn
                cur = conn.execute(wrapped)
                cols = [d[0] for d in cur.description] if cur.description else []
                rows = [dict(zip(cols, r)) for r in cur.fetchall()]
                result.columns = cols
                result.rows = rows
            except BaseException as e:  # noqa: BLE001
                result.error = str(e)
            finally:
                conn = holder.get("conn")
                if conn is not None:
                    conn.close()

        # timeout handled by caller via threading in sql_safety
        _run()
        return result

    def execute_capped_threaded(self, sql: str, row_cap: int, timeout_s: int) -> QueryResult:
        wrapped = f"SELECT * FROM ({sql.rstrip().rstrip(';')}) AS q LIMIT {int(row_cap)}"
        result = QueryResult(sql=sql, executed_sql=wrapped)
        holder: dict[str, Any] = {"conn": None}

        def _run() -> None:
            try:
                conn = self._connect()
                holder["conn"] = conn
                cur = conn.execute(wrapped)
                cols = [d[0] for d in cur.description] if cur.description else []
                rows = [dict(zip(cols, r)) for r in cur.fetchall()]
                result.columns = cols
                result.rows = rows
            except BaseException as e:  # noqa: BLE001
                result.error = str(e)
            finally:
                conn = holder.get("conn")
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass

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
            result.error = f"Query timed out after {timeout_s}s"
        return result

    def profile_schema(self) -> dict[str, Any]:
        """Profile from existing SQLite (used when no CSV but DB present)."""
        from fmcg_agent.ingest.csv_ingest import guess_fk_links

        if not self.db_path.exists():
            return {
                "tables": [],
                "fk_guesses": [],
                "uncertainties": ["warehouse.db missing"],
                "table_order": [],
                "source": "sqlite",
            }

        profiles: list[dict[str, Any]] = []
        uncertainties: list[str] = []
        conn = self._connect()
        try:
            for table in self.list_tables():
                profiles.append(self._profile_table(conn, table))
        finally:
            conn.close()

        for p in profiles:
            date_cols = [c["name"] for c in p["columns"] if c.get("date_candidate")]
            if len(date_cols) > 1:
                uncertainties.append(
                    f"{p['table']}: multiple date candidates {date_cols}"
                )
            if not p.get("pk_guess") and str(p["table"]).startswith("dim_"):
                uncertainties.append(f"{p['table']}: no unique PK guess")

        return {
            "tables": profiles,
            "fk_guesses": guess_fk_links(profiles),
            "uncertainties": uncertainties,
            "table_order": [p["table"] for p in profiles],
            "source": "sqlite",
        }

    def _profile_table(self, conn: sqlite3.Connection, table: str) -> dict[str, Any]:
        cols_info = conn.execute(f"PRAGMA table_info({_quote_ident(table)})").fetchall()
        row_count = conn.execute(
            f"SELECT COUNT(*) FROM {_quote_ident(table)}"
        ).fetchone()[0]
        sample_n = max(1, int(self.config.sample_rows))
        sample_rows = [
            dict(r)
            for r in conn.execute(
                f"SELECT * FROM {_quote_ident(table)} LIMIT {sample_n}"
            ).fetchall()
        ]
        columns: list[dict[str, Any]] = []
        pk_guess = None
        for c in cols_info:
            name = str(c[1])
            sqlite_type = str(c[2] or "TEXT")
            non_null = conn.execute(
                f"SELECT COUNT({_quote_ident(name)}) FROM {_quote_ident(table)}"
            ).fetchone()[0]
            nunique = conn.execute(
                f"SELECT COUNT(DISTINCT {_quote_ident(name)}) FROM {_quote_ident(table)}"
            ).fetchone()[0]
            top_rows = conn.execute(
                f"SELECT CAST({_quote_ident(name)} AS TEXT) AS v, COUNT(*) AS c "
                f"FROM {_quote_ident(table)} WHERE {_quote_ident(name)} IS NOT NULL "
                f"GROUP BY 1 ORDER BY c DESC LIMIT {int(self.config.profile_top_values)}"
            ).fetchall()
            sample = [
                str(r[0])
                for r in conn.execute(
                    f"SELECT {_quote_ident(name)} FROM {_quote_ident(table)} "
                    f"WHERE {_quote_ident(name)} IS NOT NULL LIMIT 3"
                ).fetchall()
            ]
            date_candidate = _looks_like_date(sample)
            col = {
                "name": name,
                "dtype": sqlite_type,
                "sqlite_type": sqlite_type,
                "null_pct": round(100.0 * (1 - non_null / max(row_count, 1)), 2),
                "cardinality": int(nunique),
                "top_values": {str(r[0]): int(r[1]) for r in top_rows},
                "date_candidate": date_candidate,
                "sample": sample,
            }
            columns.append(col)
            if (
                pk_guess is None
                and col["null_pct"] == 0
                and col["cardinality"] == row_count
                and row_count > 0
            ):
                pk_guess = name

        return {
            "table": table,
            "source_path": str(self.db_path),
            "content_hash": "",
            "row_count": int(row_count),
            "columns": columns,
            "pk_guess": pk_guess,
            "sample_rows": [
                {k: str(v) for k, v in row.items()} for row in sample_rows
            ],
        }


def _quote_ident(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError(f"Unsafe identifier: {name}")
    return f'"{name}"'


def _match(name: str, pattern: str) -> bool:
    """Simple glob: % or * wildcards."""
    import fnmatch

    return fnmatch.fnmatch(name, pattern.replace("%", "*"))


def _looks_like_date(sample: list[str]) -> bool:
    if not sample:
        return False
    pat = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")
    hits = sum(1 for v in sample if pat.match(str(v).strip()))
    return hits >= max(1, int(0.7 * len(sample)))
