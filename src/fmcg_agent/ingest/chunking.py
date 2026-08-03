"""Structure-first, size-second chunking for canonical docs."""

from __future__ import annotations

from typing import Any

from fmcg_agent.config import get_settings
from fmcg_agent.ingest.types import CanonicalDoc, Chunk


def _approx_tokens(text: str) -> int:
    # ~0.75 words/token → tokens ≈ words / 0.75 ≈ words * 1.3; use words as proxy
    return max(1, len(text.split()))


def _window_words(words: list[str], max_tokens: int, overlap: int) -> list[str]:
    if len(words) <= max_tokens:
        return [" ".join(words)]
    out: list[str] = []
    start = 0
    stride = max(1, max_tokens - overlap)
    while start < len(words):
        out.append(" ".join(words[start : start + max_tokens]))
        start += stride
        if start >= len(words):
            break
    return out


def chunk_document(doc: CanonicalDoc) -> list[Chunk]:
    settings = get_settings()
    cfg = settings.get("ingest", {}).get("chunk", {})
    max_tokens = int(cfg.get("max_tokens", 800))
    overlap = int(cfg.get("overlap_tokens", 64))
    target = int(cfg.get("target_tokens", 512))
    # use target as preferred window when splitting
    window = min(max_tokens, target)

    fm = doc.front_matter or {}
    brands = fm.get("brands") or []
    regions = fm.get("regions") or []
    tags = fm.get("tags") or []
    if isinstance(brands, str):
        brands = [brands]
    if isinstance(regions, str):
        regions = [regions]
    if isinstance(tags, str):
        tags = [tags]

    base_meta: dict[str, Any] = {
        "doc_id": doc.doc_id,
        "title": doc.title,
        "source_path": doc.source_path,
        "source_type": doc.source_type,
        "doc_type": str(fm.get("doc_type", "document")),
        "published": str(fm.get("published", "")),
        "period_start": str(fm.get("period_start", "")),
        "period_end": str(fm.get("period_end", "")),
        "primary_brand": brands[0] if brands else "",
        "brands_csv": ",".join(brands),
        "regions_csv": ",".join(regions),
        "tags_csv": ",".join(tags),
    }

    chunks: list[Chunk] = []
    for block in doc.structure:
        heading = block.heading_path[-1] if block.heading_path else "Body"
        # skip tiny TOC-ish
        if heading.lower() in {"table of contents", "toc", "contents"} and _approx_tokens(
            block.text
        ) < 40:
            continue
        breadcrumb = " > ".join([doc.title, *block.heading_path])
        paragraphs = [p.strip() for p in re_split_paragraphs(block.text) if p.strip()]
        if not paragraphs:
            continue

        # merge paragraphs into windows
        buf: list[str] = []
        buf_tokens = 0
        part = 0

        def emit(text: str) -> None:
            nonlocal part
            prefixed = f"[{breadcrumb}]\n\n{text}"
            meta = {
                **base_meta,
                "heading": heading if part == 0 else f"{heading} ({part + 1})",
                "heading_path": list(block.heading_path),
                "page_start": block.page,
                "page_end": block.page,
            }
            cid = f"{doc.doc_id}-{len(chunks)}"
            chunks.append(
                Chunk(
                    chunk_id=cid,
                    doc_id=doc.doc_id,
                    text=prefixed,
                    heading=meta["heading"],
                    heading_path=list(block.heading_path),
                    page_start=block.page,
                    page_end=block.page,
                    metadata=meta,
                )
            )
            part += 1

        for para in paragraphs:
            ptoks = _approx_tokens(para)
            if ptoks > window:
                if buf:
                    emit("\n\n".join(buf))
                    buf, buf_tokens = [], 0
                for win in _window_words(para.split(), window, overlap):
                    emit(win)
                continue
            if buf_tokens + ptoks > window and buf:
                emit("\n\n".join(buf))
                # overlap: keep last small para if fits
                buf, buf_tokens = [], 0
            buf.append(para)
            buf_tokens += ptoks
        if buf:
            emit("\n\n".join(buf))

    if not chunks and doc.raw_text.strip():
        for i, win in enumerate(
            _window_words(doc.raw_text.split(), window, overlap)
        ):
            meta = {**base_meta, "heading": "Body" if i == 0 else f"Body ({i + 1})"}
            chunks.append(
                Chunk(
                    chunk_id=f"{doc.doc_id}-{i}",
                    doc_id=doc.doc_id,
                    text=f"[{doc.title}]\n\n{win}",
                    heading=meta["heading"],
                    heading_path=["Body"],
                    metadata=meta,
                )
            )
    return chunks


def re_split_paragraphs(text: str) -> list[str]:
    parts = text.split("\n\n")
    return parts
