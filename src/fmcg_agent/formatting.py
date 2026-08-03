"""Indian currency and markdown table helpers."""

from __future__ import annotations

from typing import Any, Sequence


def inr(x: float | int | None) -> str:
    """Format INR as ₹ Cr (>=1e7) or ₹ Lakh."""
    if x is None:
        return "—"
    val = float(x)
    sign = "-" if val < 0 else ""
    val = abs(val)
    if val >= 1e7:
        return f"{sign}₹ {val / 1e7:.2f} Cr"
    if val >= 1e5:
        return f"{sign}₹ {val / 1e5:.2f} Lakh"
    return f"{sign}₹ {val:,.0f}"


def pct(x: float | int | None, dp: int = 1) -> str:
    """Format a ratio or percentage point value as percent."""
    if x is None:
        return "—"
    return f"{float(x) * 100:.{dp}f}%" if abs(float(x)) <= 2 else f"{float(x):.{dp}f}%"


def md_table(
    rows: Sequence[dict[str, Any]],
    columns: Sequence[str] | None = None,
    units_map: dict[str, str] | None = None,
) -> str:
    """Build a simple markdown table; append units to headers when provided."""
    if not rows:
        return "_No rows._"
    cols = list(columns) if columns else list(rows[0].keys())
    units_map = units_map or {}
    headers = [f"{c} ({units_map[c]})" if c in units_map else c for c in cols]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(cols)) + " |",
    ]
    for row in rows:
        cells = []
        for c in cols:
            v = row.get(c, "")
            if isinstance(v, float):
                cells.append(f"{v:,.2f}")
            else:
                cells.append(str(v))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)
