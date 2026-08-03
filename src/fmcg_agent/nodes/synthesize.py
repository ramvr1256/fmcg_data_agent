"""Synthesize final answer from sub-agent results."""

from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import AIMessage

from fmcg_agent.domain import get_domain
from fmcg_agent.formatting import inr, md_table
from fmcg_agent.llm import chat
from fmcg_agent.prompts import SYNTHESIZE_SYSTEM


def _preformat_sub_results(sub_results: dict[str, Any]) -> str:
    parts = []
    for key, val in (sub_results or {}).items():
        parts.append(f"### {key}")
        if not val:
            continue
        if val.get("error"):
            parts.append(f"ERROR: {val['error']}")
        if val.get("rows"):
            rows = val["rows"][:30]
            # format money-ish columns
            pretty = []
            for r in rows:
                pr = {}
                for k, v in r.items():
                    if isinstance(v, (int, float)) and "inr" in k.lower():
                        pr[k] = inr(v)
                    else:
                        pr[k] = v
                pretty.append(pr)
            parts.append(md_table(pretty))
            parts.append(f"evidence: {val.get('evidence')}")
        elif val.get("result") is not None:
            r = val["result"]
            parts.append(r if isinstance(r, str) else json.dumps(r, default=str)[:4000])
            if val.get("evidence"):
                parts.append(f"evidence: {val['evidence']}")
        if val.get("citations"):
            parts.append(f"citations: {val['citations']}")
    return "\n".join(parts)


def synthesize(state: dict[str, Any]) -> dict[str, Any]:
    language = state.get("user_language") or "en"
    body = chat(
        [
            {
                "role": "system",
                "content": SYNTHESIZE_SYSTEM.format(
                    language=language, **get_domain().prompt_vars()
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Question: {state.get('normalized_query')}\n"
                    f"Assumptions: {state.get('assumptions')}\n"
                    f"Sub-results:\n{_preformat_sub_results(state.get('sub_results') or {})}"
                ),
            },
        ],
        tier="worker",
        node="synthesize",
        thread_id=str(state.get("thread_id") or ""),
        max_tokens=3000,
    )
    return {"final_answer": body}


def metadata_answer(state: dict[str, Any]) -> dict[str, Any]:
    from fmcg_agent.agents.metadata_agent import run_metadata_agent

    out = run_metadata_agent(state.get("normalized_query") or "")
    text = out["result"]
    return {
        "sub_results": {"metadata": out},
        "final_answer": text,
        "messages": [AIMessage(content=text)],
    }
