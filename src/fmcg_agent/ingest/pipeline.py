"""End-to-end ingest orchestration."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from fmcg_agent.config import ROOT, get_settings, resolve_path
from fmcg_agent.ingest.chunking import chunk_document
from fmcg_agent.ingest.csv_ingest import load_csvs_to_warehouse, write_schema_profile
from fmcg_agent.ingest.discover import (
    content_hash,
    default_inbox_candidates,
    discover_inbox,
)
from fmcg_agent.ingest.extract import extract_document, persist_normalized
from fmcg_agent.ingest.report import write_ingest_report
from fmcg_agent.ingest.semantic_enrich import enrich_semantic_layer
from fmcg_agent.ingest.types import CanonicalDoc
from fmcg_agent.tools.bm25_index import build_and_save_bm25, clear_bm25_cache
from fmcg_agent.tools.contextualize import contextualize_chunks
from fmcg_agent.tools.vectorstore import build_index_from_chunks, clear_collection_cache


def _ingest_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")


def _load_domain(path: Path | None) -> dict[str, Any]:
    if not path or not path.exists():
        return {}
    return yaml.safe_load(path.read_text()) or {}


def _previous_hashes(state_path: Path) -> dict[str, str]:
    if not state_path.exists():
        return {}
    try:
        return json.loads(state_path.read_text()).get("hashes") or {}
    except Exception:
        return {}


def run_ingest(
    inbox: Path | str | None = None,
    *,
    skip_llm: bool = False,
    auto_accept: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Run Phase A + B + index. Returns summary dict."""
    settings = get_settings()
    inbox_path = Path(inbox) if inbox else default_inbox_candidates(ROOT)
    inventory = discover_inbox(inbox_path)

    ingest_id = _ingest_id()
    work = ROOT / "data" / "ingest" / ingest_id
    work.mkdir(parents=True, exist_ok=True)

    domain = _load_domain(inventory.domain_yaml)
    warnings: list[str] = []
    state_path = ROOT / "data" / "ingest" / "state.json"
    prev_hashes = {} if force else _previous_hashes(state_path)

    # --- Phase A: CSVs ---
    schema_profile: dict[str, Any] = {
        "tables": [],
        "fk_guesses": [],
        "uncertainties": [],
        "table_order": [],
    }
    db_path = resolve_path("warehouse")
    if inventory.csvs:
        schema_profile = load_csvs_to_warehouse(
            inventory.csvs,
            db_path,
            raw_copy_dir=ROOT / "data" / "raw",
        )
        try:
            from fmcg_agent.tools.sql_safety import clear_table_column_cache

            clear_table_column_cache()
        except Exception:
            pass
    elif db_path.exists():
        warnings.append("No CSVs in inbox; keeping existing warehouse.db")
        # light profile from existing raw if present
        raw = ROOT / "data" / "raw"
        if raw.is_dir():
            csvs = sorted(raw.glob("*.csv"))
            if csvs:
                from fmcg_agent.ingest.csv_ingest import profile_csv, guess_fk_links

                tables = [profile_csv(p) for p in csvs]
                schema_profile = {
                    "tables": tables,
                    "fk_guesses": guess_fk_links(tables),
                    "uncertainties": [],
                    "table_order": [t["table"] for t in tables],
                }
    else:
        warnings.append("No CSVs and no warehouse.db — SQL agent will be empty")

    write_schema_profile(schema_profile, work / "schema_profile.json")

    # --- Phase A: documents ---
    docs: list[CanonicalDoc] = []
    doc_inventory: list[dict[str, Any]] = []
    docs_out = resolve_path("documents")
    docs_out.mkdir(parents=True, exist_ok=True)
    norm_dir = work / "normalized_docs"
    changed_docs = 0

    for path in inventory.docs:
        # when inbox is data/, skip generate scripts' parent duplicates under raw
        if "raw" in path.parts and path.suffix.lower() == ".csv":
            continue
        try:
            h = content_hash(path)
            doc = extract_document(path)
            docs.append(doc)
            warning = None
            if doc.front_matter.get("extract_warning"):
                warning = str(doc.front_matter["extract_warning"])
                warnings.append(f"{doc.doc_id}: {warning}")
            doc_inventory.append(
                {
                    "doc_id": doc.doc_id,
                    "title": doc.title,
                    "source_type": doc.source_type,
                    "source_path": str(path),
                    "content_hash": h,
                    "warning": warning,
                }
            )
            # incremental: still normalize; re-embed decided later
            persist_normalized(doc, norm_dir)
            # Sync into data/documents without duplicating files already there
            try:
                path.resolve().relative_to(docs_out.resolve())
                already_in_docs = True
            except ValueError:
                already_in_docs = False
            if already_in_docs:
                # Keep original filename; refresh front-matter-normalized copy only in work dir
                pass
            else:
                persist_normalized(doc, docs_out)
            if prev_hashes.get(str(path)) != h:
                changed_docs += 1

        except Exception as e:
            warnings.append(f"Failed to extract {path}: {e}")

    (work / "doc_inventory.json").write_text(
        json.dumps(doc_inventory, indent=2)
    )

    # --- Phase B: semantic ---
    manifest = enrich_semantic_layer(
        schema_profile=schema_profile,
        docs=docs,
        db_path=db_path,
        ingest_id=ingest_id,
        domain_hints=domain,
        skip_llm=skip_llm,
        auto_accept=auto_accept,
    )

    # --- Chunk + contextualize + index ---
    all_chunks = []
    ctx_on = bool(
        settings.get("rag", {}).get("contextualize", {}).get("enabled", True)
    )
    for doc in docs:
        chunks = chunk_document(doc)
        if ctx_on and not skip_llm:
            chunks = contextualize_chunks(doc, chunks, thread_id=ingest_id)
        else:
            from fmcg_agent.tools.contextualize import breadcrumb_prefix

            for ch in chunks:
                prefix = breadcrumb_prefix(ch)
                ch.context_prefix = prefix
                ch.contextual_text = f"{prefix}\n\n{ch.text}"
        # stamp ingest_id
        for ch in chunks:
            ch.metadata["ingest_id"] = ingest_id
            # flatten heading_path for chroma (no lists)
            ch.metadata["heading_path_csv"] = " > ".join(ch.heading_path)
            if ch.page_start is not None:
                ch.metadata["page_start"] = ch.page_start
                ch.metadata["page_end"] = ch.page_end or ch.page_start
        all_chunks.extend(chunks)

    clear_collection_cache()
    n_indexed = build_index_from_chunks(all_chunks)

    bm25_on = bool(settings.get("ingest", {}).get("bm25", {}).get("enabled", True))
    if bm25_on and all_chunks:
        build_and_save_bm25(
            [c.chunk_id for c in all_chunks],
            [c.contextual_text or c.text for c in all_chunks],
            [c.metadata for c in all_chunks],
        )
        clear_bm25_cache()

    index_stats = {
        "n_chunks": n_indexed,
        "contextualize": ctx_on and not skip_llm,
        "bm25": bm25_on,
        "changed_docs": changed_docs,
    }

    report_path = ROOT / "data" / "ingest_report.md"
    write_ingest_report(
        report_path,
        ingest_id=ingest_id,
        inventory_summary={
            "n_csvs": len(inventory.csvs),
            "n_docs": len(inventory.docs),
            "root": str(inventory.root),
        },
        schema_profile=schema_profile,
        doc_inventory=doc_inventory,
        manifest=manifest,
        index_stats=index_stats,
        warnings=warnings,
    )
    # also copy under work
    shutil.copy(report_path, work / "ingest_report.md")

    # persist hashes for incremental
    hashes = {str(p): content_hash(p) for p in inventory.csvs + inventory.docs}
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps(
            {"last_ingest_id": ingest_id, "hashes": hashes},
            indent=2,
        )
    )

    # version pointer
    (ROOT / "data" / "ingest" / "CURRENT").write_text(ingest_id + "\n")

    return {
        "ingest_id": ingest_id,
        "status": manifest.get("status"),
        "n_tables": len(schema_profile.get("tables") or []),
        "n_docs": len(docs),
        "n_chunks": n_indexed,
        "report": str(report_path),
        "warnings": warnings,
        "work_dir": str(work),
    }
