"""RAG sub-agent: hybrid retrieve → rerank → grade → optional rewrite."""

from __future__ import annotations

from typing import Any

from fmcg_agent.config import get_settings
from fmcg_agent.domain import get_domain
from fmcg_agent.llm import chat_json
from fmcg_agent.prompts import RAG_GRADE_SYSTEM, RAG_REWRITE_SYSTEM
from fmcg_agent.tools.vectorstore import retrieve


def run_rag_agent(
    task: str,
    entities: dict[str, Any],
    filters: dict[str, Any] | None = None,
    *,
    thread_id: str = "",
) -> dict[str, Any]:
    settings = get_settings()
    min_rel = int(settings["rag"]["min_relevant"])
    rewrite_once = bool(settings["rag"].get("rewrite_once", True))
    filters = dict(filters or {})

    if entities.get("brands") and "brands" not in filters:
        filters["brands"] = entities["brands"]
    if entities.get("regions") and "regions" not in filters:
        filters["regions"] = entities["regions"]
    if entities.get("brands") and len(entities["brands"]) == 1:
        filters.setdefault("primary_brand", entities["brands"][0])

    query = task
    chunks = retrieve(query, filters=filters, thread_id=thread_id)
    relevant = _grade(query, chunks, thread_id=thread_id)

    if len(relevant) < min_rel and rewrite_once:
        rewritten = chat_json(
            [
                {
                    "role": "system",
                    "content": RAG_REWRITE_SYSTEM.format(
                        query=query,
                        entities=entities,
                        **get_domain().prompt_vars(),
                    ),
                },
                {"role": "user", "content": "Rewrite."},
            ],
            tier="router",
            node="rag_rewrite",
            thread_id=thread_id,
        )
        query = rewritten.get("query") or query
        chunks = retrieve(query, filters=filters, thread_id=thread_id)
        relevant = _grade(query, chunks, thread_id=thread_id)

    citations = []
    evidence_parts = []
    for ch in relevant:
        meta = ch["metadata"]
        page = meta.get("page_start")
        heading = meta.get("heading") or ""
        if page not in (None, "", 0, "0"):
            cite = f"[D:{meta.get('doc_id')} §{heading} p.{page}]"
        else:
            cite = f"[D:{meta.get('doc_id')} §{heading}]"
        citations.append(
            {
                "doc_id": meta.get("doc_id"),
                "title": meta.get("title"),
                "heading": heading,
                "page": page,
            }
        )
        evidence_parts.append(
            f"<document cite=\"{cite}\" title=\"{meta.get('title')}\">\n"
            f"{ch['chunk']}\n</document>"
        )

    if not relevant:
        return {
            "result": "No relevant documents found after rewrite.",
            "evidence": None,
            "citations": [],
            "error": None,
        }
    return {
        "result": "\n\n".join(evidence_parts),
        "evidence": "; ".join(
            f"[D:{c['doc_id']} §{c['heading']}]" for c in citations
        ),
        "citations": citations,
        "error": None,
    }


def _grade(
    query: str, chunks: list[dict[str, Any]], *, thread_id: str
) -> list[dict[str, Any]]:
    if not chunks:
        return []
    listing = "\n".join(
        f"[{i}] {c['metadata'].get('title')} / {c['metadata'].get('heading')}: "
        f"{c['chunk'][:400]}"
        for i, c in enumerate(chunks)
    )
    data = chat_json(
        [
            {
                "role": "system",
                "content": RAG_GRADE_SYSTEM.format(query=query, chunks=listing),
            },
            {"role": "user", "content": "Grade relevance."},
        ],
        tier="router",
        node="rag_grade",
        thread_id=thread_id,
    )
    idxs = data.get("relevant_indices") or []
    out = []
    for i in idxs:
        if isinstance(i, int) and 0 <= i < len(chunks):
            out.append(chunks[i])
    return out
