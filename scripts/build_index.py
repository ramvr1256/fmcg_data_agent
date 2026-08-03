"""Build Chroma index from data/documents (+ BM25 for hybrid retrieve)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fmcg_agent.tools.bm25_index import build_and_save_bm25, clear_bm25_cache  # noqa: E402
from fmcg_agent.tools.vectorstore import build_index, chunk_document  # noqa: E402
from fmcg_agent.config import resolve_path  # noqa: E402


def main() -> None:
    n = build_index()
    # BM25 over the same legacy chunks so hybrid retrieve works without full ingest
    docs_dir = resolve_path("documents")
    ids, texts, metas = [], [], []
    for path in sorted(docs_dir.glob("*.md")):
        for i, ch in enumerate(chunk_document(path)):
            cid = f"{ch['metadata']['doc_id']}-{i}"
            ids.append(cid)
            texts.append(ch["text"])
            metas.append(ch["metadata"])
    if ids:
        build_and_save_bm25(ids, texts, metas)
        clear_bm25_cache()
    print(f"Indexed {n} chunks into chroma/ (+ BM25 {len(ids)})")


if __name__ == "__main__":
    main()
