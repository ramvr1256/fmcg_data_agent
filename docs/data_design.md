# Data design

The demo company is **NovaCare Consumer Goods** — a fictional Indian FMCG business. Numbers and documents tell the **same stories** on purpose, so hybrid questions (“why did South dip?”) can be answered from SQL *and* cited docs.

## Structured data (`data/warehouse.db`)

| Item | Detail |
|---|---|
| **How it’s built** | `data/generate_structured.py` (fixed seed) or `make ingest` from inbox CSVs |
| **Grain** | month × SKU × state × channel (~17k `fact_sales` rows) |
| **Time range** | Jul 2023 → Jun 2025 |
| **“Today” in the demo** | `2025-07-15` — so “last quarter” always means the same thing |

**Main tables:** `dim_product`, `dim_geo`, `dim_channel`, `fact_sales`, `fact_marketing`, `fact_inventory`, `meta_kpi`, `meta_hierarchy`.

**Deliberate gap:** There is **no city-level** sales data. That lets us demo hierarchy fallback (“Mumbai” → Maharashtra).

## Documents (`data/documents/`)

- 12 markdown files with YAML front-matter
- `data/generate_documents.py` embeds **real figures from the CSVs** so docs and SQL agree
- Indexed with `make index` or the ingest pipeline → Chroma + BM25

## Planted events (same story in numbers + docs)

| Event | What the warehouse shows | Document |
|---|---|---|
| AquaFizz South distributor strike (Apr–May 2025) | Units ~55% of normal | `aquafizz_south_distributor_incident.md` |
| CrunchOn IPL West campaign (Mar–May 2025) | Spend ×3, units ×1.4 | `crunchon_ipl_campaign_postmortem.md` |
| PureHome East flood (Sep–Oct 2024) | Units ×0.6 | `purehome_east_supply_incident.md` |
| GlowVeda relaunch | Units +25%, MRP +5% | `glowveda_relaunch_strategy.md` |
| Dentyl Herbal launch | Ramp Jan–Apr 2025 | `dentyl_herbal_launch_plan.md` |
| PureHome price increase | Mild elasticity | `pricing_policy_fy26.md` |

These events are also listed in `config/domain_pack_fmcg.yaml` as `planted_events` so the planner knows IPL 2025 vs strike timing.
