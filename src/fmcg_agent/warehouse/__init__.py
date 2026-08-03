"""Pluggable warehouse backends (SQLite local, SQL Server live)."""

from fmcg_agent.warehouse.base import QueryResult, WarehouseBackend, WarehouseConfig
from fmcg_agent.warehouse.factory import (
    clear_backend_cache,
    get_backend,
    resolve_warehouse_config,
    warehouse_config_from_manifest,
)

__all__ = [
    "QueryResult",
    "WarehouseBackend",
    "WarehouseConfig",
    "clear_backend_cache",
    "get_backend",
    "resolve_warehouse_config",
    "warehouse_config_from_manifest",
]
