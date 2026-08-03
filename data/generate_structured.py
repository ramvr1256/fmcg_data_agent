"""Generate structured FMCG CSVs, SQLite-ready tables, and entity_registry.json."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)

RNG = np.random.default_rng(42)

BRANDS = {
    "AquaFizz": ("Beverages", ["AF-COLA-500", "AF-COLA-1250", "AF-LIME-500", "AF-MANGO-250"]),
    "GlowVeda": ("Personal Care", ["GV-SOAP-75", "GV-SOAP-125", "GV-FW-100", "GV-SH-180"]),
    "CrunchOn": ("Snacks", ["CO-MASALA-60", "CO-SALTED-60", "CO-NACHOS-80", "CO-PARTY-150"]),
    "PureHome": ("Home Care", ["PH-DET-1KG", "PH-DET-500", "PH-DISH-500", "PH-FLOOR-975"]),
    "Dentyl": ("Oral Care", ["DN-PASTE-100", "DN-PASTE-150", "DN-HERB-100", "DN-BRUSH-1"]),
}

SKU_META = {
    "AF-COLA-500": ("Cola 500ml", "500ml", 40, "2022-01"),
    "AF-COLA-1250": ("Cola 1.25L", "1.25L", 65, "2022-01"),
    "AF-LIME-500": ("Lime 500ml", "500ml", 40, "2022-06"),
    "AF-MANGO-250": ("Mango 250ml", "250ml", 25, "2023-01"),
    "GV-SOAP-75": ("Soap 75g", "75g", 35, "2021-01"),
    "GV-SOAP-125": ("Soap 125g", "125g", 55, "2021-01"),
    "GV-FW-100": ("Facewash 100ml", "100ml", 120, "2022-03"),
    "GV-SH-180": ("Shampoo 180ml", "180ml", 145, "2022-03"),
    "CO-MASALA-60": ("Masala 60g", "60g", 20, "2021-06"),
    "CO-SALTED-60": ("Salted 60g", "60g", 18, "2021-06"),
    "CO-NACHOS-80": ("Nachos 80g", "80g", 40, "2023-02"),
    "CO-PARTY-150": ("Party Pack 150g", "150g", 70, "2023-02"),
    "PH-DET-1KG": ("Detergent 1kg", "1kg", 180, "2020-01"),
    "PH-DET-500": ("Detergent 500g", "500g", 95, "2020-01"),
    "PH-DISH-500": ("Dishwash 500ml", "500ml", 85, "2021-04"),
    "PH-FLOOR-975": ("Floor Cleaner 975ml", "975ml", 110, "2021-04"),
    "DN-PASTE-100": ("Paste 100g", "100g", 75, "2020-08"),
    "DN-PASTE-150": ("Paste 150g", "150g", 110, "2020-08"),
    "DN-HERB-100": ("Herbal 100g", "100g", 95, "2025-01"),
    "DN-BRUSH-1": ("Brush", "1pc", 45, "2021-01"),
}

GEO = {
    "North": ["Delhi", "Punjab", "Uttar Pradesh"],
    "South": ["Karnataka", "Tamil Nadu", "Telangana"],
    "East": ["West Bengal", "Bihar", "Odisha"],
    "West": ["Maharashtra", "Gujarat", "Rajasthan"],
}

CHANNELS = {"GT": "General Trade", "MT": "Modern Trade", "ECOM": "E-Commerce"}
CHANNEL_MIX = {"GT": 0.55, "MT": 0.30, "ECOM": 0.15}
CHANNEL_REALIZATION = {"GT": 0.96, "MT": 0.92, "ECOM": 0.88}

MONTHS = pd.period_range("2023-07", "2025-06", freq="M").astype(str).tolist()


def _build_dims() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    products = []
    for brand, (category, skus) in BRANDS.items():
        for sku in skus:
            name, pack, mrp, launch = SKU_META[sku]
            products.append(
                {
                    "sku_id": sku,
                    "sku_name": name,
                    "brand": brand,
                    "category": category,
                    "pack_size": pack,
                    "mrp_inr": float(mrp),
                    "launch_month": launch,
                }
            )
    dim_product = pd.DataFrame(products)

    geos = []
    for region, states in GEO.items():
        for state in states:
            code = state[:3].upper().replace(" ", "")
            geos.append(
                {
                    "geo_id": f"{region[:1]}-{code}",
                    "state": state,
                    "region": region,
                }
            )
    # Fix collisions with explicit ids
    geos = []
    for region, states in GEO.items():
        for i, state in enumerate(states, 1):
            geos.append(
                {
                    "geo_id": f"{region[0]}{i}",
                    "state": state,
                    "region": region,
                }
            )
    dim_geo = pd.DataFrame(geos)
    dim_channel = pd.DataFrame(
        [{"channel_id": k, "channel_name": v} for k, v in CHANNELS.items()]
    )
    return dim_product, dim_geo, dim_channel


def _state_weight(state: str) -> float:
    weights = {
        "Maharashtra": 1.4,
        "Uttar Pradesh": 1.3,
        "Tamil Nadu": 1.15,
        "Karnataka": 1.1,
        "Gujarat": 1.1,
        "Delhi": 1.05,
        "West Bengal": 1.05,
        "Telangana": 1.0,
        "Rajasthan": 0.95,
        "Punjab": 0.9,
        "Bihar": 0.85,
        "Odisha": 0.8,
    }
    return weights.get(state, 1.0)


def _seasonality(category: str, month: str) -> float:
    m = int(month.split("-")[1])
    if category == "Beverages" and m in (3, 4, 5, 6):
        return 1.35
    if category == "Snacks" and m in (10, 11):
        return 1.25
    return 1.0


def _yoy_factor(brand: str, month: str) -> float:
    # ~8-12% annual growth from 2023-07 baseline
    growth = {
        "AquaFizz": 0.10,
        "GlowVeda": 0.12,
        "CrunchOn": 0.09,
        "PureHome": 0.08,
        "Dentyl": 0.11,
    }[brand]
    idx = MONTHS.index(month)
    return (1 + growth) ** (idx / 12)


def _event_multipliers(brand: str, region: str, month: str, sku_id: str) -> tuple[float, float]:
    """Return (units_mult, stockout_extra)."""
    units = 1.0
    stockout = 0.0

    # E1 AquaFizz South strike
    if brand == "AquaFizz" and region == "South" and month in ("2025-04", "2025-05"):
        units *= 0.55
        stockout += float(RNG.integers(6, 13))

    # E2 CrunchOn IPL West
    if brand == "CrunchOn" and region == "West" and month in ("2025-03", "2025-04", "2025-05"):
        units *= 1.4

    # E3 PureHome East flood
    if brand == "PureHome" and region == "East" and month in ("2024-09", "2024-10"):
        units *= 0.6
        stockout += float(RNG.integers(8, 15))

    # E4 GlowVeda relaunch
    if brand == "GlowVeda" and month >= "2024-08":
        units *= 1.25

    # E5 Dentyl Herbal ramp
    if sku_id == "DN-HERB-100":
        ramp = {"2025-01": 0.25, "2025-02": 0.5, "2025-03": 0.75, "2025-04": 1.0}
        if month < "2025-01":
            units = 0.0
        else:
            units *= ramp.get(month, 1.0)

    # E6 PureHome price increase elasticity
    if brand == "PureHome" and month >= "2025-04":
        units *= 0.98

    return units, stockout


def _mrp_for(sku_id: str, brand: str, month: str, base_mrp: float) -> float:
    mrp = base_mrp
    if brand == "GlowVeda" and month >= "2024-08":
        mrp *= 1.05
    if brand == "PureHome" and month >= "2025-04":
        mrp *= 1.03
    return mrp


def generate_facts(
    dim_product: pd.DataFrame, dim_geo: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    sales_rows: list[dict] = []
    inv_rows: list[dict] = []
    mkt_rows: list[dict] = []

    base_demand = {
        "AquaFizz": 4200,
        "GlowVeda": 2800,
        "CrunchOn": 5000,
        "PureHome": 2200,
        "Dentyl": 1800,
    }

    for month in MONTHS:
        # marketing first so we can plant E2 spend
        for brand in BRANDS:
            for region in GEO:
                for media in ("TV", "Digital", "Print", "Outdoor"):
                    spend = float(RNG.lognormal(mean=11.5, sigma=0.35))
                    if (
                        brand == "CrunchOn"
                        and region == "West"
                        and month in ("2025-03", "2025-04", "2025-05")
                        and media in ("TV", "Digital")
                    ):
                        spend *= 3.0
                    mkt_rows.append(
                        {
                            "month": month,
                            "brand": brand,
                            "region": region,
                            "media_type": media,
                            "spend_inr": round(spend, 2),
                        }
                    )

        for _, prod in dim_product.iterrows():
            for _, geo in dim_geo.iterrows():
                # ECOM mix drifts +0.4pp/quarter from base
                q_idx = MONTHS.index(month) // 3
                ecom = min(0.15 + 0.004 * q_idx, 0.28)
                rem = 1 - ecom
                mix = {"GT": rem * 0.55 / 0.85, "MT": rem * 0.30 / 0.85, "ECOM": ecom}

                units_mult, stockout_extra = _event_multipliers(
                    prod.brand, geo.region, month, prod.sku_id
                )
                mrp = _mrp_for(prod.sku_id, prod.brand, month, float(prod.mrp_inr))

                for ch, share in mix.items():
                    base = base_demand[prod.brand] / len(BRANDS[prod.brand][1])
                    units = (
                        base
                        * share
                        * _state_weight(geo.state)
                        * _seasonality(prod.category, month)
                        * _yoy_factor(prod.brand, month)
                        * units_mult
                        * float(RNG.lognormal(0, 0.05))
                    )
                    units = int(max(0, round(units)))
                    gross = units * mrp * CHANNEL_REALIZATION[ch]
                    disc_rate = 0.10 if ch == "ECOM" else float(RNG.uniform(0.06, 0.10))
                    discount = gross * disc_rate
                    returns = gross * float(RNG.uniform(0.005, 0.02))
                    net = max(0.0, gross - discount - returns)
                    sales_rows.append(
                        {
                            "month": month,
                            "sku_id": prod.sku_id,
                            "geo_id": geo.geo_id,
                            "channel_id": ch,
                            "units_sold": units,
                            "gross_revenue_inr": round(gross, 2),
                            "discount_inr": round(discount, 2),
                            "returns_inr": round(returns, 2),
                            "net_revenue_inr": round(net, 2),
                        }
                    )

                closing = int(max(0, RNG.integers(200, 2000) * units_mult))
                stockout = int(min(28, stockout_extra + RNG.integers(0, 3)))
                inv_rows.append(
                    {
                        "month": month,
                        "sku_id": prod.sku_id,
                        "geo_id": geo.geo_id,
                        "closing_stock_units": closing,
                        "stockout_days": stockout,
                    }
                )

    return pd.DataFrame(sales_rows), pd.DataFrame(mkt_rows), pd.DataFrame(inv_rows)


def build_meta() -> tuple[pd.DataFrame, pd.DataFrame]:
    kpis = [
        {
            "kpi_id": "net_revenue",
            "kpi_name": "Net Revenue",
            "aliases": "NR,net rev,net revenue",
            "definition": "Gross revenue minus discounts and returns",
            "formula_sql": "SUM(net_revenue_inr)",
            "unit": "INR",
            "grain": "month x sku x geo x channel",
            "source_table": "fact_sales",
        },
        {
            "kpi_id": "gross_revenue",
            "kpi_name": "Gross Revenue",
            "aliases": "GR,gross revenue",
            "definition": "Units sold times realized MRP",
            "formula_sql": "SUM(gross_revenue_inr)",
            "unit": "INR",
            "grain": "month x sku x geo x channel",
            "source_table": "fact_sales",
        },
        {
            "kpi_id": "units_sold",
            "kpi_name": "Units Sold",
            "aliases": "vol,volume,offtake,units",
            "definition": "Units sold",
            "formula_sql": "SUM(units_sold)",
            "unit": "units",
            "grain": "month x sku x geo x channel",
            "source_table": "fact_sales",
        },
        {
            "kpi_id": "avg_selling_price",
            "kpi_name": "Average Selling Price",
            "aliases": "ASP,avg selling price",
            "definition": "Net revenue / units sold",
            "formula_sql": "SUM(net_revenue_inr)/NULLIF(SUM(units_sold),0)",
            "unit": "INR",
            "grain": "month x sku x geo x channel",
            "source_table": "fact_sales",
        },
        {
            "kpi_id": "marketing_spend",
            "kpi_name": "Marketing Spend",
            "aliases": "spend,adex,marketing spend",
            "definition": "Media spend",
            "formula_sql": "SUM(spend_inr)",
            "unit": "INR",
            "grain": "month x brand x region x media",
            "source_table": "fact_marketing",
        },
        {
            "kpi_id": "marketing_roi",
            "kpi_name": "Marketing ROI (proxy)",
            "aliases": "ROI,marketing roi",
            "definition": "Net revenue / marketing spend at brand-region-month (proxy)",
            "formula_sql": "net_revenue/spend",
            "unit": "ratio",
            "grain": "month x brand x region",
            "source_table": "fact_sales+fact_marketing",
        },
        {
            "kpi_id": "stockout_days",
            "kpi_name": "Stockout Days",
            "aliases": "stockout,oos days",
            "definition": "Days with stockout",
            "formula_sql": "SUM(stockout_days)",
            "unit": "days",
            "grain": "month x sku x geo",
            "source_table": "fact_inventory",
        },
    ]
    hierarchy = [
        {"dimension": "geography", "level": "nation", "parent_level": None, "source_column": None},
        {"dimension": "geography", "level": "region", "parent_level": "nation", "source_column": "region"},
        {"dimension": "geography", "level": "state", "parent_level": "region", "source_column": "state"},
        {"dimension": "product", "level": "category", "parent_level": None, "source_column": "category"},
        {"dimension": "product", "level": "brand", "parent_level": "category", "source_column": "brand"},
        {"dimension": "product", "level": "sku", "parent_level": "brand", "source_column": "sku_id"},
        {"dimension": "time", "level": "fiscal_year", "parent_level": None, "source_column": None},
        {"dimension": "time", "level": "quarter", "parent_level": "fiscal_year", "source_column": None},
        {"dimension": "time", "level": "month", "parent_level": "quarter", "source_column": "month"},
    ]
    return pd.DataFrame(kpis), pd.DataFrame(hierarchy)


def build_entity_registry(dim_product: pd.DataFrame, dim_geo: pd.DataFrame) -> list[dict]:
    reg: list[dict] = []
    brand_aliases = {
        "AquaFizz": ["AF", "Aqua Fizz", "aquafiz", "aquafizz"],
        "GlowVeda": ["GV", "Glow Veda", "glowveda"],
        "CrunchOn": ["CO", "Crunch On", "crunchon"],
        "PureHome": ["PH", "Pure Home", "purehome"],
        "Dentyl": ["DN", "dentyl"],
    }
    for brand, aliases in brand_aliases.items():
        reg.append({"canonical": brand, "type": "brand", "aliases": aliases})

    for _, row in dim_product.iterrows():
        reg.append(
            {
                "canonical": row.sku_id,
                "type": "sku",
                "aliases": [row.sku_name, row.sku_name.lower()],
            }
        )

    for region in GEO:
        reg.append({"canonical": region, "type": "region", "aliases": [region.lower()]})
    for _, row in dim_geo.iterrows():
        aliases = [row.state.lower()]
        if row.state == "Maharashtra":
            aliases += ["mumbai", "bombay"]  # city → state fallback demo
        if row.state == "Delhi":
            aliases += ["ncr", "new delhi"]
        if row.state == "Karnataka":
            aliases += ["bangalore", "bengaluru"]
        reg.append({"canonical": row.state, "type": "state", "aliases": aliases})

    reg.extend(
        [
            {"canonical": "GT", "type": "channel", "aliases": ["general trade", "kirana", "gt"]},
            {"canonical": "MT", "type": "channel", "aliases": ["modern trade", "mt"]},
            {"canonical": "ECOM", "type": "channel", "aliases": ["ecom", "e-com", "online", "ecommerce"]},
            {"canonical": "net_revenue", "type": "kpi", "aliases": ["nr", "net rev", "net revenue", "revenue"]},
            {"canonical": "gross_revenue", "type": "kpi", "aliases": ["gr", "gross revenue"]},
            {"canonical": "units_sold", "type": "kpi", "aliases": ["vol", "volume", "offtake", "units", "sales"]},
            {"canonical": "avg_selling_price", "type": "kpi", "aliases": ["asp", "avg selling price"]},
            {"canonical": "marketing_spend", "type": "kpi", "aliases": ["spend", "adex", "marketing spend"]},
            {"canonical": "marketing_roi", "type": "kpi", "aliases": ["roi", "marketing roi"]},
            {"canonical": "stockout_days", "type": "kpi", "aliases": ["stockout", "oos days"]},
        ]
    )
    return reg


def main() -> None:
    dim_product, dim_geo, dim_channel = _build_dims()
    fact_sales, fact_marketing, fact_inventory = generate_facts(dim_product, dim_geo)
    meta_kpi, meta_hierarchy = build_meta()
    registry = build_entity_registry(dim_product, dim_geo)

    dim_product.to_csv(RAW / "dim_product.csv", index=False)
    dim_geo.to_csv(RAW / "dim_geo.csv", index=False)
    dim_channel.to_csv(RAW / "dim_channel.csv", index=False)
    fact_sales.to_csv(RAW / "fact_sales.csv", index=False)
    fact_marketing.to_csv(RAW / "fact_marketing.csv", index=False)
    fact_inventory.to_csv(RAW / "fact_inventory.csv", index=False)
    meta_kpi.to_csv(RAW / "meta_kpi.csv", index=False)
    meta_hierarchy.to_csv(RAW / "meta_hierarchy.csv", index=False)

    reg_path = ROOT / "data" / "entity_registry.json"
    reg_path.write_text(json.dumps(registry, indent=2))

    # Spot-check E1
    merged = fact_sales.merge(dim_product, on="sku_id").merge(dim_geo, on="geo_id")
    af = merged[merged.brand == "AquaFizz"]
    south = af[af.region == "South"]
    m03 = south[south.month == "2025-03"].units_sold.sum()
    m04 = south[south.month == "2025-04"].units_sold.sum()
    ratio = m04 / m03 if m03 else 0
    print(f"Wrote {len(fact_sales)} sales rows, registry={len(registry)} entities")
    print(f"E1 check AF South units Apr/Mar ratio={ratio:.3f} (expect ~0.55)")


if __name__ == "__main__":
    main()
