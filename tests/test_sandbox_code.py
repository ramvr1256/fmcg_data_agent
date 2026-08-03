"""Sandbox result-binding helpers."""

from __future__ import annotations

from fmcg_agent.tools.sandbox import assigns_result, run_code, strip_code_fences


def test_strip_fences():
    raw = "```python\nresult = 1\n```"
    assert strip_code_fences(raw) == "result = 1"
    assert assigns_result("result = {'a': 1}")


def test_run_code_alias_out():
    out = run_code("out = {'ok': True}", {"sql_0": [{"x": 1}]})
    assert out["error"] is None
    assert out["result"] == {"ok": True}


def test_run_code_top_level_sql_alias():
    """LLM often emits sql_0.copy() — must work without NameError."""
    code = (
        "df = sql_0.copy()\n"
        "result = {'rows': len(df), 'sum': float(df['x'].sum())}"
    )
    out = run_code(code, {"sql_0": [{"x": 1}, {"x": 2}]})
    assert out["error"] is None
    assert out["result"] == {"rows": 2, "sum": 3.0}


def test_run_code_data_b_alias():
    payload = {
        "sql_0": [{"brand": "A", "rev": 10}],
        "sql_2": [{"brand": "B", "rev": 20}],
        "data_a": [{"brand": "A", "rev": 10}],
        "data_b": [{"brand": "B", "rev": 20}],
    }
    code = "result = {'a': len(data_a), 'b': len(data_b)}"
    out = run_code(code, payload)
    assert out["error"] is None
    assert out["result"] == {"a": 1, "b": 1}
