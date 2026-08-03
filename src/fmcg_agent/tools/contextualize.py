"""Contextual Retrieval: situating prefixes before embed/BM25."""

from __future__ import annotations

from typing import Any

from fmcg_agent.config import get_settings
from fmcg_agent.ingest.types import CanonicalDoc, Chunk
from fmcg_agent.llm import chat
from fmcg_agent.prompts import CONTEXTUALIZE_CHUNK_SYSTEM


def breadcrumb_prefix(chunk: Chunk) -> str:
    meta = chunk.metadata
    brands = meta.get("brands_csv") or ""
    period = ""
    if meta.get("period_start") or meta.get("period_end"):
        period = f"{meta.get('period_start', '')}–{meta.get('period_end', '')}"
    parts = [
        meta.get("title") or chunk.doc_id,
        " > ".join(chunk.heading_path) if chunk.heading_path else chunk.heading,
    ]
    extras = []
    if brands:
        extras.append(f"brands={brands}")
    if period.strip("–"):
        extras.append(f"period={period}")
    if meta.get("doc_type"):
        extras.append(f"type={meta['doc_type']}")
    line = " | ".join(p for p in parts if p)
    if extras:
        line += " | " + " | ".join(extras)
    return line


def _doc_context_blob(doc: CanonicalDoc, max_chars: int = 6000) -> str:
    tree = []
    for b in doc.structure[:40]:
        tree.append(" > ".join(b.heading_path))
    header = (
        f"Title: {doc.title}\nDoc ID: {doc.doc_id}\nType: "
        f"{doc.front_matter.get('doc_type', '')}\n"
        f"Brands: {doc.front_matter.get('brands', [])}\n"
        f"Regions: {doc.front_matter.get('regions', [])}\n"
        f"Period: {doc.front_matter.get('period_start', '')}-"
        f"{doc.front_matter.get('period_end', '')}\n"
        f"Section tree:\n- " + "\n- ".join(tree[:30])
    )
    body = doc.raw_text[: max(0, max_chars - len(header))]
    return header + "\n\nDocument excerpt:\n" + body


def contextualize_chunks(
    doc: CanonicalDoc,
    chunks: list[Chunk],
    *,
    thread_id: str = "ingest",
) -> list[Chunk]:
    """Add context_prefix + contextual_text to each chunk."""
    settings = get_settings()
    cfg = settings.get("rag", {}).get("contextualize", {})
    enabled = bool(cfg.get("enabled", True))
    max_prefix = int(cfg.get("max_prefix_tokens", 100))
    fallback = cfg.get("fallback", "breadcrumb")

    if len(chunks) <= 1:
        for ch in chunks:
            prefix = breadcrumb_prefix(ch)
            ch.context_prefix = prefix
            ch.contextual_text = f"{prefix}\n\n{ch.text}"
        return chunks

    if not enabled:
        for ch in chunks:
            prefix = breadcrumb_prefix(ch)
            ch.context_prefix = prefix
            ch.contextual_text = f"{prefix}\n\n{ch.text}"
        return chunks

    doc_blob = _doc_context_blob(doc)
    for ch in chunks:
        prefix = ""
        try:
            prefix = chat(
                [
                    {
                        "role": "system",
                        "content": CONTEXTUALIZE_CHUNK_SYSTEM.format(
                            doc_context=doc_blob,
                            chunk_text=ch.text[:2000],
                            max_tokens=max_prefix,
                        ),
                    },
                    {
                        "role": "user",
                        "content": "Write the situating prefix only.",
                    },
                ],
                tier="router",
                node="ingest_contextualize",
                thread_id=thread_id,
                max_tokens=max_prefix + 40,
            ).strip()
            # keep short
            words = prefix.split()
            if len(words) > max_prefix:
                prefix = " ".join(words[:max_prefix])
        except Exception:
            prefix = ""

        if not prefix and fallback == "breadcrumb":
            prefix = breadcrumb_prefix(ch)
        elif not prefix:
            prefix = breadcrumb_prefix(ch)

        ch.context_prefix = prefix
        ch.contextual_text = f"{prefix}\n\n{ch.text}"
    return chunks
