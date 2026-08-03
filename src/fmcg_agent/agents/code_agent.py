"""Code sub-agent: generate Python, run in sandbox."""

from __future__ import annotations

from typing import Any

from fmcg_agent.config import get_settings
from fmcg_agent.llm import chat_json
from fmcg_agent.prompts import CODE_FIX_SYSTEM, CODE_SYSTEM
from fmcg_agent.tools.sandbox import run_code, strip_code_fences


def _schema_preview(dfs: dict[str, list[dict[str, Any]]]) -> str:
    parts: list[str] = []
    for key, rows in dfs.items():
        if not rows:
            parts.append(f"- {key}: empty")
            continue
        cols = list(rows[0].keys())
        sample = rows[0]
        preview = {c: sample.get(c) for c in cols[:8]}
        parts.append(
            f"- {key}: columns={cols} n_rows={len(rows)} sample_row={preview}"
        )
    return "\n".join(parts) if parts else "(no dataframes)"


def run_code_agent(
    task: str,
    dfs: dict[str, list[dict[str, Any]]],
    *,
    thread_id: str = "",
) -> dict[str, Any]:
    retries = int(get_settings()["retries"]["code_self_correct"])
    keys = list(dfs.keys())
    schema = _schema_preview(dfs)
    data = chat_json(
        [
            {
                "role": "system",
                "content": CODE_SYSTEM.format(
                    task=task, df_keys=keys, df_schema=schema
                ),
            },
            {"role": "user", "content": task},
        ],
        tier="worker",
        node="code_agent",
        thread_id=thread_id,
        max_tokens=4096,
    )
    code = strip_code_fences((data.get("code") or "").strip())
    result = run_code(code, dfs)
    attempt = 0
    while result.get("error") and attempt < retries:
        attempt += 1
        fixed = chat_json(
            [
                {
                    "role": "system",
                    "content": CODE_FIX_SYSTEM.format(
                        error=result["error"], code=code, task=task, df_schema=schema
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        "Fix the code. You MUST assign the final answer to `result`. "
                        "Do not use print-only. Return JSON {\"code\": \"...\"}."
                    ),
                },
            ],
            tier="worker",
            node="code_agent_fix",
            thread_id=thread_id,
            max_tokens=4096,
        )
        code = strip_code_fences((fixed.get("code") or code).strip())
        result = run_code(code, dfs)

    return {
        "result": result.get("result"),
        "code": code,
        "evidence": "[SQL]+[code]" if result.get("result") is not None else None,
        "error": result.get("error"),
        "citations": [],
    }
