"""Unit tests for SQL safety controls."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fmcg_agent.tools.sql_safety import check  # noqa: E402

ALLOW = {
    "dim_product",
    "dim_geo",
    "dim_channel",
    "fact_sales",
    "fact_marketing",
    "fact_inventory",
    "meta_kpi",
    "meta_hierarchy",
}


def test_allows_simple_select():
    assert check("SELECT brand, SUM(net_revenue_inr) FROM fact_sales JOIN dim_product USING(sku_id) GROUP BY 1", ALLOW) is None


def test_rejects_drop():
    assert check("DROP TABLE fact_sales", ALLOW)


def test_rejects_delete():
    assert check("DELETE FROM fact_sales", ALLOW)


def test_rejects_insert():
    assert check("INSERT INTO fact_sales VALUES (1)", ALLOW)


def test_rejects_update():
    assert check("UPDATE fact_sales SET units_sold=0", ALLOW)


def test_rejects_attach():
    assert check("ATTACH DATABASE 'evil.db' AS evil", ALLOW)


def test_rejects_pragma():
    assert check("PRAGMA table_info(fact_sales)", ALLOW)


def test_rejects_stacked():
    assert check("SELECT 1; DROP TABLE fact_sales", ALLOW)


def test_rejects_unknown_table():
    assert check("SELECT * FROM users", ALLOW)


def test_rejects_dml_in_cte_style_create():
    assert check("CREATE TABLE x AS SELECT * FROM fact_sales", ALLOW)
