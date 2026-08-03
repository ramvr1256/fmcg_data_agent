"""CLI: make ingest DIR=./inbox"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fmcg_agent.ingest.pipeline import run_ingest  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ingest inbox folder → warehouse + docs + semantic layer + index"
    )
    parser.add_argument(
        "--dir",
        default=None,
        help="Inbox directory (default: ./inbox if non-empty, else ./data)",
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
    args = parser.parse_args()
    summary = run_ingest(
        args.dir,
        skip_llm=args.skip_llm,
        auto_accept=args.auto_accept,
        force=args.force,
    )
    print(json.dumps(summary, indent=2))
    print(f"\nReport: {summary.get('report')}")
    if summary.get("status") == "pending":
        print("Review data/semantic/manifest.yaml then run: make ingest-accept")


if __name__ == "__main__":
    main()
