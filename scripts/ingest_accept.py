"""Accept the semantic-layer manifest after human review."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fmcg_agent.semantic.layer import accept_manifest, is_agent_ready  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Accept ingest semantic manifest")
    parser.add_argument("--note", default="", help="Optional review note")
    args = parser.parse_args()
    path = accept_manifest(note=args.note)
    print(f"Accepted: {path}")
    print(f"Agent ready: {is_agent_ready()}")


if __name__ == "__main__":
    main()
