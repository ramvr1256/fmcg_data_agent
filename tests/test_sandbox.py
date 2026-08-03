"""Sandbox security smoke tests."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fmcg_agent.tools.sandbox import run_code, validate_code  # noqa: E402


def test_blocks_open():
    assert validate_code("open('/etc/passwd')")


def test_blocks_os_import():
    assert validate_code("import os\nresult = 1")


def test_allows_pandas_math():
    out = run_code(
        "result = dfs['a']['x'].sum() + 1",
        {"a": [{"x": 1}, {"x": 2}]},
    )
    assert out["error"] is None
    assert out["result"] == 4
