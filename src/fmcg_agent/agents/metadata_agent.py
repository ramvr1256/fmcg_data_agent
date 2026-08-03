"""Deterministic metadata discovery agent (no LLM SQL)."""

from __future__ import annotations

from typing import Any

from fmcg_agent.config import get_settings
from fmcg_agent.formatting import md_table
from fmcg_agent.semantic.layer import get_capability_card, get_documents_catalog
from fmcg_agent.tools.sql_safety import open_readonly


def run_metadata_agent(query: str = "") -> dict[str, Any]:
    """Answer what KPIs / brands / periods / docs dimensions exist."""
    card = get_capability_card()
    kpis: list[dict[str, Any]] = []
    brands: list[str] = []
    regions: list[str] = []
    channels: list[dict[str, Any]] = []
    months: tuple[Any, Any] = (None, None)
    try:
        conn = open_readonly()
    except Exception:
        conn = None
    if conn is not None:
        try:
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if "meta_kpi" in tables:
                kpis = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT kpi_id, kpi_name, unit, grain, definition FROM meta_kpi"
                    ).fetchall()
                ]
            if "dim_product" in tables:
                brands = [
                    r[0]
                    for r in conn.execute(
                        "SELECT DISTINCT brand FROM dim_product ORDER BY brand"
                    ).fetchall()
                ]
            if "dim_geo" in tables:
                regions = [
                    r[0]
                    for r in conn.execute(
                        "SELECT DISTINCT region FROM dim_geo ORDER BY region"
                    ).fetchall()
                ]
            if "dim_channel" in tables:
                channels = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT channel_id, channel_name FROM dim_channel"
                    ).fetchall()
                ]
            if "fact_sales" in tables:
                months = conn.execute(
                    "SELECT MIN(month), MAX(month) FROM fact_sales"
                ).fetchone()
        finally:
            conn.close()

    catalog = get_documents_catalog()
    doc_types = sorted(
        {str(c.get("doc_type") or "document") for c in catalog}
    )
    today = get_settings().get("time", {}).get("today", "")
    fy_month = get_settings().get("time", {}).get("fy_start_month", 4)

    text = (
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
