"""Restricted Python exec for the code agent."""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from fmcg_agent.config import get_settings

ALLOWED_IMPORTS = {"pandas", "numpy", "math", "statistics", "json"}


def validate_code(code: str) -> str | None:
    """Static checks before execution."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return f"SyntaxError: {e}"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] not in ALLOWED_IMPORTS:
                    return f"Import not allowed: {a.name}"
        if isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if root and root not in ALLOWED_IMPORTS:
                return f"Import not allowed: {root}"
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            continue
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            if node.id in {
                "open",
                "exec",
                "eval",
                "compile",
                "__import__",
            }:
                return f"Builtin not allowed: {node.id}"
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in {"open", "exec", "eval", "compile", "__import__"}:
                return f"Builtin not allowed: {node.func.id}"
    return None


def strip_code_fences(code: str) -> str:
    text = (code or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
        if text.lower().startswith("python"):
            text = text[6:].lstrip()
    return text


def assigns_result(code: str) -> bool:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "result":
                    return True
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id == "result":
                return True
    return False


def _dfs_bootstrap() -> str:
    """Load JSON payload into dfs and expose each key as a top-level alias."""
    return (
        "with open(_data_path) as _f:\n"
        "    _raw = json.load(_f)\n"
        "dfs = {k: pd.DataFrame(v) for k, v in _raw.items()}\n"
        "# Top-level aliases (sql_0, data_a, …) — same objects as dfs['key']\n"
        "for __alias in list(dfs.keys()):\n"
        "    if __alias.isidentifier():\n"
        "        globals()[__alias] = dfs[__alias]\n"
    )


def run_code(code: str, dfs_payload: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """Run code in a subprocess; user code must assign `result` (aliases tolerated)."""
    code = strip_code_fences(code)
    err = validate_code(code)
    if err:
        return {"error": err, "result": None, "code": code}

    timeout = int(get_settings()["limits"]["sandbox_timeout_s"])
    with tempfile.TemporaryDirectory() as td:
        data_path = Path(td) / "dfs.json"
        data_path.write_text(json.dumps(dfs_payload))
        job = Path(td) / "job.py"
        # After user code: resolve `result` from common aliases if missing.
        trailer = """
_aliases = ('result', 'out', 'answer', 'output', 'final', 'df_result', 'summary')
if 'result' not in locals():
    for _a in _aliases[1:]:
        if _a in locals():
            result = locals()[_a]
            break
    else:
        # last DataFrame / last non-private local as last resort
        _cands = [v for k, v in list(locals().items())
                  if not k.startswith('_') and k not in ('pd', 'np', 'json', 'math', 'statistics', 'dfs')]
        _dfs = [v for v in _cands if hasattr(v, 'to_dict')]
        if _dfs:
            result = _dfs[-1]
        elif _cands:
            result = _cands[-1]
        else:
            raise NameError(
                "Code must assign the final answer to variable `result` "
                "(a dict/list/DataFrame/scalar). Example: result = {...}"
            )
out = result
if hasattr(out, 'to_dict'):
    try:
        out = out.to_dict(orient='records')
    except TypeError:
        out = out.to_dict()
elif hasattr(out, 'tolist') and not isinstance(out, (str, bytes)):
    try:
        out = out.tolist()
    except Exception:
        pass
elif hasattr(out, 'item'):
    try:
        out = out.item()
    except Exception:
        pass
elif isinstance(out, (np.integer,)):
    out = int(out)
elif isinstance(out, (np.floating,)):
    out = float(out)
print('@@RESULT@@' + json.dumps(out, default=str))
"""
        job.write_text(
            "import json, math, statistics\n"
            "import pandas as pd\n"
            "import numpy as np\n"
            f"_data_path = {str(data_path)!r}\n"
            f"{_dfs_bootstrap()}"
            f"{code}\n"
            f"{trailer}\n"
        )
        try:
            proc = subprocess.run(
                [sys.executable, str(job)],
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=td,
            )
        except subprocess.TimeoutExpired:
            return {"error": f"Timed out after {timeout}s", "result": None, "code": code}

    if proc.returncode != 0:
        err_text = (proc.stderr or proc.stdout or "Non-zero exit").strip()
        # Keep the useful tail
        if len(err_text) > 2000:
            err_text = err_text[-2000:]
        return {
            "error": err_text,
            "result": None,
            "code": code,
        }
    for line in proc.stdout.splitlines():
        if line.startswith("@@RESULT@@"):
            return {
                "error": None,
                "result": json.loads(line[len("@@RESULT@@") :]),
                "code": code,
            }
    return {"error": "Code did not print @@RESULT@@", "result": None, "code": code}
