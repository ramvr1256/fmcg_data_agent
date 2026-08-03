"""Load and serve the reviewable semantic layer for SQL/RAG/capability."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from fmcg_agent.config import ROOT, get_settings, resolve_path
from fmcg_agent.ingest.csv_ingest import ddl_from_warehouse


def semantic_dir() -> Path:
    settings = get_settings()
    rel = settings.get("paths", {}).get("semantic", "data/semantic")
    return ROOT / rel


@lru_cache(maxsize=1)
def load_semantic_layer() -> dict[str, Any]:
    d = semantic_dir()
    out: dict[str, Any] = {
        "manifest": {},
        "metrics": {},
        "entities": [],
        "documents_catalog": [],
        "ddl": "",
        "joins": [],
        "capability_card": "",
    }
    man = d / "manifest.yaml"
    if man.exists():
        out["manifest"] = yaml.safe_load(man.read_text()) or {}
    metrics = d / "metrics.yaml"
    if metrics.exists():
        out["metrics"] = yaml.safe_load(metrics.read_text()) or {}
    ents = d / "entities.json"
    if ents.exists():
        out["entities"] = json.loads(ents.read_text())
    cat = d / "documents_catalog.json"
    if cat.exists():
        out["documents_catalog"] = json.loads(cat.read_text())
    ddl_path = d / "ddl.txt"
    if ddl_path.exists():
        out["ddl"] = ddl_path.read_text().strip()
    else:
        wh = resolve_path("warehouse")
        if wh.exists():
            out["ddl"] = ddl_from_warehouse(wh)
    joins = d / "joins.yaml"
    if joins.exists():
        data = yaml.safe_load(joins.read_text()) or {}
        out["joins"] = data.get("joins") or data if isinstance(data, list) else data.get("joins", [])
    cap = d / "capability_card.md"
    if cap.exists():
        out["capability_card"] = cap.read_text()
    return out


def clear_semantic_cache() -> None:
    load_semantic_layer.cache_clear()
    try:
        from fmcg_agent.domain import clear_domain_cache

        clear_domain_cache()
    except Exception:
        pass


def is_agent_ready() -> bool:
    """True if manifest accepted or no semantic layer yet (legacy gold path)."""
    d = semantic_dir()
    man_path = d / "manifest.yaml"
    if not man_path.exists():
        return True  # pre-ingest / generated data path
    man = load_semantic_layer().get("manifest") or {}
    status = str(man.get("status", "pending")).lower()
    return status in {"accepted", "ready", "auto_accepted"}


def get_ddl() -> str:
    """DDL from semantic layer, else live warehouse introspection — never a hard-coded schema."""
    layer = load_semantic_layer()
    if layer.get("ddl"):
        return layer["ddl"]
    try:
        from fmcg_agent.warehouse import get_backend

        ddl = get_backend().ddl_compact()
        if ddl:
            return ddl
    except Exception:
        pass
    wh = resolve_path("warehouse")
    if wh.exists():
        return ddl_from_warehouse(wh)
    return (
        "(No warehouse loaded. Run ingest or make data before SQL questions.)"
    )


def get_join_hints() -> str:
    from fmcg_agent.domain import get_domain

    joins = load_semantic_layer().get("joins") or []
    domain = get_domain()
    lines: list[str] = ["Allowlisted joins:"]
    if joins:
        for j in joins:
            if isinstance(j, dict):
                lines.append(
                    f"- {j.get('from_table')}.{j.get('from_column')} = "
                    f"{j.get('to_table')}.{j.get('to_column')}"
                )
            else:
                lines.append(f"- {j}")
    else:
        lines.append(
            "- none published in semantic layer yet — use canonical FMCG patterns below"
        )
    if domain.canonical_joins:
        lines.append("\nCanonical FMCG patterns (use when tables exist):")
        for j in domain.canonical_joins:
            lines.append(f"- {j}")
    lines.append(
        "\nHard rule: never join two fact_* tables without equating month/period "
        "(prefer separate SQL queries)."
    )
    return "\n".join(lines)



def get_metrics_block() -> str:
    metrics = load_semantic_layer().get("metrics") or {}
    items = metrics.get("metrics") if isinstance(metrics, dict) else metrics
    if not items:
        return ""
    lines = []
    for m in items:
        if not isinstance(m, dict):
            continue
        lines.append(
            f"- {m.get('id') or m.get('kpi_id')}: {m.get('formula') or m.get('formula_sql')} "
            f"({m.get('unit')}) — {m.get('definition', '')}"
        )
    return "\n".join(lines)


def get_documents_catalog() -> list[dict[str, Any]]:
    return list(load_semantic_layer().get("documents_catalog") or [])


def get_capability_card() -> str:
    layer = load_semantic_layer()
    if layer.get("capability_card"):
        return layer["capability_card"]
    return ""


def accept_manifest(*, note: str = "") -> Path:
    """Mark semantic layer accepted for chat readiness."""
    d = semantic_dir()
    d.mkdir(parents=True, exist_ok=True)
    man_path = d / "manifest.yaml"
    man: dict[str, Any] = {}
    if man_path.exists():
        man = yaml.safe_load(man_path.read_text()) or {}
    man["status"] = "accepted"
    if note:
        man["accept_note"] = note
    man_path.write_text(yaml.safe_dump(man, sort_keys=False))
    clear_semantic_cache()
    return man_path


def sync_entity_registry_from_semantic() -> Path | None:
    """Merge semantic entities into data/entity_registry.json if present."""
    ents = load_semantic_layer().get("entities") or []
    if not ents:
        return None
    path = resolve_path("entity_registry")
    existing: list[dict[str, Any]] = []
    if path.exists():
        existing = json.loads(path.read_text())
    by_key = {(e.get("canonical"), e.get("type")): e for e in existing}
    for e in ents:
        if not isinstance(e, dict) or not e.get("canonical"):
            continue
        key = (e["canonical"], e.get("type", "brand"))
        if key in by_key:
            aliases = list(
                dict.fromkeys(
                    list(by_key[key].get("aliases") or [])
                    + list(e.get("aliases") or [])
                )
            )
            by_key[key]["aliases"] = aliases
        else:
            by_key[key] = {
                "canonical": e["canonical"],
                "type": e.get("type", "brand"),
                "aliases": list(e.get("aliases") or []),
            }
    path.write_text(json.dumps(list(by_key.values()), indent=2))
    # clear entity registry cache
    try:
        from fmcg_agent.entity_registry import load_registry

        load_registry.cache_clear()
    except Exception:
        pass
    return path
