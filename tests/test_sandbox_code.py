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


def test_run_code_requires_something():
    out = run_code("x = 1", {"sql_0": [{"x": 1}]})
    # last non-private local becomes result
    assert out["error"] is None
    assert out["result"] == 1
