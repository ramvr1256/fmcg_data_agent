"""Warehouse backend protocol and shared types."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class QueryResult:
    rows: list[dict[str, Any]] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    error: str | None = None
    sql: str = ""
    executed_sql: str = ""


@dataclass
class WarehouseConfig:
    """Resolved connection + ingest filters (never stores secrets in artifacts)."""

    backend: str  # sqlite | mssql
    dialect: str  # sqlite | tsql
    url: str = ""
    url_env: str = "WAREHOUSE_URL"
    schemas: list[str] = field(default_factory=lambda: ["dbo"])
    include_tables: list[str] = field(default_factory=list)
    exclude_tables: list[str] = field(default_factory=list)
    include_views: bool = False
    sample_rows: int = 5
    profile_top_values: int = 5

    def to_manifest(self) -> dict[str, Any]:
        """Safe subset for data/semantic/manifest.yaml (no credentials)."""
        return {
            "backend": self.backend,
            "dialect": self.dialect,
            "url_env": self.url_env,
            "schemas": list(self.schemas),
            "include_tables": list(self.include_tables),
            "exclude_tables": list(self.exclude_tables),
            "include_views": self.include_views,
        }


class WarehouseBackend(ABC):
    """Read-oriented warehouse access for ingest profiling and agent queries."""

    config: WarehouseConfig

    @property
    def backend_name(self) -> str:
        return self.config.backend

    @property
    def dialect(self) -> str:
        return self.config.dialect

    @abstractmethod
    def list_tables(self) -> list[str]:
        """Physical table names (optionally schema-qualified for MSSQL)."""

    @abstractmethod
    def table_columns(self, table: str) -> list[str]:
        """Ordered column names for a table."""

    def table_columns_map(self) -> dict[str, set[str]]:
        out: dict[str, set[str]] = {}
        for t in self.list_tables():
            out[t.lower()] = {c.lower() for c in self.table_columns(t)}
            # also bare name if schema-qualified
            if "." in t:
                bare = t.split(".")[-1].lower()
                out.setdefault(bare, out[t.lower()])
        return out

    @abstractmethod
    def ddl_compact(self) -> str:
        """Compact `table(col, …)` lines for SQL prompts."""

    @abstractmethod
    def query(self, sql: str) -> QueryResult:
        """Run a trusted internal SELECT (ingest/metadata). No agent allowlist."""

    @abstractmethod
    def execute_capped(self, sql: str, row_cap: int) -> QueryResult:
        """Run agent SQL after safety checks, with row cap applied in dialect."""

    @abstractmethod
    def profile_schema(self) -> dict[str, Any]:
        """Ingest Phase A: tables, columns, samples, FK guesses, uncertainties."""

    def close(self) -> None:
        return None
