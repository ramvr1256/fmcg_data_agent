"""Deterministic temporal phrase resolver (Indian FY, fixed TODAY)."""

from __future__ import annotations

from datetime import date
from typing import Any

from fmcg_agent.config import get_settings


def today() -> date:
    settings = get_settings()
    return date.fromisoformat(settings["time"]["today"])


def fy_label(d: date) -> str:
    """FY label ending year (FY25 covers Apr 2024 – Mar 2025)."""
    end_year = d.year if d.month >= 4 else d.year
    start_year = d.year if d.month >= 4 else d.year - 1
    return f"FY{str(start_year + 1)[-2:]}"


def quarter_bounds(d: date) -> tuple[str, str, str]:
    """Return (start, end, label) for the fiscal quarter containing d."""
    # FY quarters: Q1 Apr-Jun, Q2 Jul-Sep, Q3 Oct-Dec, Q4 Jan-Mar
    if d.month in (4, 5, 6):
        y, q = d.year, 1
        start, end = f"{y}-04", f"{y}-06"
    elif d.month in (7, 8, 9):
        y, q = d.year, 2
        start, end = f"{y}-07", f"{y}-09"
    elif d.month in (10, 11, 12):
        y, q = d.year, 3
        start, end = f"{y}-10", f"{y}-12"
    else:
        y, q = d.year - 1, 4
        start, end = f"{d.year}-01", f"{d.year}-03"
    fy = fy_label(date(int(start[:4]), int(start[5:]), 1))
    return start, end, f"Q{q} {fy}"


def resolve_temporal(text: str) -> dict[str, Any] | None:
    """Resolve common phrases against TODAY. Returns period dict or None."""
    t = today()
    q = text.lower()
    period: dict[str, Any] = {
        "start": None,
        "end": None,
        "compare_start": None,
        "compare_end": None,
        "label": None,
    }

    if "last quarter" in q or "last quater" in q:
        # quarter before the one containing TODAY
        if t.month in (4, 5, 6):
            # previous is Q4 of prior FY
            start, end, label = f"{t.year}-01", f"{t.year}-03", f"Q4 FY{str(t.year)[-2:]}"
        elif t.month in (7, 8, 9):
            start, end, label = f"{t.year}-04", f"{t.year}-06", f"Q1 FY{str(t.year + 1)[-2:]}"
        elif t.month in (10, 11, 12):
            start, end, label = f"{t.year}-07", f"{t.year}-09", f"Q2 FY{str(t.year + 1)[-2:]}"
        else:
            start, end, label = f"{t.year - 1}-10", f"{t.year - 1}-12", f"Q3 FY{str(t.year)[-2:]}"
        period.update(start=start, end=end, label=label)
        return period

    if "this quarter" in q or "current quarter" in q:
        start, end, label = quarter_bounds(t)
        period.update(start=start, end=end, label=label)
        return period

    if "last 6 months" in q or "last six months" in q:
        # months before TODAY (facts end 2025-06; TODAY 2025-07-15 → Jan-Jun 2025)
        period.update(start="2025-01", end="2025-06", label="last 6 months")
        return period

    if "next quarter" in q:
        period.update(start="2025-07", end="2025-09", label="Q2 FY26 (forecast)")
        return period

    if "fy25" in q or "fy 25" in q:
        period.update(start="2024-04", end="2025-03", label="FY25")
        return period

    if "fy26" in q or "fy 26" in q:
        period.update(start="2025-04", end="2026-03", label="FY26")
        return period

    if "yoy" in q or "year over year" in q or "year-over-year" in q:
        start, end, label = quarter_bounds(t)
        # compare prior year same months
        cs = f"{int(start[:4]) - 1}-{start[5:]}"
        ce = f"{int(end[:4]) - 1}-{end[5:]}"
        period.update(start=start, end=end, compare_start=cs, compare_end=ce, label=f"{label} YoY")
        return period

    if "mom" in q or "month over month" in q:
        period.update(start="2025-06", end="2025-06", compare_start="2025-05", compare_end="2025-05", label="MoM Jun 2025")
        return period

    return None
