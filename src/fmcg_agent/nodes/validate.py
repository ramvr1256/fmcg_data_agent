"""Answer validation rubric."""

from __future__ import annotations

from typing import Any

from fmcg_agent.llm import chat_json
from fmcg_agent.prompts import VALIDATE_SYSTEM


def validate(state: dict[str, Any]) -> dict[str, Any]:
    data = chat_json(
        [
            {"role": "system", "content": VALIDATE_SYSTEM},
            {
                "role": "user",
                "content": (
                    f"Question: {state.get('normalized_query')}\n"
                    f"Draft answer:\n{state.get('final_answer')}\n"
                    f"Sub-results keys: {list((state.get('sub_results') or {}).keys())}\n"
                    f"Sub-result errors: "
                    f"{ {k: v.get('error') for k, v in (state.get('sub_results') or {}).items()} }"
                ),
            },
        ],
        tier="router",
        node="validate",
        thread_id=str(state.get("thread_id") or ""),
    )
    verdict = data.get("verdict") or "pass"
    if verdict not in {"pass", "fail"}:
        verdict = "pass"
    return {
        "validation": {
            "verdict": verdict,
            "grounded": bool(data.get("grounded", True)),
            "complete": bool(data.get("complete", True)),
            "format_ok": bool(data.get("format_ok", True)),
            "feedback": data.get("feedback") or "",
        }
    }
