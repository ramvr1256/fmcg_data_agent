"""Build inbox/novacare_fmcg from the NovaCare generators (FMCG sample dataset)."""

from __future__ import annotations

import shutil
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "inbox" / "novacare_fmcg"

NOVA_TABLES = [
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
    import subprocess
    import sys

    # Clean raw so we only get NovaCare CSVs
    raw = ROOT / "data" / "raw"
    if raw.exists():
        shutil.rmtree(raw)
    raw.mkdir(parents=True)

    docs = ROOT / "data" / "documents"
    if docs.exists():
        shutil.rmtree(docs)
    docs.mkdir(parents=True)

    subprocess.check_call([sys.executable, str(ROOT / "data" / "generate_structured.py")])
    subprocess.check_call([sys.executable, str(ROOT / "data" / "generate_documents.py")])

    if OUT.exists():
        shutil.rmtree(OUT)
    csv_dir = OUT / "csv"
    docs_dir = OUT / "docs"
    csv_dir.mkdir(parents=True)
    docs_dir.mkdir(parents=True)

    for name in NOVA_TABLES:
        src = raw / f"{name}.csv"
        if not src.exists():
            raise FileNotFoundError(src)
        shutil.copy2(src, csv_dir / src.name)

    for p in sorted(docs.glob("*.md")):
        # skip ingest-normalized DOC-* copies if any linger
        if p.name.startswith("DOC-"):
            continue
        shutil.copy2(p, docs_dir / p.name)

    (OUT / "domain.yaml").write_text(
        textwrap.dedent(
            """\
            domain_name: NovaCare Consumer Goods
            timezone: Asia/Kolkata
            fy_start_month: 4
            scope: FMCG commercial analytics for NovaCare brands, regions, channels, sales, marketing, inventory, and related QBR/incident/policy documents
            notes: Sample FMCG inbox dataset for make ingest. Family=fmcg.
            family: fmcg
            """
        ),
        encoding="utf-8",
    )

    print(f"Wrote FMCG dataset → {OUT}")
    print(f"  CSVs: {len(list(csv_dir.glob('*.csv')))}")
    print(f"  Docs: {len(list(docs_dir.glob('*.md')))}")
    print("Ingest with:")
    print("  make ingest DIR=./inbox/novacare_fmcg")
    print("  make ingest-accept && make chat")


if __name__ == "__main__":
    main()
