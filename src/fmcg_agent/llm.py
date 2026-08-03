"""LiteLLM wrapper with model tiering, JSON mode, and telemetry."""

from __future__ import annotations

import json
import re
import time
from typing import Any, Literal

import litellm
from litellm import completion_cost

from fmcg_agent.config import get_settings
from fmcg_agent.progress import step as progress_step
from fmcg_agent.telemetry import log_event

Tier = Literal["router", "worker"]

_JSON_HINT = (
    "\n\nRespond with a single valid JSON object only. "
    "No markdown fences, no commentary."
)


def _model_for(tier: Tier) -> str:
    settings = get_settings()
    return settings["models"][tier]


def _with_json_hint(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    msgs = [dict(m) for m in messages]
    if not msgs:
        return [{"role": "system", "content": _JSON_HINT.strip()}]
    if msgs[0].get("role") == "system":
        msgs[0]["content"] = (msgs[0].get("content") or "") + _JSON_HINT
    else:
        msgs.insert(0, {"role": "system", "content": _JSON_HINT.strip()})
    return msgs


def _parse_json_content(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    if not text:
        raise json.JSONDecodeError("Empty model response", text, 0)
    if text.startswith("```"):
        lines = text.splitlines()
        lines = [ln for ln in lines if not ln.strip().startswith("```")]
        text = "\n".join(lines).strip()
        if text.lower().startswith("json"):
            text = text[4:].strip()
    try:
        out = json.loads(text)
        if isinstance(out, dict):
            return out
        return {"value": out}
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise
        repaired = match.group(0)
        # common truncate: drop trailing incomplete key/value
        try:
            return json.loads(repaired)
        except json.JSONDecodeError:
            # try closing open braces/brackets/quotes lightly
            fixed = repaired
            if fixed.count('"') % 2 == 1:
                fixed += '"'
            fixed += "}" * max(0, fixed.count("{") - fixed.count("}"))
            fixed += "]" * max(0, fixed.count("[") - fixed.count("]"))
            return json.loads(fixed)


def chat(
    messages: list[dict[str, str]],
    *,
    tier: Tier = "router",
    json_mode: bool = False,
    temperature: float = 0.0,
    node: str = "unknown",
    thread_id: str = "",
    max_tokens: int = 2048,
) -> str:
    """Call the configured model and return assistant text."""
    model = _model_for(tier)
    msgs = _with_json_hint(messages) if json_mode else messages
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": msgs,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    # gpt-oss on Cerebras sometimes returns empty/truncated with response_format
    use_rf = json_mode and not str(model).startswith("cerebras/gpt-oss")
    if use_rf:
        kwargs["response_format"] = {"type": "json_object"}

    progress_step(
        "llm",
        f"Calling {tier} model ({model}) for {node}",
        model=model,
        node=node,
        tier=tier,
    )

    t0 = time.perf_counter()
    try:
        resp = litellm.completion(**kwargs)
    except Exception:
        if json_mode and "response_format" in kwargs:
            kwargs.pop("response_format", None)
            resp = litellm.completion(**kwargs)
        else:
            raise
    latency_ms = int((time.perf_counter() - t0) * 1000)

    choice = resp.choices[0].message
    content = choice.content or ""
    usage = getattr(resp, "usage", None) or {}
    tokens_in = getattr(usage, "prompt_tokens", 0) or 0
    tokens_out = getattr(usage, "completion_tokens", 0) or 0

    cost = 0.0
    try:
        cost = float(completion_cost(completion_response=resp) or 0.0)
    except Exception:
        cost = 0.0

    log_event(
        {
            "thread_id": thread_id,
            "node": node,
            "model": model,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "latency_ms": latency_ms,
            "cost_usd": cost,
            "attempt": 1,
        }
    )
    progress_step(
        "llm_done",
        f"{node} done in {latency_ms}ms",
        latency_ms=latency_ms,
        node=node,
    )
    return content


def chat_json(
    messages: list[dict[str, str]],
    *,
    tier: Tier = "router",
    node: str = "unknown",
    thread_id: str = "",
    max_tokens: int = 2048,
) -> dict[str, Any]:
    """Call chat() in JSON mode and parse; one repair retry on bad JSON."""
    text = chat(
        messages,
        tier=tier,
        json_mode=True,
        node=node,
        thread_id=thread_id,
        max_tokens=max_tokens,
    )
    try:
        return _parse_json_content(text)
    except (json.JSONDecodeError, ValueError) as first_err:
        progress_step("llm_repair", f"Repairing bad JSON from {node}: {first_err}")
        repair_messages = [
            {
                "role": "system",
                "content": (
                    "Fix the following into a single valid JSON object. "
                    "Output JSON only, no markdown."
                ),
            },
            {
                "role": "user",
                "content": f"Broken output:\n{text[:4000]}",
            },
        ]
        fixed = chat(
            repair_messages,
            tier=tier,
            json_mode=True,
            node=f"{node}_json_repair",
            thread_id=thread_id,
            max_tokens=max_tokens,
        )
        return _parse_json_content(fixed)
