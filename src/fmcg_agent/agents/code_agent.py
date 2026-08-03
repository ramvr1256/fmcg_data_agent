"""Code sub-agent: generate Python, run in sandbox."""

from __future__ import annotations

from typing import Any

from fmcg_agent.config import get_settings
from fmcg_agent.llm import chat_json
from fmcg_agent.prompts import CODE_FIX_SYSTEM, CODE_SYSTEM
from fmcg_agent.tools.sandbox import run_code


def run_code_agent(
    task: str,
    dfs: dict[str, list[dict[str, Any]]],
    *,
    thread_id: str = "",
) -> dict[str, Any]:
    retries = int(get_settings()["retries"]["code_self_correct"])
    keys = list(dfs.keys())
    data = chat_json(
        [
            {
                "role": "system",
                "content": CODE_SYSTEM.format(task=task, df_keys=keys),
            },
            {"role": "user", "content": task},
        ],
        tier="worker",
        node="code_agent",
        thread_id=thread_id,
    )
    code = (data.get("code") or "").strip()
    result = run_code(code, dfs)
    if result.get("error") and retries > 0:
        fixed = chat_json(
            [
                {
                    "role": "system",
                    "content": CODE_FIX_SYSTEM.format(
                        error=result["error"], code=code, task=task
                    ),
                },
                {"role": "user", "content": "Fix the code."},
            ],
            tier="worker",
            node="code_agent_fix",
            thread_id=thread_id,
        )
        code = (fixed.get("code") or code).strip()
        result = run_code(code, dfs)

    return {
        "result": result.get("result"),
        "code": code,
        "evidence": "[SQL]+[code]" if result.get("result") is not None else None,
        "error": result.get("error"),
        "citations": [],
    }
