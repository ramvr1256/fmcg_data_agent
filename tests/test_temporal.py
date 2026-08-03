"""Temporal resolver tests (deterministic, no LLM)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fmcg_agent.temporal import resolve_temporal  # noqa: E402


def test_last_quarter():
    p = resolve_temporal("aquafiz net revnue last quater in south")
    assert p is not None
    assert p["start"] == "2025-04"
    assert p["end"] == "2025-06"


def test_this_quarter():
    p = resolve_temporal("this quarter sales")
    assert p["start"] == "2025-07"
    assert p["end"] == "2025-09"


def test_fy25():
    p = resolve_temporal("FY25 net revenue")
    assert p["start"] == "2024-04"
    assert p["end"] == "2025-03"


def test_last_6_months():
    p = resolve_temporal("GlowVeda last 6 months sales")
    assert p["start"] == "2025-01"
    assert p["end"] == "2025-06"


def test_yoy():
    p = resolve_temporal("revenue yoy")
    assert p["compare_start"] is not None


def test_mom():
    p = resolve_temporal("units mom")
    assert p["label"].startswith("MoM")


def test_next_quarter():
    p = resolve_temporal("forecast next quarter")
    assert p["start"] == "2025-07"


def test_fy26():
    p = resolve_temporal("fy26 pricing")
    assert p["start"] == "2025-04"
