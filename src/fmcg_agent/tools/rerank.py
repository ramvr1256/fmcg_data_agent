"""Rerank retrieval candidates: local cross-encoder or router LLM."""

from __future__ import annotations

from typing import Any

from fmcg_agent.config import get_settings
from fmcg_agent.llm import chat_json
from fmcg_agent.prompts import RERANK_SYSTEM

_local_model = None
_local_failed = False


def _try_local_rerank(
    query: str, candidates: list[dict[str, Any]], top_k: int
) -> list[dict[str, Any]] | None:
    global _local_model, _local_failed
    if _local_failed:
        return None
    settings = get_settings()
    model_name = (
        settings.get("rag", {}).get("rerank", {}).get("model")
        or "BAAI/bge-reranker-base"
    )
    try:
        if _local_model is None:
            from sentence_transformers import CrossEncoder  # type: ignore

            _local_model = CrossEncoder(model_name)
        pairs = [
            (query, (c.get("chunk") or "")[:2000]) for c in candidates
        ]
        scores = _local_model.predict(pairs)
        ranked = sorted(
            zip(candidates, scores), key=lambda x: float(x[1]), reverse=True
        )
        out = []
        for c, s in ranked[:top_k]:
            item = dict(c)
            item["rerank_score"] = float(s)
            out.append(item)
        return out
    except Exception:
        _local_failed = True
        return None


def _llm_rerank(
    query: str,
    candidates: list[dict[str, Any]],
    top_k: int,
    *,
    thread_id: str = "",
) -> list[dict[str, Any]]:
    listing = "\n".join(
        f"[{i}] {c.get('metadata', {}).get('title', '')} / "
        f"{c.get('metadata', {}).get('heading', '')}: "
        f"{(c.get('chunk') or '')[:350]}"
        for i, c in enumerate(candidates)
    )
    try:
        data = chat_json(
            [
                {
                    "role": "system",
                    "content": RERANK_SYSTEM.format(
                        query=query, chunks=listing, top_k=top_k
                    ),
                },
                {"role": "user", "content": "Rank the chunks."},
            ],
            tier="router",
            node="rag_rerank",
            thread_id=thread_id,
            max_tokens=256,
        )
    except Exception:
        return candidates[:top_k]

    idxs = data.get("ranked_indices") or data.get("relevant_indices") or []
    out: list[dict[str, Any]] = []
    seen: set[int] = set()
    for i in idxs:
        if isinstance(i, int) and 0 <= i < len(candidates) and i not in seen:
            item = dict(candidates[i])
            item["rerank_score"] = float(len(idxs) - len(out))
            out.append(item)
            seen.add(i)
        if len(out) >= top_k:
            break
    if not out:
        return candidates[:top_k]
    return out


def rerank(
    query: str,
    candidates: list[dict[str, Any]],
    *,
    top_k: int | None = None,
    thread_id: str = "",
) -> list[dict[str, Any]]:
    settings = get_settings()
    cfg = settings.get("rag", {}).get("rerank", {})
    if not cfg.get("enabled", True) or not candidates:
        k = top_k or int(settings["rag"]["top_k"])
        return candidates[:k]

    k = top_k or int(settings["rag"]["top_k"])
    fallback = cfg.get("fallback", "router_llm")

    local = _try_local_rerank(query, candidates, k)
    if local is not None:
        return local
    if fallback == "router_llm":
        return _llm_rerank(query, candidates, k, thread_id=thread_id)
    return candidates[:k]
