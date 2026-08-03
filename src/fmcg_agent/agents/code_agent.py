"""Code sub-agent: generate Python, run in sandbox."""

from __future__ import annotations

from typing import Any

from fmcg_agent.config import get_settings
from fmcg_agent.llm import chat_json
from fmcg_agent.prompts import CODE_FIX_SYSTEM, CODE_SYSTEM
from fmcg_agent.tools.code_frames import CodeFrameBundle
from fmcg_agent.tools.sandbox import run_code, strip_code_fences


def _bundle_from_dict(frames: dict[str, list[dict[str, Any]]]) -> CodeFrameBundle:
    lines = []
    for key, rows in sorted(frames.items()):
        if not rows:
            lines.append(f"- {key}: empty")
        else:
            cols = list(rows[0].keys())
            lines.append(f"- {key}: columns={cols} n_rows={len(rows)}")
    return CodeFrameBundle(
        frames=frames,
        plan_index_to_key={},
        keys=tuple(sorted(frames.keys())),
        schema_preview="\n".join(lines),
        access_hint="Use dfs['key'] or top-level alias with the same name.",
    )


def run_code_agent(
    task: str,
    frames: CodeFrameBundle | dict[str, list[dict[str, Any]]],
    *,
    thread_id: str = "",
) -> dict[str, Any]:
    """Generate and execute analytics code against prepared SQL frames."""
    if isinstance(frames, dict):
        bundle = _bundle_from_dict(frames)
    else:
        bundle = frames

    retries = int(get_settings()["retries"]["code_self_correct"])
    schema = f"{bundle.schema_preview}\n\n{bundle.access_hint}"
    data = chat_json(
        [
            {
                "role": "system",
                "content": CODE_SYSTEM.format(
                    task=task,
                    df_keys=list(bundle.keys),
                    df_schema=schema,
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
    result = run_code(code, bundle.frames)
    attempt = 0
    while result.get("error") and attempt < retries:
        attempt += 1
        fixed = chat_json(
            [
                {
                    "role": "system",
                    "content": CODE_FIX_SYSTEM.format(
                        error=result["error"],
                        code=code,
                        task=task,
                        df_schema=schema,
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        "Fix the code. You MUST assign the final answer to `result`. "
                        "Use dfs['key'] or top-level aliases from the schema (sql_0, data_a, …). "
                        'Return JSON {"code": "..."}.'
                    ),
                },
            ],
            tier="worker",
            node="code_agent_fix",
            thread_id=thread_id,
            max_tokens=4096,
        )
        code = strip_code_fences((fixed.get("code") or code).strip())
        result = run_code(code, bundle.frames)

    return {
        "result": result.get("result"),
        "code": code,
        "evidence": "[SQL]+[code]" if result.get("result") is not None else None,
        "error": result.get("error"),
        "citations": [],
        "frame_keys": list(bundle.keys),
    }
