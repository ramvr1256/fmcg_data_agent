"""Runtime domain context — FMCG domain pack + ingest overlay."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from fmcg_agent.config import ROOT, get_settings

FMCG_FAMILY = "fmcg"


@dataclass(frozen=True)
class DomainContext:
    domain_name: str
    scope: str
    entity_examples: str
    example_questions: tuple[str, ...]
    fy_start_month: int = 4
    timezone: str = "Asia/Kolkata"
    ingested: bool = False
    notes: str = ""
    family: str = FMCG_FAMILY
    sql_guardrails: str = ""
    doc_guardrails: str = ""
    canonical_joins: tuple[str, ...] = ()
    planted_events: str = ""

    def prompt_vars(self) -> dict[str, Any]:
        return {
            "domain_name": self.domain_name,
            "domain_scope": self.scope,
            "entity_examples": self.entity_examples,
            "sql_guardrails": self.sql_guardrails
            or "(follow allowlisted joins; align month when joining facts)",
            "doc_guardrails": self.doc_guardrails
            or "(cite documents; filter by brand/region/doc_type when known)",
            "planted_events": self.planted_events,
        }


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = yaml.safe_load(path.read_text()) or {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def load_domain_pack() -> dict[str, Any]:
    settings = get_settings()
    rel = settings.get("paths", {}).get("domain_pack", "config/domain_pack_fmcg.yaml")
    return _read_yaml(ROOT / rel)


def _candidate_domain_files() -> list[Path]:
    settings = get_settings()
    semantic = ROOT / settings.get("paths", {}).get("semantic", "data/semantic")
    return [
        semantic / "domain.yaml",
        ROOT / "inbox" / "domain.yaml",
        ROOT / "data" / "domain.yaml",
    ]


def _entities_from_semantic() -> list[dict[str, Any]]:
    try:
        from fmcg_agent.semantic.layer import load_semantic_layer

        return list(load_semantic_layer().get("entities") or [])
    except Exception:
        return []


def _has_ingest_artifacts() -> bool:
    settings = get_settings()
    semantic = ROOT / settings.get("paths", {}).get("semantic", "data/semantic")
    if (semantic / "manifest.yaml").exists() or (semantic / "ddl.txt").exists():
        return True
    wh = ROOT / settings.get("paths", {}).get("warehouse", "data/warehouse.db")
    return wh.exists()


def _format_planted_events(pack: dict[str, Any]) -> str:
    events = pack.get("planted_events") or []
    lines: list[str] = []
    for e in events:
        if not isinstance(e, dict):
            continue
        name = e.get("name") or "event"
        period = e.get("period") or ""
        brands = ", ".join(e.get("brands") or [])
        regions = ", ".join(e.get("regions") or [])
        where = " / ".join(x for x in (brands, regions) if x)
        lines.append(f"- {name}: {period}" + (f" ({where})" if where else ""))
    return "\n".join(lines) if lines else "(see data catalog after ingest)"


def _entity_examples(entities: list[dict[str, Any]], pack: dict[str, Any]) -> str:
    by_type: dict[str, list[str]] = {}
    for e in entities:
        if not isinstance(e, dict) or not e.get("canonical"):
            continue
        typ = str(e.get("type") or "entity")
        by_type.setdefault(typ, []).append(str(e["canonical"]))
    kinds = list(pack.get("entity_kinds") or ["brand", "sku", "region", "channel", "kpi"])
    parts: list[str] = []
    for typ in kinds:
        vals = by_type.get(typ) or []
        if vals:
            parts.append(f"{typ}s: {', '.join(vals[:6])}")
    if not parts:
        return (
            "FMCG entities: brands, SKUs, regions, states, channels, KPIs "
            "(populated after ingest)"
        )
    return "; ".join(parts)


def _example_questions(
    domain_name: str, entities: list[dict[str, Any]], pack: dict[str, Any]
) -> tuple[str, ...]:
    pack_qs = pack.get("example_questions") or []
    brands = [
        e["canonical"]
        for e in entities
        if isinstance(e, dict) and e.get("type") == "brand" and e.get("canonical")
    ]
    regions = [
        e["canonical"]
        for e in entities
        if isinstance(e, dict) and e.get("type") == "region" and e.get("canonical")
    ]
    if brands and regions:
        return (
            "What KPIs and time periods do you cover?",
            f"{brands[0]} net revenue last quarter in {regions[0]}",
            f"Why did {brands[0]} dip in {regions[0]}, and what do the docs say?",
        )
    if brands:
        return (
            "What KPIs and time periods do you cover?",
            f"How did {brands[0]} perform last quarter?",
            f"Which docs mention {brands[0]} supply or pricing issues?",
        )
    if pack_qs:
        return tuple(str(q) for q in pack_qs[:3])
    return (
        "What KPIs and time periods do you cover?",
        f"Net revenue last quarter by brand for {domain_name}",
        "Why did units dip last quarter, and what do the docs say?",
    )


@lru_cache(maxsize=1)
def get_domain() -> DomainContext:
    """FMCG pack always applies; ingest overlays company name/entities."""
    settings = get_settings()
    pack = load_domain_pack()
    fy = int(
        pack.get("fy_start_month")
        or settings.get("time", {}).get("fy_start_month", 4)
    )
    tz = str(pack.get("timezone") or "Asia/Kolkata")
    sql_g = str(pack.get("sql_guardrails") or "").strip()
    doc_g = str(pack.get("doc_guardrails") or "").strip()
    canon = tuple(str(x) for x in (pack.get("canonical_joins") or []))
    planted = _format_planted_events(pack)

    raw: dict[str, Any] = {}
    for path in _candidate_domain_files():
        candidate = _read_yaml(path)
        if candidate.get("domain_name"):
            raw = candidate
            break

    entities = _entities_from_semantic()
    ingested = _has_ingest_artifacts()

    base_name = str(
        pack.get("default_domain_name") or "FMCG Analytics"
    ).strip()
    base_scope = str(pack.get("default_scope") or "").strip()

    if ingested:
        name = str(raw.get("domain_name") or base_name).strip()
        scope = str(
            raw.get("scope")
            or raw.get("notes")
            or base_scope
            or f"FMCG analytics for {name}"
        ).strip()
        # Keep FMCG framing even if ingest notes are narrow
        if "fmcg" not in scope.lower() and "cpg" not in scope.lower():
            scope = f"FMCG analytics — {scope}"
        return DomainContext(
            domain_name=name,
            scope=scope,
            entity_examples=_entity_examples(entities, pack),
            example_questions=_example_questions(name, entities, pack),
            fy_start_month=int(raw.get("fy_start_month") or fy),
            timezone=str(raw.get("timezone") or tz),
            ingested=True,
            notes=str(raw.get("notes") or ""),
            family=FMCG_FAMILY,
            sql_guardrails=sql_g,
            doc_guardrails=doc_g,
            canonical_joins=canon,
            planted_events=planted,
        )

    return DomainContext(
        domain_name=base_name,
        scope=base_scope
        or "FMCG commercial analytics (ingest a dataset to specialize further)",
        entity_examples=_entity_examples([], pack),
        example_questions=_example_questions(base_name, [], pack),
        fy_start_month=fy,
        timezone=tz,
        ingested=False,
        notes="No warehouse ingested yet — run make ingest DIR=./inbox/<fmcg_dataset>",
        family=FMCG_FAMILY,
        sql_guardrails=sql_g,
        doc_guardrails=doc_g,
        canonical_joins=canon,
        planted_events=planted,
    )


def clear_domain_cache() -> None:
    get_domain.cache_clear()


def save_domain_yaml(domain: dict[str, Any], dest: Path | None = None) -> Path:
    """Persist domain hints into the semantic layer for runtime use."""
    settings = get_settings()
    pack = load_domain_pack()
    semantic = ROOT / settings.get("paths", {}).get("semantic", "data/semantic")
    dest = dest or (semantic / "domain.yaml")
    dest.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "domain_name": domain.get("domain_name")
        or pack.get("default_domain_name")
        or "FMCG Analytics",
        "timezone": domain.get("timezone") or pack.get("timezone") or "Asia/Kolkata",
        "fy_start_month": int(
            domain.get("fy_start_month") or pack.get("fy_start_month") or 4
        ),
        "scope": domain.get("scope")
        or domain.get("notes")
        or pack.get("default_scope")
        or "",
        "notes": domain.get("notes") or "",
        "family": FMCG_FAMILY,
    }
    dest.write_text(yaml.safe_dump(payload, sort_keys=False))
    clear_domain_cache()
    return dest
