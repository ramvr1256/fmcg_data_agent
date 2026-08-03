"""Write human-readable ingest_report.md."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def write_ingest_report(
    path: Path,
    *,
    ingest_id: str,
    inventory_summary: dict[str, Any],
    schema_profile: dict[str, Any],
    doc_inventory: list[dict[str, Any]],
    manifest: dict[str, Any],
    index_stats: dict[str, Any],
    warnings: list[str],
) -> None:
    lines = [
        f"# Ingest report — `{ingest_id}`",
        "",
        f"**Status:** `{manifest.get('status', 'pending')}`",
        "",
        "## Inventory",
        f"- CSVs: {inventory_summary.get('n_csvs', 0)}",
        f"- Documents: {inventory_summary.get('n_docs', 0)}",
        f"- Inbox: `{inventory_summary.get('root', '')}`",
        "",
        "## Tables",
    ]
    for t in schema_profile.get("tables") or []:
        lines.append(
            f"- `{t['table']}` — {t['row_count']} rows, "
            f"{len(t['columns'])} cols, pk_guess={t.get('pk_guess')}"
        )
    if schema_profile.get("fk_guesses"):
        lines += ["", "## Join guesses"]
        for j in schema_profile["fk_guesses"]:
            lines.append(
                f"- {j['from_table']}.{j['from_column']} → "
                f"{j['to_table']}.{j['to_column']}"
            )
    lines += ["", "## Documents"]
    for d in doc_inventory:
        warn = f" ⚠️ {d['warning']}" if d.get("warning") else ""
        lines.append(
            f"- `{d['doc_id']}` ({d.get('source_type')}) — {d.get('title')}{warn}"
        )
    if warnings or schema_profile.get("uncertainties") or manifest.get("uncertainties"):
        lines += ["", "## Warnings / uncertainties"]
        for w in warnings:
            lines.append(f"- {w}")
        for u in schema_profile.get("uncertainties") or []:
            lines.append(f"- {u}")
        for u in manifest.get("uncertainties") or []:
            if u not in (schema_profile.get("uncertainties") or []):
                lines.append(f"- {u}")
    lines += [
        "",
        "## Index",
        f"- Chunks indexed: {index_stats.get('n_chunks', 0)}",
        f"- Contextualize: {index_stats.get('contextualize', False)}",
        f"- BM25: {index_stats.get('bm25', False)}",
        "",
        "## Next steps",
        "1. Review `data/semantic/manifest.yaml` (joins, metrics, dates).",
        "2. Edit `metrics.yaml` / `joins.yaml` if needed.",
        "3. Run `make ingest-accept` then `make chat`.",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))
