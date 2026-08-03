"""Restricted Python exec for the code agent."""

from __future__ import annotations

import ast
import json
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
        if isinstance(node, ast.Name) and node.id in {
            "open",
            "exec",
            "eval",
            "compile",
            "__import__",
        }:
            return f"Builtin not allowed: {node.id}"
    return None


def run_code(code: str, dfs_payload: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """Run code in a subprocess; user code must assign `result`."""
    err = validate_code(code)
    if err:
        return {"error": err, "result": None, "code": code}

    timeout = int(get_settings()["limits"]["sandbox_timeout_s"])
    with tempfile.TemporaryDirectory() as td:
        data_path = Path(td) / "dfs.json"
        data_path.write_text(json.dumps(dfs_payload))
        job = Path(td) / "job.py"
        job.write_text(
            "import json, math, statistics\n"
            "import pandas as pd\n"
            "import numpy as np\n"
            f"with open({str(data_path)!r}) as _f:\n"
            "    _raw = json.load(_f)\n"
            "dfs = {k: pd.DataFrame(v) for k, v in _raw.items()}\n"
            f"{code}\n"
            "out = result\n"
            "if hasattr(out, 'to_dict'):\n"
            "    out = out.to_dict(orient='records')\n"
            "elif hasattr(out, 'item'):\n"
            "    out = out.item()\n"
            "elif isinstance(out, (np.integer,)):\n"
            "    out = int(out)\n"
            "elif isinstance(out, (np.floating,)):\n"
            "    out = float(out)\n"
            "print('@@RESULT@@' + json.dumps(out, default=str))\n"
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
        return {
            "error": (proc.stderr or proc.stdout or "Non-zero exit").strip(),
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
    return {"error": "Code did not set `result`", "result": None, "code": code}
