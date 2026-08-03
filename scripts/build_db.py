"""Load CSVs into SQLite warehouse with read-friendly PRAGMAs."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
DB = ROOT / "data" / "warehouse.db"

DDL = """
CREATE TABLE dim_product (
  sku_id TEXT PRIMARY KEY, sku_name TEXT NOT NULL, brand TEXT NOT NULL,
  category TEXT NOT NULL, pack_size TEXT NOT NULL, mrp_inr REAL NOT NULL,
  launch_month TEXT NOT NULL);
CREATE TABLE dim_geo (
  geo_id TEXT PRIMARY KEY, state TEXT NOT NULL, region TEXT NOT NULL);
CREATE TABLE dim_channel (channel_id TEXT PRIMARY KEY, channel_name TEXT NOT NULL);
CREATE TABLE fact_sales (
  month TEXT NOT NULL, sku_id TEXT NOT NULL, geo_id TEXT NOT NULL,
  channel_id TEXT NOT NULL, units_sold INTEGER NOT NULL,
  gross_revenue_inr REAL NOT NULL, discount_inr REAL NOT NULL,
  returns_inr REAL NOT NULL, net_revenue_inr REAL NOT NULL);
CREATE TABLE fact_marketing (
  month TEXT NOT NULL, brand TEXT NOT NULL, region TEXT NOT NULL,
  media_type TEXT NOT NULL, spend_inr REAL NOT NULL);
CREATE TABLE fact_inventory (
  month TEXT NOT NULL, sku_id TEXT NOT NULL, geo_id TEXT NOT NULL,
  closing_stock_units INTEGER NOT NULL, stockout_days INTEGER NOT NULL);
CREATE TABLE meta_kpi (
  kpi_id TEXT PRIMARY KEY, kpi_name TEXT, aliases TEXT, definition TEXT,
  formula_sql TEXT, unit TEXT, grain TEXT, source_table TEXT);
CREATE TABLE meta_hierarchy (
  dimension TEXT, level TEXT, parent_level TEXT, source_column TEXT);
"""

TABLES = [
    "dim_product",
    "dim_geo",
    "dim_channel",
    "fact_sales",
    "fact_marketing",
    "fact_inventory",
    "meta_kpi",
    "meta_hierarchy",
]


def main() -> None:
    if DB.exists():
        DB.unlink()
    conn = sqlite3.connect(DB)
    conn.executescript(DDL)
    for table in TABLES:
        df = pd.read_csv(RAW / f"{table}.csv")
        df.to_sql(table, conn, if_exists="append", index=False)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sales_month ON fact_sales(month)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sales_sku ON fact_sales(sku_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_mkt_month ON fact_marketing(month)")
    conn.commit()
    n = conn.execute("SELECT COUNT(*) FROM fact_sales").fetchone()[0]
    conn.close()
    print(f"Built {DB} with {n} fact_sales rows")


if __name__ == "__main__":
    main()
