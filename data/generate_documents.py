"""Generate 12 markdown documents with YAML front-matter and real figures from CSVs."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
DOCS = ROOT / "data" / "documents"
DOCS.mkdir(parents=True, exist_ok=True)


def _load() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    sales = pd.read_csv(RAW / "fact_sales.csv")
    products = pd.read_csv(RAW / "dim_product.csv")
    geo = pd.read_csv(RAW / "dim_geo.csv")
    marketing = pd.read_csv(RAW / "fact_marketing.csv")
    merged = sales.merge(products, on="sku_id").merge(geo, on="geo_id")
    return merged, marketing, products


def inr_cr(x: float) -> str:
    return f"₹ {x / 1e7:.2f} Cr"


def write(name: str, body: str) -> None:
    (DOCS / name).write_text(body.strip() + "\n")


def main() -> None:
    sales, marketing, products = _load()

    af_south_mar = sales[
        (sales.brand == "AquaFizz") & (sales.region == "South") & (sales.month == "2025-03")
    ].net_revenue_inr.sum()
    af_south_apr = sales[
        (sales.brand == "AquaFizz") & (sales.region == "South") & (sales.month == "2025-04")
    ].net_revenue_inr.sum()
    af_south_may = sales[
        (sales.brand == "AquaFizz") & (sales.region == "South") & (sales.month == "2025-05")
    ].net_revenue_inr.sum()
    af_units_mar = sales[
        (sales.brand == "AquaFizz") & (sales.region == "South") & (sales.month == "2025-03")
    ].units_sold.sum()
    af_units_apr = sales[
        (sales.brand == "AquaFizz") & (sales.region == "South") & (sales.month == "2025-04")
    ].units_sold.sum()

    co_west_spend = marketing[
        (marketing.brand == "CrunchOn")
        & (marketing.region == "West")
        & (marketing.month.isin(["2025-03", "2025-04", "2025-05"]))
    ].spend_inr.sum()
    co_west_units = sales[
        (sales.brand == "CrunchOn")
        & (sales.region == "West")
        & (sales.month.isin(["2025-03", "2025-04", "2025-05"]))
    ].units_sold.sum()
    co_rest_units = sales[
        (sales.brand == "CrunchOn")
        & (sales.region != "West")
        & (sales.month.isin(["2025-03", "2025-04", "2025-05"]))
    ].units_sold.sum()

    ph_east_sep = sales[
        (sales.brand == "PureHome") & (sales.region == "East") & (sales.month == "2024-09")
    ].units_sold.sum()
    ph_east_aug = sales[
        (sales.brand == "PureHome") & (sales.region == "East") & (sales.month == "2024-08")
    ].units_sold.sum()

    gv_jul = sales[(sales.brand == "GlowVeda") & (sales.month == "2024-07")].units_sold.sum()
    gv_sep = sales[(sales.brand == "GlowVeda") & (sales.month == "2024-09")].units_sold.sum()

    dn_herb = sales[
        (sales.sku_id == "DN-HERB-100") & (sales.month.isin(["2025-01", "2025-02", "2025-03", "2025-04"]))
    ].groupby("month").units_sold.sum()

    q1_fy26 = sales[sales.month.isin(["2025-04", "2025-05", "2025-06"])]
    q4_fy25 = sales[sales.month.isin(["2025-01", "2025-02", "2025-03"])]

    write(
        "aquafizz_south_distributor_incident.md",
        f"""---
doc_id: DOC-003
title: "AquaFizz South Distributor Disruption — Incident Report"
doc_type: incident_report
brands: [AquaFizz]
regions: [South]
period_start: 2025-04
period_end: 2025-05
published: 2025-06-02
tags: [supply-chain, distribution, revenue-impact]
---

# AquaFizz South Distributor Disruption — Incident Report

## Summary

In April–May 2025, AquaFizz faced a multi-week distributor strike across the South region
(Karnataka, Tamil Nadu, Telangana). Primary warehouse throughput fell sharply and modern-trade
fill rates deteriorated.

## Impact

South AquaFizz units declined from {af_units_mar:,} in March 2025 to {af_units_apr:,} in April
(≈ {af_units_apr / af_units_mar * 100:.0f}% of prior month). Net revenue moved from
{inr_cr(af_south_mar)} to {inr_cr(af_south_apr)} in April and {inr_cr(af_south_may)} in May.

Stockout days in South SKUs rose into the 6–12 day range during the disruption window.

## Root cause

Contract renegotiation with three key distributors stalled. Alternate GT coverage was insufficient
for peak summer beverage demand.

## Recovery actions

Temporary MT allocation priority, alternate transporter contracts, and a June recovery plan were
approved by the South commercial lead.
""",
    )

    write(
        "qbr_q1_fy26.md",
        f"""---
doc_id: DOC-001
title: "QBR Q1 FY26"
doc_type: qbr
brands: [AquaFizz, GlowVeda, CrunchOn, PureHome, Dentyl]
regions: [North, South, East, West]
period_start: 2025-04
period_end: 2025-06
published: 2025-07-10
tags: [qbr, performance, fy26]
---

# QBR Q1 FY26 (Apr–Jun 2025)

## Headline

Company net revenue in Q1 FY26 totaled {inr_cr(q1_fy26.net_revenue_inr.sum())}.

## Brand callouts

- **AquaFizz**: South distributor disruption depressed April–May offtake; recovery started in June.
  South AquaFizz net revenue Apr {inr_cr(af_south_apr)} / May {inr_cr(af_south_may)}.
- **CrunchOn**: West IPL campaign drove strong offtake vs rest of India.
- **PureHome**: Price increase of ~3% live from April with mild elasticity.
- **Dentyl**: Herbal SKU continued ramp after January launch.
- **GlowVeda**: Post-relaunch trajectory remains healthy.

## Risks

South beverage distribution capacity and East home-care inventory buffers remain watch items.
""",
    )

    write(
        "qbr_q4_fy25.md",
        f"""---
doc_id: DOC-002
title: "QBR Q4 FY25"
doc_type: qbr
brands: [AquaFizz, GlowVeda, CrunchOn, PureHome, Dentyl]
regions: [North, South, East, West]
period_start: 2025-01
period_end: 2025-03
published: 2025-04-12
tags: [qbr, performance, fy25]
---

# QBR Q4 FY25 (Jan–Mar 2025)

Net revenue for Q4 FY25 was {inr_cr(q4_fy25.net_revenue_inr.sum())}. Dentyl Herbal launch
began in January. CrunchOn IPL media flight started in March in West.
""",
    )

    write(
        "crunchon_ipl_campaign_postmortem.md",
        f"""---
doc_id: DOC-004
title: "CrunchOn IPL Campaign Postmortem"
doc_type: campaign
brands: [CrunchOn]
regions: [West]
period_start: 2025-03
period_end: 2025-05
published: 2025-06-15
tags: [campaign, ipl, marketing, roi]
---

# CrunchOn IPL Campaign Postmortem

## Spend

West media spend (TV + Digital heavy-up) across Mar–May 2025 totaled {inr_cr(co_west_spend)}.

## Results

West CrunchOn units in the campaign window: {co_west_units:,}. Rest-of-India units in the same
window: {co_rest_units:,}. Campaign is treated as a successful regional heavy-up with clear
offtake lift in Maharashtra, Gujarat, and Rajasthan.
""",
    )

    write(
        "purehome_east_supply_incident.md",
        f"""---
doc_id: DOC-005
title: "PureHome East Plant Flood — Supply Incident"
doc_type: incident_report
brands: [PureHome]
regions: [East]
period_start: 2024-09
period_end: 2024-10
published: 2024-11-05
tags: [supply-chain, flood, inventory]
---

# PureHome East Plant Flood — Supply Incident

Flooding near the East finishing plant constrained PureHome supply in Sep–Oct 2024.
East units fell from {ph_east_aug:,} in August to {ph_east_sep:,} in September
(~{ph_east_sep / ph_east_aug * 100:.0f}% of prior month). Stockout days rose to 8–14.
""",
    )

    write(
        "glowveda_relaunch_strategy.md",
        f"""---
doc_id: DOC-006
title: "GlowVeda Relaunch Strategy"
doc_type: strategy
brands: [GlowVeda]
regions: [North, South, East, West]
period_start: 2024-08
period_end: 2025-06
published: 2024-07-20
tags: [relaunch, personal-care, pricing]
---

# GlowVeda Relaunch Strategy

From August 2024, GlowVeda relaunched packaging and raised MRP ~5%. National units moved from
{gv_jul:,} in July 2024 to {gv_sep:,} in September 2024, reflecting sustained +25% step-up in
demand after relaunch.
""",
    )

    herb_lines = "\n".join(
        f"- {m}: {int(v):,} units" for m, v in dn_herb.items()
    ) or "- ramp data unavailable"
    write(
        "dentyl_herbal_launch_plan.md",
        f"""---
doc_id: DOC-007
title: "Dentyl Herbal Launch Plan"
doc_type: launch_plan
brands: [Dentyl]
regions: [North, South, East, West]
period_start: 2025-01
period_end: 2025-04
published: 2024-12-10
tags: [launch, oral-care, herbal]
---

# Dentyl Herbal Launch Plan

SKU DN-HERB-100 launched January 2025 with a four-month ramp:

{herb_lines}
""",
    )

    write(
        "pricing_policy_fy26.md",
        """---
doc_id: DOC-008
title: "Pricing Policy FY26"
doc_type: policy
brands: [PureHome]
regions: [North, South, East, West]
period_start: 2025-04
period_end: 2026-03
published: 2025-03-28
tags: [pricing, policy, fy26]
---

# Pricing Policy FY26

Effective April 2025, PureHome MRP increases by approximately 3% across detergent and
dishwash packs. Expected short-run elasticity is mild (~2% volume soft). Other brands remain
on hold pending Q2 review.
""",
    )

    write(
        "competitor_landscape_snacks.md",
        """---
doc_id: DOC-009
title: "Competitor Landscape — Snacks"
doc_type: research
brands: [CrunchOn]
regions: [North, South, East, West]
period_start: 2025-01
period_end: 2025-06
published: 2025-05-20
tags: [competitor, snacks, krispbite]
---

# Competitor Landscape — Snacks

Fictional rival **KrispBite** continues aggressive MT promotions in West and South. CrunchOn
defends via IPL association and Party Pack value messaging. Share pressure is highest in
nachos and masala formats.
""",
    )

    write(
        "market_research_beverages_2025.md",
        """---
doc_id: DOC-010
title: "Market Research Beverages 2025"
doc_type: research
brands: [AquaFizz]
regions: [North, South, East, West]
period_start: 2025-01
period_end: 2025-06
published: 2025-06-01
tags: [market-research, beverages]
---

# Market Research Beverages 2025

Summer demand for cola and lime remains strong. Consumers trade up to 1.25L family packs in MT
while GT prefers 500ml singles. Distribution reliability in South remains a purchase driver.
""",
    )

    write(
        "distribution_expansion_note.md",
        """---
doc_id: DOC-011
title: "Distribution Expansion Note"
doc_type: strategy
brands: [AquaFizz, GlowVeda, CrunchOn, PureHome, Dentyl]
regions: [East, North]
period_start: 2025-01
period_end: 2025-12
published: 2025-02-14
tags: [distribution, expansion, supply-chain]
---

# Distribution Expansion Note

Priority markets for FY26 distributor onboarding: Bihar, Odisha, and UP hinterland. Goal is
to reduce stockout days and improve GT coverage for Dentyl and PureHome.
""",
    )

    fy25 = sales[sales.month.between("2024-04", "2025-03")]
    write(
        "annual_report_extract_fy25.md",
        f"""---
doc_id: DOC-012
title: "Annual Report Extract FY25"
doc_type: annual_report
brands: [AquaFizz, GlowVeda, CrunchOn, PureHome, Dentyl]
regions: [North, South, East, West]
period_start: 2024-04
period_end: 2025-03
published: 2025-05-30
tags: [annual-report, fy25]
---

# Annual Report Extract FY25

NovaCare Consumer Goods FY25 net revenue (Apr 2024–Mar 2025) totaled
{inr_cr(fy25.net_revenue_inr.sum())}. Portfolio spans beverages, personal care, snacks,
home care, and oral care under brands AquaFizz, GlowVeda, CrunchOn, PureHome, and Dentyl.
""",
    )

    print(f"Wrote {len(list(DOCS.glob('*.md')))} documents to {DOCS}")


if __name__ == "__main__":
    main()
