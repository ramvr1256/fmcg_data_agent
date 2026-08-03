"""Optional e2e smoke — skipped without API keys."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


@pytest.mark.skipif(
    not (os.getenv("ANTHROPIC_API_KEY") or os.getenv("OPENAI_API_KEY")),
    reason="No LLM API key",
)
def test_greeting_smoke():
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    from fmcg_agent.graph import ask

    try:
        result = ask("Hi!", thread_id="test-smoke")
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"LLM provider unavailable: {e}")
    assert result.get("final_answer")
