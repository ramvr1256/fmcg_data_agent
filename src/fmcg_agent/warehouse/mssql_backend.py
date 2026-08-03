"""SQL Server warehouse backend (live read-only via SQLAlchemy URL)."""

from __future__ import annotations

import fnmatch
import re
import threading
from typing import Any
from urllib.parse import urlparse

from fmcg_agent.warehouse.base import QueryResult, WarehouseBackend, WarehouseConfig

try:
    import sqlglot
except ImportError:  # pragma: no cover
    sqlglot = None  # type: ignore


def _require_sqlalchemy():
    try:
        from sqlalchemy import create_engine, text
    except ImportError as e:  # pragma: no cover
        raise ImportError(
            "SQL Server support requires sqlalchemy. "
            "Install with: pip install 'sqlalchemy>=2.0' pyodbc  (or pymssql)"
        ) from e
    return create_engine, text


class MssqlBackend(WarehouseBackend):
    """Profile + query Microsoft SQL Server via connection URL.

    Supported URL schemes (SQLAlchemy):
      mssql+pyodbc://user:pass@host:1433/db?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=yes
      mssql+pymssql://user:pass@host:1433/db
    """

    def __init__(self, config: WarehouseConfig) -> None:
        if not config.url:
            raise ValueError("MSSQL backend requires a connection URL")
        self.config = config
        create_engine, self._text = _require_sqlalchemy()
        self._engine = create_engine(
            config.url,
            pool_pre_ping=True,
            pool_size=2,
            max_overflow=0,
        )

    def close(self) -> None:
        try:
            self._engine.dispose()
        except Exception:
            pass

    def _schemas(self) -> list[str]:
        return list(self.config.schemas or ["dbo"])

    def _qualified(self, schema: str, table: str) -> str:
        return f"{schema}.{table}"

    def _split_name(self, name: str) -> tuple[str, str]:
        if "." in name:
            schema, table = name.split(".", 1)
            return schema, table
        return self._schemas()[0], name

    def _allowed_name(self, schema: str, table: str) -> bool:
        full = f"{schema}.{table}".lower()
        bare = table.lower()
        include = [p.lower() for p in self.config.include_tables]
        exclude = [p.lower() for p in self.config.exclude_tables]
        if include:
            if not any(_match(full, p) or _match(bare, p) for p in include):
                return False
        if any(_match(full, p) or _match(bare, p) for p in exclude):
            return False
        return True

    def list_tables(self) -> list[str]:
        types = ["BASE TABLE"]
        if self.config.include_views:
            types.append("VIEW")
        type_list = ", ".join(f"'{t}'" for t in types)
        schemas = ", ".join(f"'{s}'" for s in self._schemas())
        sql = f"""
            SELECT TABLE_SCHEMA, TABLE_NAME
            FROM INFORMATION_SCHEMA.TABLES
            WHERE TABLE_TYPE IN ({type_list})
              AND TABLE_SCHEMA IN ({schemas})
            ORDER BY TABLE_SCHEMA, TABLE_NAME
        """
        result = self.query(sql)
        if result.error:
            raise RuntimeError(result.error)
        out: list[str] = []
        for row in result.rows:
            schema = str(row["TABLE_SCHEMA"])
            table = str(row["TABLE_NAME"])
            if self._allowed_name(schema, table):
                out.append(self._qualified(schema, table))
        return out

    def table_columns(self, table: str) -> list[str]:
        schema, name = self._split_name(table)
        sql = """
            SELECT COLUMN_NAME
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = :schema AND TABLE_NAME = :table
            ORDER BY ORDINAL_POSITION
        """
        with self._engine.connect() as conn:
            rows = conn.execute(
                self._text(sql), {"schema": schema, "table": name}
            ).fetchall()
        return [str(r[0]) for r in rows]

    def ddl_compact(self) -> str:
        lines: list[str] = []
        for table in self.list_tables():
            cols = self.table_columns(table)
            label = (
                table.split(".", 1)[-1]
                if table.lower().startswith("dbo.")
                else table
            )
            lines.append(f"{label}({', '.join(cols)})")
        return "\n".join(lines)

    def _transpile(self, sql: str) -> str:
        """LLM writes SQLite dialect; transpile to T-SQL for execution."""
        if sqlglot is None:
            return sql
        try:
            out = sqlglot.transpile(sql, read="sqlite", write="tsql")
            return out[0] if out else sql
        except Exception:
            return sql

    def query(self, sql: str) -> QueryResult:
        result = QueryResult(sql=sql, executed_sql=sql)
        try:
            with self._engine.connect() as conn:
                try:
                    conn.execute(
                        self._text(
                            "SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED"
                        )
                    )
                except Exception:
                    pass
                cur = conn.execute(self._text(sql))
                cols = list(cur.keys()) if cur.returns_rows else []
                rows = (
                    [dict(zip(cols, r)) for r in cur.fetchall()] if cols else []
                )
                result.columns = cols
                result.rows = rows
        except Exception as e:
            result.error = str(e)
        return result

    def execute_capped(self, sql: str, row_cap: int) -> QueryResult:
        return self.execute_capped_threaded(sql, row_cap, timeout_s=30)

    def execute_capped_threaded(
        self, sql: str, row_cap: int, timeout_s: int
    ) -> QueryResult:
        tsql = self._transpile(sql.rstrip().rstrip(";"))
        wrapped = f"SELECT TOP ({int(row_cap)}) * FROM ({tsql}) AS q"
        result = QueryResult(sql=sql, executed_sql=wrapped)
        holder: dict[str, Any] = {"conn": None}

        def _run() -> None:
            try:
                conn = self._engine.connect()
                holder["conn"] = conn
                try:
                    conn.execute(
                        self._text(
                            "SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED"
                        )
                    )
                except Exception:
                    pass
                cur = conn.execute(self._text(wrapped))
                cols = list(cur.keys()) if cur.returns_rows else []
                rows = (
                    [dict(zip(cols, r)) for r in cur.fetchall()] if cols else []
                )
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
                    conn.close()
                except Exception:
                    pass
            result.error = f"Query timed out after {timeout_s}s"
        return result

    def profile_schema(self) -> dict[str, Any]:
        from fmcg_agent.ingest.csv_ingest import guess_fk_links

        profiles: list[dict[str, Any]] = []
        uncertainties: list[str] = []
        try:
            tables = self.list_tables()
        except Exception as e:
            return {
                "tables": [],
                "fk_guesses": [],
                "uncertainties": [f"SQL Server list_tables failed: {e}"],
                "table_order": [],
                "source": "mssql",
            }

        for qname in tables:
            try:
                profiles.append(self._profile_table(qname))
            except Exception as e:
                uncertainties.append(f"{qname}: profile failed: {e}")

        fk_guesses = self._catalog_fks()
        if not fk_guesses:
            bare_profiles = []
            for p in profiles:
                bp = dict(p)
                bp["table"] = p["table"].split(".")[-1]
                bare_profiles.append(bp)
            fk_guesses = guess_fk_links(bare_profiles)

        for p in profiles:
            date_cols = [
                c["name"] for c in p["columns"] if c.get("date_candidate")
            ]
            if len(date_cols) > 1:
                uncertainties.append(
                    f"{p['table']}: multiple date candidates {date_cols}"
                )

        return {
            "tables": profiles,
            "fk_guesses": fk_guesses,
            "uncertainties": uncertainties,
            "table_order": [p["table"].split(".")[-1] for p in profiles],
            "source": "mssql",
            "connection_host": _safe_host(self.config.url),
        }

    def _profile_table(self, qname: str) -> dict[str, Any]:
        schema, table = self._split_name(qname)
        bare = table
        cols_sql = """
            SELECT COLUMN_NAME, DATA_TYPE, IS_NULLABLE
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = :schema AND TABLE_NAME = :table
            ORDER BY ORDINAL_POSITION
        """
        with self._engine.connect() as conn:
            col_rows = conn.execute(
                self._text(cols_sql), {"schema": schema, "table": table}
            ).fetchall()
            count_sql = f"SELECT COUNT_BIG(*) AS n FROM [{schema}].[{table}]"
            try:
                row_count = int(conn.execute(self._text(count_sql)).scalar() or 0)
            except Exception:
                row_count = 0

            sample_n = max(1, int(self.config.sample_rows))
            sample_sql = f"SELECT TOP ({sample_n}) * FROM [{schema}].[{table}]"
            sample_cur = conn.execute(self._text(sample_sql))
            sample_cols = list(sample_cur.keys())
            sample_rows = [
                {
                    k: str(v) if v is not None else None
                    for k, v in zip(sample_cols, r)
                }
                for r in sample_cur.fetchall()
            ]

            columns: list[dict[str, Any]] = []
            pk_guess = None
            top_n = int(self.config.profile_top_values)
            for crow in col_rows:
                name = str(crow[0])
                data_type = str(crow[1])
                try:
                    stats = (
                        conn.execute(
                            self._text(
                                f"""
                            SELECT
                              SUM(CASE WHEN x.[{name}] IS NULL THEN 1 ELSE 0 END) AS nulls,
                              COUNT(*) AS n,
                              COUNT(DISTINCT x.[{name}]) AS nunique
                            FROM (
                              SELECT TOP (2000) [{name}] FROM [{schema}].[{table}]
                            ) AS x
                            """
                            )
                        )
                        .mappings()
                        .first()
                    )
                    n = int(stats["n"] or 0) if stats else 0
                    nulls = int(stats["nulls"] or 0) if stats else 0
                    nunique = int(stats["nunique"] or 0) if stats else 0
                    null_pct = round(100.0 * nulls / max(n, 1), 2)
                except Exception:
                    null_pct, nunique, n = 0.0, 0, 0

                top_values: dict[str, int] = {}
                sample_vals: list[str] = []
                try:
                    top_cur = conn.execute(
                        self._text(
                            f"""
                            SELECT TOP ({top_n}) CAST(v AS NVARCHAR(200)) AS v, COUNT(*) AS c
                            FROM (
                              SELECT TOP (2000) [{name}] AS v FROM [{schema}].[{table}]
                              WHERE [{name}] IS NOT NULL
                            ) s
                            GROUP BY CAST(v AS NVARCHAR(200))
                            ORDER BY c DESC
                            """
                        )
                    )
                    top_values = {str(r[0]): int(r[1]) for r in top_cur.fetchall()}
                    sample_vals = list(top_values.keys())[:3]
                except Exception:
                    pass

                col = {
                    "name": name,
                    "dtype": data_type,
                    "sqlite_type": _map_mssql_type(data_type),
                    "null_pct": null_pct,
                    "cardinality": nunique,
                    "top_values": top_values,
                    "date_candidate": _looks_like_date(sample_vals)
                    or data_type.lower()
                    in {"date", "datetime", "datetime2", "smalldatetime"},
                    "sample": sample_vals,
                }
                columns.append(col)
                if (
                    pk_guess is None
                    and null_pct == 0
                    and nunique == n
                    and n > 0
                    and name.lower().endswith("_id")
                ):
                    pk_guess = name

        return {
            "table": bare,
            "qualified_table": qname,
            "source_path": f"mssql://{_safe_host(self.config.url)}/{schema}.{table}",
            "content_hash": "",
            "row_count": row_count,
            "columns": columns,
            "pk_guess": pk_guess,
            "sample_rows": sample_rows,
        }

    def _catalog_fks(self) -> list[dict[str, str]]:
        sql = """
            SELECT
              fk.TABLE_SCHEMA AS from_schema,
              fk.TABLE_NAME AS from_table,
              cu.COLUMN_NAME AS from_column,
              pk.TABLE_SCHEMA AS to_schema,
              pk.TABLE_NAME AS to_table,
              pt.COLUMN_NAME AS to_column
            FROM INFORMATION_SCHEMA.REFERENTIAL_CONSTRAINTS rc
            JOIN INFORMATION_SCHEMA.TABLE_CONSTRAINTS fk
              ON rc.CONSTRAINT_NAME = fk.CONSTRAINT_NAME
             AND rc.CONSTRAINT_SCHEMA = fk.CONSTRAINT_SCHEMA
            JOIN INFORMATION_SCHEMA.TABLE_CONSTRAINTS pk
              ON rc.UNIQUE_CONSTRAINT_NAME = pk.CONSTRAINT_NAME
             AND rc.UNIQUE_CONSTRAINT_SCHEMA = pk.CONSTRAINT_SCHEMA
            JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE cu
              ON rc.CONSTRAINT_NAME = cu.CONSTRAINT_NAME
             AND rc.CONSTRAINT_SCHEMA = cu.CONSTRAINT_SCHEMA
            JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE pt
              ON rc.UNIQUE_CONSTRAINT_NAME = pt.CONSTRAINT_NAME
             AND rc.UNIQUE_CONSTRAINT_SCHEMA = pt.CONSTRAINT_SCHEMA
             AND cu.ORDINAL_POSITION = pt.ORDINAL_POSITION
            WHERE fk.TABLE_SCHEMA IN ({schemas})
        """.format(
            schemas=", ".join(f"'{s}'" for s in self._schemas())
        )
        result = self.query(sql)
        if result.error:
            return []
        out: list[dict[str, str]] = []
        seen: set[tuple[str, str, str, str]] = set()
        for row in result.rows:
            link = {
                "from_table": str(row["from_table"]),
                "from_column": str(row["from_column"]),
                "to_table": str(row["to_table"]),
                "to_column": str(row["to_column"]),
                "confidence": "catalog",
            }
            key = (
                link["from_table"],
                link["from_column"],
                link["to_table"],
                link["to_column"],
            )
            if key not in seen and self._allowed_name(
                str(row["from_schema"]), link["from_table"]
            ):
                seen.add(key)
                out.append(link)
        return out


def _match(name: str, pattern: str) -> bool:
    return fnmatch.fnmatch(name, pattern.replace("%", "*"))


def _looks_like_date(sample: list[str]) -> bool:
    if not sample:
        return False
    pat = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")
    hits = sum(1 for v in sample if pat.match(str(v).strip()[:10]))
    return hits >= max(1, int(0.7 * len(sample)))


def _map_mssql_type(data_type: str) -> str:
    t = data_type.lower()
    if t in {"int", "bigint", "smallint", "tinyint", "bit"}:
        return "INTEGER"
    if t in {"float", "real", "decimal", "numeric", "money", "smallmoney"}:
        return "REAL"
    return "TEXT"


def _safe_host(url: str) -> str:
    try:
        normalized = url.replace("mssql+pyodbc://", "mssql://").replace(
            "mssql+pymssql://", "mssql://"
        )
        parsed = urlparse(normalized)
        return parsed.hostname or "unknown"
    except Exception:
        return "unknown"
