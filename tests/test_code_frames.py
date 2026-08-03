"""Tests for code frame preparation."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fmcg_agent.tools.code_frames import prepare_code_frames


def test_prepare_code_frames_plan_indices():
    plan = [
        {"agent": "sql", "task": "a"},
        {"agent": "sql", "task": "b"},
        {"agent": "rag", "task": "c"},
        {"agent": "code", "task": "d", "depends_on": [0, 1]},
    ]
    results = {
        "sql_0": {"rows": [{"month": "2025-04", "net_rev": 1}]},
        "sql_1": {"rows": [{"month": "2025-04", "net_rev": 2}]},
    }
    bundle = prepare_code_frames(results, plan, [0, 1])
    assert "sql_0" in bundle.frames
    assert "sql_1" in bundle.frames
    assert bundle.frames["data_a"] == bundle.frames["sql_0"]
    assert bundle.frames["data_b"] == bundle.frames["sql_1"]
    assert 0 in bundle.plan_index_to_key


def test_prepare_code_frames_all_sql_when_no_deps():
    plan = [{"agent": "sql", "task": "only"}]
    results = {"sql_0": {"rows": [{"x": 1}]}}
    bundle = prepare_code_frames(results, plan, [])
    assert bundle.frames["sql_0"] == [{"x": 1}]
    assert bundle.frames["data"] == [{"x": 1}]
