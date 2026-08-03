"""Resolve warehouse config and construct backends."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from fmcg_agent.config import ROOT, get_settings, resolve_path
from fmcg_agent.warehouse.base import WarehouseBackend, WarehouseConfig
from fmcg_agent.warehouse.sqlite_backend import SqliteBackend


def _settings_warehouse() -> dict[str, Any]:
    return dict(get_settings().get("warehouse") or {})


def _detect_backend(url: str) -> str:
    low = (url or "").strip().lower()
    if low.startswith("mssql") or "sqlserver" in low:
        return "mssql"
    if low.startswith("postgresql") or low.startswith("postgres"):
        raise ValueError(
            "PostgreSQL URLs are not implemented yet; use sqlite or mssql+…"
        )
    return "sqlite"


def _sqlite_url_from_path(path: Path) -> str:
    return f"sqlite:///{path.resolve()}"


def resolve_warehouse_config(
    *,
    url: str | None = None,
    domain_hints: dict[str, Any] | None = None,
    prefer_manifest: bool = True,
) -> WarehouseConfig:
    """Resolve connection URL + filters.

    Priority for URL:
      1. explicit ``url`` arg
      2. env WAREHOUSE_URL (or configured url_env)
      3. domain.yaml warehouse.url / url_env
      4. settings.yaml warehouse.url
      5. local sqlite path (paths.warehouse)
    """
    wh_settings = _settings_warehouse()
    domain_wh = {}
    if domain_hints and isinstance(domain_hints.get("warehouse"), dict):
        domain_wh = dict(domain_hints["warehouse"])

    url_env = (
        domain_wh.get("url_env")
        or wh_settings.get("url_env")
        or "WAREHOUSE_URL"
    )

    # Manifest warehouse block (runtime) — filter hints only unless URL present in env
    man_wh: dict[str, Any] = {}
    if prefer_manifest:
        try:
            from fmcg_agent.semantic.layer import load_semantic_layer

            man = load_semantic_layer().get("manifest") or {}
            if isinstance(man.get("warehouse"), dict):
                man_wh = dict(man["warehouse"])
                url_env = man_wh.get("url_env") or url_env
        except Exception:
            pass

    resolved_url = (url or "").strip()
    if not resolved_url:
        resolved_url = (os.getenv(str(url_env)) or "").strip()
    if not resolved_url and domain_wh.get("url"):
        resolved_url = str(domain_wh["url"]).strip()
    if not resolved_url and wh_settings.get("url"):
        resolved_url = str(wh_settings["url"]).strip()

    schemas = (
        domain_wh.get("include_schemas")
        or domain_wh.get("schemas")
        or man_wh.get("schemas")
        or wh_settings.get("schemas")
        or ["dbo"]
    )
    include_tables = (
        domain_wh.get("include_tables")
        or man_wh.get("include_tables")
        or wh_settings.get("include_tables")
        or []
    )
    exclude_tables = (
        domain_wh.get("exclude_tables")
        or man_wh.get("exclude_tables")
        or wh_settings.get("exclude_tables")
        or []
    )
    include_views = bool(
        domain_wh.get(
            "include_views",
            man_wh.get(
                "include_views", wh_settings.get("include_views", False)
            ),
        )
    )
    sample_rows = int(
        domain_wh.get(
            "sample_rows", wh_settings.get("sample_rows", 5)
        )
    )

    if resolved_url:
        backend = _detect_backend(resolved_url)
        dialect = "tsql" if backend == "mssql" else "sqlite"
        # Allow manifest/settings override of backend label
        if man_wh.get("backend") == "mssql" or domain_wh.get("backend") == "mssql":
            backend, dialect = "mssql", "tsql"
        return WarehouseConfig(
            backend=backend,
            dialect=dialect,
            url=resolved_url,
            url_env=str(url_env),
            schemas=list(schemas),
            include_tables=list(include_tables),
            exclude_tables=list(exclude_tables),
            include_views=include_views,
            sample_rows=sample_rows,
        )

    if str(man_wh.get("backend") or "").lower() == "mssql":
        raise ValueError(
            f"Semantic layer was ingested from SQL Server but "
            f"${{{url_env}}} is unset. Export a read-only connection URL to query."
        )

    # Default: local SQLite file
    db_path = resolve_path("warehouse")
    return WarehouseConfig(
        backend="sqlite",
        dialect="sqlite",
        url=_sqlite_url_from_path(db_path),
        url_env=str(url_env),
        schemas=["main"],
        include_tables=list(include_tables),
        exclude_tables=list(exclude_tables),
        include_views=include_views,
        sample_rows=sample_rows,
    )


def warehouse_config_from_manifest(
    manifest: dict[str, Any] | None = None,
) -> WarehouseConfig:
    """Build config preferring manifest warehouse block + current env URL."""
    man = manifest
    if man is None:
        try:
            from fmcg_agent.semantic.layer import load_semantic_layer

            man = load_semantic_layer().get("manifest") or {}
        except Exception:
            man = {}
    wh = dict((man or {}).get("warehouse") or {})
    # Merge as domain_hints so filters apply
    return resolve_warehouse_config(
        domain_hints={"warehouse": wh} if wh else None,
        prefer_manifest=True,
    )


def build_backend(config: WarehouseConfig | None = None) -> WarehouseBackend:
    cfg = config or resolve_warehouse_config()
    if cfg.backend == "mssql":
        from fmcg_agent.warehouse.mssql_backend import MssqlBackend

        return MssqlBackend(cfg)
    # sqlite — strip sqlite:/// to path, or use settings path
    path = resolve_path("warehouse")
    url = cfg.url or ""
    if url.startswith("sqlite:///"):
        path = Path(url.replace("sqlite:///", "", 1))
        if not path.is_absolute():
            path = ROOT / path
    return SqliteBackend(cfg, path)


@lru_cache(maxsize=1)
def get_backend() -> WarehouseBackend:
    """Process-wide backend (cleared on ingest)."""
    return build_backend(resolve_warehouse_config(prefer_manifest=True))


def clear_backend_cache() -> None:
    get_backend.cache_clear()
    try:
        from fmcg_agent.tools.sql_safety import clear_table_column_cache

        clear_table_column_cache()
    except Exception:
        pass
