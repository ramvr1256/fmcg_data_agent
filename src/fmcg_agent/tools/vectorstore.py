"""Chroma vector store: chunking, indexing, hybrid filtered retrieval."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import chromadb

from fmcg_agent.config import get_settings, resolve_path
from fmcg_agent.ingest.types import Chunk

COLLECTION = "enterprise_docs"
_collection_cache: Any = None


def _ef():
    # Chroma default ONNX MiniLM — no torch/sentence-transformers required
    from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

    return DefaultEmbeddingFunction()


def clear_collection_cache() -> None:
    global _collection_cache
    _collection_cache = None


def get_collection(create: bool = False):
    global _collection_cache
    path = str(resolve_path("chroma"))
    client = chromadb.PersistentClient(path=path)
    if create:
        try:
            client.delete_collection(COLLECTION)
        except Exception:
            pass
        _collection_cache = client.create_collection(
            COLLECTION, embedding_function=_ef()
        )
        return _collection_cache
    if _collection_cache is not None:
        return _collection_cache
    _collection_cache = client.get_or_create_collection(
        COLLECTION, embedding_function=_ef()
    )
    return _collection_cache


def _parse_front_matter(text: str) -> tuple[dict[str, Any], str]:
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    meta: dict[str, Any] = {}
    for line in parts[1].strip().splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if v.startswith("[") and v.endswith("]"):
            inner = v[1:-1].strip()
            meta[k] = [x.strip().strip("\"'") for x in inner.split(",") if x.strip()]
        else:
            meta[k] = v.strip().strip("\"'")
    return meta, parts[2].strip()


def chunk_document(path: Path) -> list[dict[str, Any]]:
    """Legacy MD path: split on headings, then window long sections."""
    text = path.read_text()
    meta, body = _parse_front_matter(text)
    sections = re.split(r"(?m)^(#{1,3} .+)$", body)
    pieces: list[tuple[str, str]] = []
    if sections and sections[0].strip():
        pieces.append(("Intro", sections[0].strip()))
    i = 1
    while i < len(sections):
        heading = sections[i].lstrip("# ").strip()
        content = sections[i + 1].strip() if i + 1 < len(sections) else ""
        if content:
            pieces.append((heading, content))
        i += 2

    brands = meta.get("brands", [])
    regions = meta.get("regions", [])
    tags = meta.get("tags", [])
    primary_brand = brands[0] if brands else ""

    chunks: list[dict[str, Any]] = []
    for heading, content in pieces:
        words = content.split()
        if len(words) <= 60:
            chunks.append(
                _chunk_record(
                    meta, primary_brand, brands, regions, tags, heading, content
                )
            )
            continue
        start = 0
        part = 0
        while start < len(words):
            window = " ".join(words[start : start + 50])
            chunks.append(
                _chunk_record(
                    meta,
                    primary_brand,
                    brands,
                    regions,
                    tags,
                    f"{heading} ({part + 1})",
                    window,
                )
            )
            part += 1
            start += 35
            if start >= len(words):
                break
    return chunks


def _chunk_record(meta, primary_brand, brands, regions, tags, heading, text):
    return {
        "text": f"## {heading}\n\n{text}",
        "metadata": {
            "doc_id": str(meta.get("doc_id", "")),
            "title": str(meta.get("title", "")),
            "doc_type": str(meta.get("doc_type", "")),
            "published": str(meta.get("published", "")),
            "period_start": str(meta.get("period_start", "")),
            "period_end": str(meta.get("period_end", "")),
            "primary_brand": primary_brand,
            "brands_csv": ",".join(brands),
            "regions_csv": ",".join(regions),
            "tags_csv": ",".join(tags),
            "heading": heading,
        },
    }


def _chroma_meta(meta: dict[str, Any]) -> dict[str, Any]:
    """Chroma only accepts str/int/float/bool metadata values."""
    out: dict[str, Any] = {}
    for k, v in meta.items():
        if v is None:
            out[k] = ""
        elif isinstance(v, (str, int, float, bool)):
            out[k] = v
        elif isinstance(v, list):
            out[k] = ",".join(str(x) for x in v)
        else:
            out[k] = str(v)
    return out


def _chunk_store_path() -> Path:
    return resolve_path("documents").parent / "chunk_store.json"


def build_index_from_chunks(chunks: list[Chunk]) -> int:
    """Index contextual texts into a fresh Chroma collection."""
    import json

    coll = get_collection(create=True)
    if not chunks:
        return 0
    ids = [c.chunk_id for c in chunks]
    documents = [c.contextual_text or c.text for c in chunks]
    metadatas = []
    store: dict[str, dict[str, str]] = {}
    for c in chunks:
        md = dict(c.metadata)
        md["context_prefix"] = (c.context_prefix or "")[:300]
        md["heading"] = c.heading
        metadatas.append(_chroma_meta(md))
        store[c.chunk_id] = {
            "raw": c.text,
            "contextual": c.contextual_text or c.text,
        }
    _chunk_store_path().write_text(json.dumps(store))
    # chroma batch limit
    batch = 100
    for i in range(0, len(ids), batch):
        coll.add(
            ids=ids[i : i + batch],
            documents=documents[i : i + batch],
            metadatas=metadatas[i : i + batch],
        )
    return len(ids)


def _raw_for_id(chunk_id: str, fallback: str) -> str:
    import json

    path = _chunk_store_path()
    if not path.exists() or not chunk_id:
        return fallback
    try:
        store = json.loads(path.read_text())
        return (store.get(chunk_id) or {}).get("raw") or fallback
    except Exception:
        return fallback


def build_index(docs_dir: Path | None = None) -> int:
    """Legacy: index markdown files from documents dir (no contextualize)."""
    docs_dir = docs_dir or resolve_path("documents")
    coll = get_collection(create=True)
    ids, documents, metadatas = [], [], []
    for path in sorted(docs_dir.glob("*.md")):
        for i, ch in enumerate(chunk_document(path)):
            ids.append(f"{ch['metadata']['doc_id']}-{i}")
            documents.append(ch["text"])
            metadatas.append(_chroma_meta(ch["metadata"]))
    if ids:
        batch = 100
        for i in range(0, len(ids), batch):
            coll.add(
                ids=ids[i : i + batch],
                documents=documents[i : i + batch],
                metadatas=metadatas[i : i + batch],
            )
    return len(ids)


def _chroma_where(filters: dict[str, Any]) -> dict[str, Any] | None:
    clauses: list[dict[str, Any]] = []
    if filters.get("doc_type"):
        clauses.append({"doc_type": {"$eq": filters["doc_type"]}})
    if filters.get("primary_brand"):
        clauses.append({"primary_brand": {"$eq": filters["primary_brand"]}})
    if filters.get("published_gte"):
        clauses.append({"published": {"$gte": filters["published_gte"]}})
    if not clauses:
        return None
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


def _post_filter(
    items: list[dict[str, Any]], filters: dict[str, Any]
) -> list[dict[str, Any]]:
    brand_f = set(filters.get("brands") or [])
    region_f = set(filters.get("regions") or [])
    tag_f = set(filters.get("tags") or [])
    out: list[dict[str, Any]] = []
    for item in items:
        meta = item.get("metadata") or {}
        brands = set((meta.get("brands_csv") or "").split(",")) - {""}
        regions = set((meta.get("regions_csv") or "").split(",")) - {""}
        tags = set((meta.get("tags_csv") or "").split(",")) - {""}
        if brand_f and not brand_f & brands:
            continue
        if region_f and not region_f & regions:
            continue
        if tag_f and not tag_f & tags:
            continue
        out.append(item)
    return out


def _dense_retrieve(
    query: str, *, n: int, filters: dict[str, Any]
) -> list[dict[str, Any]]:
    coll = get_collection(create=False)
    where = _chroma_where(filters)
    n_fetch = n * 3 if any(x in filters for x in ("brands", "regions", "tags")) else n
    kwargs: dict[str, Any] = {"query_texts": [query], "n_results": n_fetch}
    if where:
        kwargs["where"] = where
    try:
        res = coll.query(**kwargs)
    except Exception:
        kwargs.pop("where", None)
        res = coll.query(**kwargs)

    out: list[dict[str, Any]] = []
    docs = res.get("documents", [[]])[0]
    metas = res.get("metadatas", [[]])[0]
    ids = res.get("ids", [[]])[0] if res.get("ids") else [""] * len(docs)
    dists = res.get("distances", [[]])[0] if res.get("distances") else [0.0] * len(docs)
    for doc, meta, dist, cid in zip(docs, metas, dists, ids):
        out.append(
            {
                "chunk_id": cid,
                "chunk": _raw_for_id(cid, doc),
                "metadata": meta,
                "score": float(dist),
                "source": "dense",
            }
        )
    return _post_filter(out, filters)[:n]


def _rrf_fuse(
    dense: list[dict[str, Any]],
    sparse: list[dict[str, Any]],
    *,
    k: int = 60,
    top_n: int = 40,
) -> list[dict[str, Any]]:
    scores: dict[str, float] = {}
    payload: dict[str, dict[str, Any]] = {}
    for rank, item in enumerate(dense):
        key = item.get("chunk_id") or f"d-{rank}-{item.get('metadata', {}).get('doc_id')}"
        scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank + 1)
        payload[key] = item
    for rank, item in enumerate(sparse):
        key = item.get("chunk_id") or f"s-{rank}-{item.get('metadata', {}).get('doc_id')}"
        scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank + 1)
        if key not in payload:
            payload[key] = item
    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    out = []
    for key, sc in ranked[:top_n]:
        item = dict(payload[key])
        item["rrf_score"] = sc
        out.append(item)
    return out


def retrieve(
    query: str,
    *,
    k: int | None = None,
    filters: dict[str, Any] | None = None,
    thread_id: str = "",
) -> list[dict[str, Any]]:
    """Hybrid (dense+BM25) → rerank → top_k when enabled in settings."""
    settings = get_settings()
    rag = settings.get("rag", {})
    k = k or int(rag.get("top_k", 6))
    filters = filters or {}
    candidate_n = int(rag.get("candidate_n", 40))
    hybrid = bool(rag.get("hybrid", False))

    dense = _dense_retrieve(query, n=candidate_n if hybrid else k, filters=filters)

    fused = dense
    if hybrid:
        from fmcg_agent.tools.bm25_index import get_bm25

        bm25 = get_bm25()
        sparse: list[dict[str, Any]] = []
        if bm25 is not None:
            sparse = _post_filter(bm25.search(query, n=candidate_n), filters)
        fused = _rrf_fuse(dense, sparse, top_n=candidate_n) if sparse else dense

    # Rerank
    if rag.get("rerank", {}).get("enabled", False) and fused:
        from fmcg_agent.tools.rerank import rerank

        return rerank(query, fused, top_k=k, thread_id=thread_id)

    return fused[:k]
