"""Warehouse backend factory + SQLite path (no live SQL Server required)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fmcg_agent.warehouse.base import WarehouseConfig
from fmcg_agent.warehouse.factory import (
    build_backend,
    resolve_warehouse_config,
)
from fmcg_agent.warehouse.mssql_backend import MssqlBackend
from fmcg_agent.warehouse.sqlite_backend import SqliteBackend


def test_default_config_is_sqlite(monkeypatch):
    monkeypatch.delenv("WAREHOUSE_URL", raising=False)
    cfg = resolve_warehouse_config(prefer_manifest=False)
    assert cfg.backend == "sqlite"
    assert cfg.dialect == "sqlite"


def test_mssql_url_detected(monkeypatch):
    monkeypatch.delenv("WAREHOUSE_URL", raising=False)
    url = (
        "mssql+pyodbc://u:p@db.example:1433/warehouse"
        "?driver=ODBC+Driver+18+for+SQL+Server"
    )
    cfg = resolve_warehouse_config(url=url, prefer_manifest=False)
    assert cfg.backend == "mssql"
    assert cfg.dialect == "tsql"
    assert cfg.url == url


def test_build_sqlite_backend(monkeypatch):
    monkeypatch.delenv("WAREHOUSE_URL", raising=False)
    cfg = resolve_warehouse_config(prefer_manifest=False)
    backend = build_backend(cfg)
    assert isinstance(backend, SqliteBackend)


def test_mssql_transpile_limit(monkeypatch):
    cfg = WarehouseConfig(
        backend="mssql",
        dialect="tsql",
        url="mssql+pyodbc://u:p@localhost/db?driver=ODBC+Driver+18+for+SQL+Server",
    )
    # Avoid real engine connect during init by stubbing create_engine
    class _FakeEngine:
        def dispose(self):
            return None

        def connect(self):
            raise RuntimeError("no connect in unit test")

    monkeypatch.setattr(
        "fmcg_agent.warehouse.mssql_backend._require_sqlalchemy",
        lambda: (lambda *a, **k: _FakeEngine(), None),
    )
    backend = MssqlBackend(cfg)
    out = backend._transpile(
        "SELECT brand, SUM(units_sold) AS u FROM fact_sales GROUP BY brand LIMIT 10"
    )
    assert "TOP" in out.upper() or "FETCH" in out.upper() or "LIMIT" not in out.upper()


def test_manifest_to_dict_omits_secrets():
    cfg = WarehouseConfig(
        backend="mssql",
        dialect="tsql",
        url="mssql+pyodbc://secret:hunter2@host/db",
        url_env="WAREHOUSE_URL",
        schemas=["dbo"],
        include_tables=["fact_%"],
    )
    man = cfg.to_manifest()
    assert "hunter2" not in str(man)
    assert "url" not in man
    assert man["backend"] == "mssql"
    assert man["url_env"] == "WAREHOUSE_URL"
