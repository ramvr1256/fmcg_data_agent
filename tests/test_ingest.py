"""Unit tests for ingest Phase A (no LLM)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from fmcg_agent.ingest.chunking import chunk_document
from fmcg_agent.ingest.csv_ingest import load_csvs_to_warehouse, profile_csv
from fmcg_agent.ingest.discover import discover_inbox, sanitize_table_name
from fmcg_agent.ingest.extract import extract_markdown
from fmcg_agent.ingest.types import CanonicalDoc, TextBlock
from fmcg_agent.tools.bm25_index import BM25Index
from fmcg_agent.tools.vectorstore import _rrf_fuse


def test_sanitize_table_name():
    assert sanitize_table_name(Path("Fact Sales.csv")) == "fact_sales"
    assert sanitize_table_name(Path("123bad.csv")).startswith("t_")


def test_profile_and_load_csv(tmp_path: Path):
    csv = tmp_path / "dim_geo.csv"
    pd.DataFrame(
        [{"geo_id": "N1", "state": "Delhi", "region": "North"}]
    ).to_csv(csv, index=False)
    prof = profile_csv(csv)
    assert prof["table"] == "dim_geo"
    assert prof["row_count"] == 1
    db = tmp_path / "w.db"
    out = load_csvs_to_warehouse([csv], db)
    assert "dim_geo" in out["table_order"]
    assert db.exists()


def test_extract_and_chunk_markdown(tmp_path: Path):
    md = tmp_path / "sample.md"
    md.write_text(
        "---\ndoc_id: DOC-T\ntitle: Test\nbrands: [AquaFizz]\n"
        "doc_type: incident_report\n---\n\n# Test\n\n## Impact\n\n"
        + ("Units fell sharply in April. " * 40)
        + "\n\n## Root cause\n\nContract issues.\n"
    )
    doc = extract_markdown(md)
    assert doc.doc_id == "DOC-T"
    chunks = chunk_document(doc)
    assert len(chunks) >= 1
    assert any("Impact" in c.heading for c in chunks)


def test_discover_skips_ingest_dir(tmp_path: Path):
    (tmp_path / "documents").mkdir()
    (tmp_path / "documents" / "a.md").write_text("# A\n")
    nest = tmp_path / "ingest" / "x"
    nest.mkdir(parents=True)
    (nest / "b.md").write_text("# B\n")
    inv = discover_inbox(tmp_path)
    assert len(inv.docs) == 1
    assert inv.docs[0].name == "a.md"


def test_bm25_and_rrf():
    idx = BM25Index()
    idx.build(
        ["c1", "c2"],
        ["AquaFizz south distributor strike April", "GlowVeda pricing memo"],
        [{"doc_id": "D1"}, {"doc_id": "D2"}],
    )
    hits = idx.search("AquaFizz strike", n=2)
    assert hits and hits[0]["chunk_id"] == "c1"
    fused = _rrf_fuse(
        [{"chunk_id": "c2", "chunk": "x", "metadata": {}, "score": 0.1}],
        hits,
        top_n=2,
    )
    assert fused[0]["chunk_id"] in {"c1", "c2"}


def test_chunk_short_doc():
    doc = CanonicalDoc(
        doc_id="DOC-X",
        source_path="x.md",
        source_type="md",
        title="Short",
        raw_text="Hello world",
        structure=[TextBlock(heading_path=["Body"], text="Hello world")],
    )
    chunks = chunk_document(doc)
    assert len(chunks) == 1
