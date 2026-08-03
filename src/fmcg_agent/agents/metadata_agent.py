"""Deterministic metadata discovery agent (no LLM SQL)."""

from __future__ import annotations

from typing import Any

from fmcg_agent.config import get_settings
from fmcg_agent.formatting import md_table
from fmcg_agent.semantic.layer import get_capability_card, get_documents_catalog


def run_metadata_agent(query: str = "") -> dict[str, Any]:
    """Answer what KPIs / brands / periods / docs dimensions exist."""
    del query  # reserved for future filtering
    card = get_capability_card()
    kpis: list[dict[str, Any]] = []
    brands: list[str] = []
    regions: list[str] = []
    channels: list[dict[str, Any]] = []
    months: tuple[Any, Any] = (None, None)
    backend_label = "none"
    try:
        from fmcg_agent.warehouse import get_backend

        backend = get_backend()
        backend_label = backend.backend_name
        tables = {t.split(".")[-1] for t in backend.list_tables()}

        def q(sql: str) -> list[dict[str, Any]]:
            res = backend.query(sql)
            return res.rows if not res.error else []

        if "meta_kpi" in tables:
            kpis = q(
                "SELECT kpi_id, kpi_name, unit, grain, definition FROM meta_kpi"
            )
        if "dim_product" in tables:
            brands = [
                r["brand"]
                for r in q(
                    "SELECT DISTINCT brand FROM dim_product ORDER BY brand"
                )
                if r.get("brand") is not None
            ]
        if "dim_geo" in tables:
            regions = [
                r["region"]
                for r in q(
                    "SELECT DISTINCT region FROM dim_geo ORDER BY region"
                )
                if r.get("region") is not None
            ]
        if "dim_channel" in tables:
            channels = q(
                "SELECT channel_id, channel_name FROM dim_channel"
            )
        if "fact_sales" in tables:
            rows = q("SELECT MIN(month) AS lo, MAX(month) AS hi FROM fact_sales")
            if rows:
                months = (rows[0].get("lo"), rows[0].get("hi"))
    except Exception:
        pass

    catalog = get_documents_catalog()
    doc_types = sorted(
        {str(c.get("doc_type") or "document") for c in catalog}
    )
    today = get_settings().get("time", {}).get("today", "")
    fy_month = get_settings().get("time", {}).get("fy_start_month", 4)

    text = (
        f"_Warehouse backend: `{backend_label}`_\n\n"
        "## Available KPIs\n"
        + (md_table(kpis) if kpis else "_none_")
        + "\n\n## Brands\n"
        + (", ".join(brands) if brands else "_none_")
        + "\n\n## Regions\n"
        + (", ".join(regions) if regions else "_none_")
        + "\n\n## Channels\n"
        + (md_table(channels) if channels else "_none_")
        + f"\n\n## Fact period coverage\n{months[0]} → {months[1]} "
        f"(TODAY anchor {today}; FY start month={fy_month})\n"
        + (
            f"\n## Document types\n{', '.join(doc_types)}\n"
            if doc_types
            else "\n## Document types\n_none ingested yet_\n"
        )
    )
    if card:
        text = card.strip() + "\n\n---\n\n" + text
    return {
        "result": text,
        "evidence": "[SQL] metadata catalog",
        "citations": [],
        "error": None,
    }


def capability_card() -> str:
    """Short capability card for greetings."""
    card = get_capability_card()
    if card:
        return card
    meta = run_metadata_agent()
    return meta["result"]
