# Data design

Fictional company: **NovaCare Consumer Goods** (India).

## Structured

- Generator: `data/generate_structured.py` (seed=42)
- Warehouse: `data/warehouse.db` via `scripts/build_db.py`
- Grain: month × sku × state × channel (~17k `fact_sales` rows)
- Period: 2023-07 → 2025-06; `TODAY=2025-07-15`

Tables: `dim_product`, `dim_geo`, `dim_channel`, `fact_sales`, `fact_marketing`, `fact_inventory`, `meta_kpi`, `meta_hierarchy`.

City grain is intentionally absent (hierarchy fallback demo: Mumbai → Maharashtra).

## Unstructured

- Generator: `data/generate_documents.py` embeds real figures from CSVs into 12 markdown docs with YAML front-matter.
- Indexed by `scripts/build_index.py` into local Chroma.

## Overlap

Every planted commercial event exists in both numbers and at least one document (strike, IPL, flood, relaunch, herbal launch, price increase). That is the assignment’s overlapping-entities requirement done concretely.
