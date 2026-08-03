"""FMCG domain pack + SQL join guardrails."""

from __future__ import annotations

from fmcg_agent.domain import FMCG_FAMILY, clear_domain_cache, get_domain
from fmcg_agent.tools import sql_safety


def test_domain_is_fmcg_without_ingest(monkeypatch):
    clear_domain_cache()
    monkeypatch.setattr(
        "fmcg_agent.domain._has_ingest_artifacts", lambda: False
    )
    monkeypatch.setattr("fmcg_agent.domain._entities_from_semantic", lambda: [])
    clear_domain_cache()
    d = get_domain()
    assert d.family == FMCG_FAMILY
    assert "FMCG" in d.domain_name or "fmcg" in d.scope.lower()
    assert d.sql_guardrails
    assert "Cartesian" in d.sql_guardrails or "fact" in d.sql_guardrails.lower()


def test_reject_multi_fact_join():
    sql = (
        "SELECT a.month, SUM(a.units_sold) FROM fact_sales a "
        "JOIN fact_inventory b ON a.sku_id = b.sku_id GROUP BY 1"
    )
    err = sql_safety.check_multi_fact_join(sql)
    assert err and "fact" in err.lower()


def test_reject_missing_month_equality(monkeypatch):
    monkeypatch.setattr(
        sql_safety,
        "_table_columns",
        lambda: {
            "fact_sales": {"month", "sku_id", "geo_id", "units_sold"},
            "fact_outages": {"month", "sku_id", "geo_id", "forced_outage_hours"},
        },
    )
    sql = (
        "SELECT s.sku_id, SUM(s.units_sold), SUM(o.forced_outage_hours) "
        "FROM fact_sales s JOIN fact_outages o ON s.sku_id = o.sku_id "
        "WHERE s.month BETWEEN '2025-04' AND '2025-06' GROUP BY 1"
    )
    # multi-fact fires first in check()
    err = sql_safety.check(sql, tables={"fact_sales", "fact_outages"})
    assert err


def test_allow_fact_plus_dim(monkeypatch):
    monkeypatch.setattr(
        sql_safety,
        "_table_columns",
        lambda: {
            "fact_sales": {"month", "sku_id", "geo_id", "units_sold"},
            "dim_product": {"sku_id", "brand", "category"},
            "dim_geo": {"geo_id", "region", "state"},
        },
    )
    sql = (
        "SELECT p.brand, SUM(s.units_sold) AS units "
        "FROM fact_sales s "
        "JOIN dim_product p ON s.sku_id = p.sku_id "
        "JOIN dim_geo g ON s.geo_id = g.geo_id "
        "WHERE s.month BETWEEN '2025-04' AND '2025-06' AND g.region = 'South' "
        "GROUP BY p.brand"
    )
    err = sql_safety.check(sql, tables={"fact_sales", "dim_product", "dim_geo"})
    assert err is None
