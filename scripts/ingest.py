"""CLI: make ingest DIR=./inbox"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fmcg_agent.config import ROOT  # noqa: E402
from fmcg_agent.ingest.discover import list_dataset_dirs  # noqa: E402
from fmcg_agent.ingest.pipeline import run_ingest  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ingest inbox folder → warehouse + docs + semantic layer + index"
    )
    parser.add_argument(
        "--dir",
        default=None,
        help="Dataset directory (e.g. ./inbox/novacare_fmcg). Default: sole inbox/* dataset or ./data",
    )
    parser.add_argument(
        "--skip-llm",
        action="store_true",
        help="Phase A only + rule-based semantic (no contextualize LLM)",
    )
    parser.add_argument(
        "--auto-accept",
        action="store_true",
        help="Mark manifest accepted so chat is ready immediately",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Ignore incremental content hashes",
    )
    parser.add_argument(
        "--warehouse-url",
        default=None,
        help=(
            "SQLAlchemy warehouse URL (overrides WAREHOUSE_URL). "
            "e.g. mssql+pyodbc://user:pass@host/db?driver=ODBC+Driver+18+for+SQL+Server"
        ),
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List available inbox/<dataset>/ folders and exit",
    )
    args = parser.parse_args()

    datasets = list_dataset_dirs(ROOT / "inbox")
    if args.list:
        if not datasets:
            print("No datasets found under inbox/ (need csv/docs inside a subfolder).")
        for d in datasets:
            print(d)
        return

    target = Path(args.dir).resolve() if args.dir else None
    if target is None and len(datasets) > 1:
        print("Multiple datasets in inbox/ — pick one explicitly:\n")
        for d in datasets:
            print(f"  make ingest DIR={d.relative_to(ROOT)}")
        print("\nOr: python scripts/ingest.py --list")
        sys.exit(2)
    if target is not None and target.resolve() == (ROOT / "inbox").resolve() and len(datasets) > 1:
        print("Refusing to ingest ./inbox with multiple datasets (would mix them).")
        print("Use DIR=./inbox/<dataset_name> instead:")
        for d in datasets:
            print(f"  make ingest DIR={d.relative_to(ROOT)}")
        sys.exit(2)

    summary = run_ingest(
        args.dir,
        skip_llm=args.skip_llm,
        auto_accept=args.auto_accept,
        force=args.force,
        warehouse_url=args.warehouse_url,
    )
    print(json.dumps(summary, indent=2))
    print(f"\nReport: {summary.get('report')}")
    if summary.get("status") == "pending":
        print("Review data/semantic/manifest.yaml then run: make ingest-accept")


if __name__ == "__main__":
    main()
