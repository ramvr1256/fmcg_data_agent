"""Profile CSVs and load them into SQLite warehouse."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

import pandas as pd

from fmcg_agent.ingest.discover import content_hash, sanitize_table_name

# Prefer common star-schema table order when present
PREFERRED_ORDER = [
    "dim_product",
    "dim_geo",
    "dim_channel",
    "fact_sales",
    "fact_marketing",
    "fact_inventory",
    "meta_kpi",
    "meta_hierarchy",
]


def _infer_sqlite_type(series: pd.Series) -> str:
    if pd.api.types.is_integer_dtype(series):
        return "INTEGER"
    if pd.api.types.is_float_dtype(series):
        return "REAL"
    if pd.api.types.is_bool_dtype(series):
        return "INTEGER"
    return "TEXT"


def _looks_like_date(series: pd.Series) -> bool:
    sample = series.dropna().astype(str).head(20)
    if sample.empty:
        return False
    pat = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")
    hits = sum(1 for v in sample if pat.match(v.strip()))
    return hits >= max(1, int(0.7 * len(sample)))


def profile_csv(path: Path, table: str | None = None) -> dict[str, Any]:
    table = table or sanitize_table_name(path)
    df = pd.read_csv(path)
    cols: list[dict[str, Any]] = []
    for name in df.columns:
        s = df[name]
        non_null = int(s.notna().sum())
        nunique = int(s.nunique(dropna=True))
        top = (
            s.dropna().astype(str).value_counts().head(5).to_dict()
            if non_null
            else {}
        )
        cols.append(
            {
                "name": str(name),
                "dtype": str(s.dtype),
                "sqlite_type": _infer_sqlite_type(s),
                "null_pct": round(100.0 * (1 - non_null / max(len(df), 1)), 2),
                "cardinality": nunique,
                "top_values": {str(k): int(v) for k, v in top.items()},
                "date_candidate": _looks_like_date(s),
                "sample": [str(x) for x in s.dropna().head(3).tolist()],
            }
        )
    pk_guess = None
    for c in cols:
        if c["null_pct"] == 0 and c["cardinality"] == len(df) and len(df) > 0:
            pk_guess = c["name"]
            break
    return {
        "table": table,
        "source_path": str(path),
        "content_hash": content_hash(path),
        "row_count": int(len(df)),
        "columns": cols,
        "pk_guess": pk_guess,
        "sample_rows": df.head(5).astype(str).to_dict(orient="records"),
    }


def guess_fk_links(profiles: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Heuristic FK guesses from column name overlap with PK-like dims."""
    links: list[dict[str, str]] = []
    pk_map: dict[str, str] = {}
    for p in profiles:
        if p.get("pk_guess"):
            pk_map[p["pk_guess"]] = p["table"]
        # common dim PK names
        for c in p["columns"]:
            if c["name"].endswith("_id") and c["cardinality"] == p["row_count"]:
                pk_map.setdefault(c["name"], p["table"])

    for p in profiles:
        for c in p["columns"]:
            col = c["name"]
            if col in pk_map and pk_map[col] != p["table"]:
                links.append(
                    {
                        "from_table": p["table"],
                        "from_column": col,
                        "to_table": pk_map[col],
                        "to_column": col,
                        "confidence": "heuristic",
                    }
                )
    # de-dupe
    seen: set[tuple[str, str, str, str]] = set()
    out: list[dict[str, str]] = []
    for link in links:
        key = (
            link["from_table"],
            link["from_column"],
            link["to_table"],
            link["to_column"],
        )
        if key not in seen:
            seen.add(key)
            out.append(link)
    return out


def load_csvs_to_warehouse(
    csv_paths: list[Path],
    db_path: Path,
    raw_copy_dir: Path | None = None,
) -> dict[str, Any]:
    """Rebuild warehouse.db from CSV list. Copies into raw_copy_dir if set."""
    profiles: list[dict[str, Any]] = []
    table_to_path: dict[str, Path] = {}
    for path in csv_paths:
        table = sanitize_table_name(path)
        table_to_path[table] = path
        profiles.append(profile_csv(path, table))

    if raw_copy_dir is not None:
        raw_copy_dir.mkdir(parents=True, exist_ok=True)
        for table, path in table_to_path.items():
            dest = raw_copy_dir / f"{table}.csv"
            dest.write_bytes(path.read_bytes())

    ordered = [t for t in PREFERRED_ORDER if t in table_to_path]
    ordered += sorted(t for t in table_to_path if t not in ordered)

    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(db_path)
    try:
        for table in ordered:
            path = table_to_path[table]
            df = pd.read_csv(path)
            # normalize column names
            df.columns = [re.sub(r"\W+", "_", str(c)).strip("_") for c in df.columns]
            df.to_sql(table, conn, if_exists="replace", index=False)
        # helpful indexes when familiar tables exist
        cur = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
        tables = {r[0] for r in cur.fetchall()}
        if "fact_sales" in tables:
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_sales_month ON fact_sales(month)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_sales_sku ON fact_sales(sku_id)"
            )
        if "fact_marketing" in tables:
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_mkt_month ON fact_marketing(month)"
            )
        conn.commit()
    finally:
        conn.close()

    fk_guesses = guess_fk_links(profiles)
    uncertainties: list[str] = []
    for p in profiles:
        date_cols = [c["name"] for c in p["columns"] if c["date_candidate"]]
        if len(date_cols) > 1:
            uncertainties.append(
                f"{p['table']}: multiple date candidates {date_cols}"
            )
        if not p.get("pk_guess") and p["table"].startswith("dim_"):
            uncertainties.append(f"{p['table']}: no unique PK guess")

    return {
        "tables": profiles,
        "fk_guesses": fk_guesses,
        "uncertainties": uncertainties,
        "table_order": ordered,
    }


def ddl_from_warehouse(db_path: Path) -> str:
    """Compact DDL string for SQL prompts."""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        lines: list[str] = []
        for table in tables:
            cols = conn.execute(f"PRAGMA table_info({table})").fetchall()
            col_names = ", ".join(c[1] for c in cols)
            lines.append(f"{table}({col_names})")
        return "\n".join(lines)
    finally:
        conn.close()


def write_schema_profile(profile: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(profile, indent=2))
