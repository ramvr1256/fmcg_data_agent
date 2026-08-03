"""Phase B: LLM semantic enrichment → reviewable artifacts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from fmcg_agent.ingest.csv_ingest import ddl_from_warehouse
from fmcg_agent.ingest.types import CanonicalDoc
from fmcg_agent.llm import chat, chat_json
from fmcg_agent.prompts import (
    SEMANTIC_DOCS_SYSTEM,
    SEMANTIC_ENTITIES_SYSTEM,
    SEMANTIC_METRICS_SYSTEM,
)
from fmcg_agent.domain import save_domain_yaml
from fmcg_agent.semantic.layer import semantic_dir


def _bare(name: str) -> str:
    return name.split(".")[-1] if name else name


def _deterministic_joins(schema_profile: dict[str, Any]) -> list[dict[str, str]]:
    return list(schema_profile.get("fk_guesses") or [])


def _deterministic_metrics_from_backend(backend) -> list[dict[str, Any]]:
    try:
        tables = {_bare(t) for t in backend.list_tables()}
    except Exception:
        return []
    if "meta_kpi" not in tables:
        return []
    result = backend.query(
        "SELECT kpi_id, kpi_name, aliases, definition, formula_sql, unit, grain, source_table "
        "FROM meta_kpi"
    )
    if result.error:
        return []
    out = []
    for r in result.rows:
        aliases = r.get("aliases")
        out.append(
            {
                "id": r.get("kpi_id"),
                "name": r.get("kpi_name"),
                "aliases": [
                    a.strip()
                    for a in str(aliases or "").split("|")
                    if a.strip()
                ],
                "definition": r.get("definition"),
                "formula": r.get("formula_sql"),
                "unit": r.get("unit"),
                "grain": r.get("grain"),
                "source_table": r.get("source_table"),
            }
        )
    return out


def _deterministic_entities_from_backend(backend) -> list[dict[str, Any]]:
    try:
        tables = {_bare(t) for t in backend.list_tables()}
    except Exception:
        return []
    ents: list[dict[str, Any]] = []

    def q(sql: str) -> list[dict[str, Any]]:
        res = backend.query(sql)
        return res.rows if not res.error else []

    if "dim_product" in tables:
        for r in q("SELECT DISTINCT brand FROM dim_product ORDER BY brand"):
            brand = r.get("brand")
            if brand is not None:
                ents.append({"canonical": brand, "type": "brand", "aliases": []})
        for r in q("SELECT sku_id, sku_name FROM dim_product"):
            ents.append(
                {
                    "canonical": r.get("sku_id"),
                    "type": "sku",
                    "aliases": [r["sku_name"]] if r.get("sku_name") else [],
                }
            )
    if "dim_geo" in tables:
        for r in q("SELECT DISTINCT region FROM dim_geo ORDER BY region"):
            if r.get("region") is not None:
                ents.append(
                    {"canonical": r["region"], "type": "region", "aliases": []}
                )
        for r in q("SELECT DISTINCT state FROM dim_geo ORDER BY state"):
            if r.get("state") is not None:
                ents.append(
                    {"canonical": r["state"], "type": "state", "aliases": []}
                )
    if "dim_channel" in tables:
        for r in q("SELECT channel_id, channel_name FROM dim_channel"):
            ents.append(
                {
                    "canonical": r.get("channel_id"),
                    "type": "channel",
                    "aliases": [r["channel_name"]] if r.get("channel_name") else [],
                }
            )
    if "meta_kpi" in tables:
        for r in q("SELECT kpi_id, aliases FROM meta_kpi"):
            ents.append(
                {
                    "canonical": r.get("kpi_id"),
                    "type": "kpi",
                    "aliases": [
                        a.strip()
                        for a in str(r.get("aliases") or "").split("|")
                        if a.strip()
                    ],
                }
            )
    return ents


def _doc_catalog_rules(docs: list[CanonicalDoc]) -> list[dict[str, Any]]:
    catalog = []
    for d in docs:
        fm = d.front_matter or {}
        catalog.append(
            {
                "doc_id": d.doc_id,
                "title": d.title,
                "source_type": d.source_type,
                "source_path": d.source_path,
                "doc_type": fm.get("doc_type", "document"),
                "brands": fm.get("brands") or [],
                "regions": fm.get("regions") or [],
                "tags": fm.get("tags") or [],
                "period_start": fm.get("period_start", ""),
                "period_end": fm.get("period_end", ""),
                "published": fm.get("published", ""),
                "content_hash": d.content_hash,
            }
        )
    return catalog


def enrich_semantic_layer(
    *,
    schema_profile: dict[str, Any],
    docs: list[CanonicalDoc],
    db_path: Path,
    ingest_id: str,
    domain_hints: dict[str, Any] | None = None,
    skip_llm: bool = False,
    auto_accept: bool = False,
    warehouse_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Write data/semantic/* artifacts. Returns manifest dict."""
    out_dir = semantic_dir()
    out_dir.mkdir(parents=True, exist_ok=True)

    if domain_hints:
        save_domain_yaml(domain_hints, out_dir / "domain.yaml")

    from fmcg_agent.warehouse import build_backend, resolve_warehouse_config

    wh_meta = dict(warehouse_meta or {})
    try:
        cfg = resolve_warehouse_config(
            domain_hints=domain_hints,
            prefer_manifest=False,
        )
        if wh_meta.get("backend") == "mssql" or cfg.backend == "mssql":
            # Use live MSSQL for DDL / seed entities when URL is available
            backend = build_backend(
                resolve_warehouse_config(
                    url=cfg.url if cfg.backend == "mssql" else None,
                    domain_hints=domain_hints,
                    prefer_manifest=False,
                )
            )
        elif db_path.exists():
            backend = build_backend(
                resolve_warehouse_config(prefer_manifest=False)
            )
        else:
            backend = None
    except Exception:
        backend = None

    if backend is not None:
        try:
            ddl = backend.ddl_compact()
        except Exception:
            ddl = ddl_from_warehouse(db_path) if db_path.exists() else ""
        metrics = _deterministic_metrics_from_backend(backend)
        entities = _deterministic_entities_from_backend(backend)
    else:
        ddl = ddl_from_warehouse(db_path) if db_path.exists() else ""
        metrics = []
        entities = []
        # Fallback: rebuild from profile samples only
        if not ddl and schema_profile.get("tables"):
            lines = []
            for t in schema_profile["tables"]:
                cols = [c["name"] for c in t.get("columns") or []]
                lines.append(f"{t['table']}({', '.join(cols)})")
            ddl = "\n".join(lines)

    (out_dir / "ddl.txt").write_text(ddl + "\n")

    joins = _deterministic_joins(schema_profile)
    catalog = _doc_catalog_rules(docs)
    uncertainties = list(schema_profile.get("uncertainties") or [])

    if not skip_llm and schema_profile.get("tables"):
        try:
            sample = {
                "tables": [
                    {
                        "table": t["table"],
                        "columns": [c["name"] for c in t["columns"]],
                        "sample_rows": t.get("sample_rows", [])[:3],
                        "pk_guess": t.get("pk_guess"),
                    }
                    for t in schema_profile["tables"][:12]
                ],
                "fk_guesses": joins,
                "domain": domain_hints or {},
            }
            data = chat_json(
                [
                    {
                        "role": "system",
                        "content": SEMANTIC_METRICS_SYSTEM.format(
                            schema_json=json.dumps(sample)[:12000]
                        ),
                    },
                    {"role": "user", "content": "Propose metrics and join allowlist."},
                ],
                tier="router",
                node="ingest_semantic_metrics",
                thread_id=ingest_id,
            )
            if data.get("metrics"):
                # merge by id
                by_id = {m["id"]: m for m in metrics if m.get("id")}
                for m in data["metrics"]:
                    if isinstance(m, dict) and m.get("id"):
                        by_id[m["id"]] = {**by_id.get(m["id"], {}), **m}
                metrics = list(by_id.values())
            if data.get("joins"):
                joins = data["joins"]
            if data.get("uncertainties"):
                uncertainties.extend(str(u) for u in data["uncertainties"])
        except Exception as e:
            uncertainties.append(f"LLM metrics enrichment failed: {e}")

        try:
            data = chat_json(
                [
                    {
                        "role": "system",
                        "content": SEMANTIC_ENTITIES_SYSTEM.format(
                            entities_json=json.dumps(entities[:80])[:8000]
                        ),
                    },
                    {"role": "user", "content": "Enrich aliases."},
                ],
                tier="router",
                node="ingest_semantic_entities",
                thread_id=ingest_id,
            )
            if data.get("entities"):
                by_key = {(e["canonical"], e.get("type")): e for e in entities}
                for e in data["entities"]:
                    if not isinstance(e, dict) or not e.get("canonical"):
                        continue
                    key = (e["canonical"], e.get("type", "brand"))
                    prev = by_key.get(key, {"canonical": e["canonical"], "type": key[1], "aliases": []})
                    aliases = list(
                        dict.fromkeys(
                            list(prev.get("aliases") or [])
                            + list(e.get("aliases") or [])
                        )
                    )
                    by_key[key] = {**prev, **e, "aliases": aliases}
                entities = list(by_key.values())
        except Exception as e:
            uncertainties.append(f"LLM entity enrichment failed: {e}")

    if not skip_llm and docs:
        try:
            excerpts = [
                {
                    "doc_id": d.doc_id,
                    "title": d.title,
                    "source_type": d.source_type,
                    "excerpt": d.raw_text[:800],
                    "front_matter": d.front_matter,
                }
                for d in docs[:20]
            ]
            data = chat_json(
                [
                    {
                        "role": "system",
                        "content": SEMANTIC_DOCS_SYSTEM.format(
                            docs_json=json.dumps(excerpts)[:14000]
                        ),
                    },
                    {"role": "user", "content": "Enrich document catalog."},
                ],
                tier="router",
                node="ingest_semantic_docs",
                thread_id=ingest_id,
            )
            if data.get("documents"):
                by_id = {c["doc_id"]: c for c in catalog}
                for c in data["documents"]:
                    if isinstance(c, dict) and c.get("doc_id") in by_id:
                        by_id[c["doc_id"]] = {**by_id[c["doc_id"]], **c}
                catalog = list(by_id.values())
        except Exception as e:
            uncertainties.append(f"LLM doc catalog enrichment failed: {e}")

    # write artifacts
    (out_dir / "metrics.yaml").write_text(
        yaml.safe_dump({"metrics": metrics}, sort_keys=False)
    )
    (out_dir / "joins.yaml").write_text(
        yaml.safe_dump({"joins": joins}, sort_keys=False)
    )
    (out_dir / "entities.json").write_text(json.dumps(entities, indent=2))
    (out_dir / "documents_catalog.json").write_text(
        json.dumps(catalog, indent=2)
    )

    # capability card
    brands = sorted(
        {e["canonical"] for e in entities if e.get("type") == "brand"}
    )
    doc_types = sorted({str(c.get("doc_type") or "document") for c in catalog})
    metric_names = [m.get("name") or m.get("id") for m in metrics]
    card_lines = [
        "# Capability card",
        "",
        f"Ingest: `{ingest_id}`",
        "",
        "## Brands",
        ", ".join(brands) or "(none detected)",
        "",
        "## KPIs",
        ", ".join(str(x) for x in metric_names) or "(see meta_kpi)",
        "",
        "## Document types",
        ", ".join(doc_types) or "(none)",
        "",
        "Ask about structured KPIs (SQL), document context (RAG), web trends, or simple analytics code.",
    ]
    if not skip_llm:
        try:
            card = chat(
                [
                    {
                        "role": "system",
                        "content": (
                            "Write a short capability card (markdown, <= 25 lines) "
                            "for an enterprise analytics QnA agent from this inventory JSON. "
                            "Use the domain_name/scope from the inventory. "
                            "Do NOT invent an unrelated industry (e.g. do not say FMCG unless "
                            "the inventory is clearly FMCG)."
                        ),
                    },
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "brands": brands,
                                "metrics": metric_names,
                                "doc_types": doc_types,
                                "domain": domain_hints or {},
                            }
                        )[:6000],
                    },
                ],
                tier="router",
                node="ingest_capability_card",
                thread_id=ingest_id,
                max_tokens=500,
            )
            if card.strip():
                card_lines = [card.strip()]
        except Exception:
            pass
    (out_dir / "capability_card.md").write_text("\n".join(card_lines) + "\n")

    status = "accepted" if auto_accept else "pending"
    # Normalize table names to bare for allowlist compatibility
    table_names = []
    for t in schema_profile.get("tables") or []:
        name = t.get("table") if isinstance(t, dict) else t
        if name:
            table_names.append(_bare(str(name)))

    manifest = {
        "ingest_id": ingest_id,
        "status": status,
        "tables": table_names,
        "n_documents": len(docs),
        "n_metrics": len(metrics),
        "n_entities": len(entities),
        "uncertainties": uncertainties,
        "warehouse": wh_meta
        or {
            "backend": "sqlite",
            "dialect": "sqlite",
            "url_env": "WAREHOUSE_URL",
        },
        "review_required": [
            "join keys",
            "metric definitions (net vs gross)",
            "ambiguous date columns",
        ],
        "artifacts": [
            "manifest.yaml",
            "metrics.yaml",
            "joins.yaml",
            "entities.json",
            "documents_catalog.json",
            "ddl.txt",
            "capability_card.md",
        ],
    }
    (out_dir / "manifest.yaml").write_text(
        yaml.safe_dump(manifest, sort_keys=False)
    )

    from fmcg_agent.semantic.layer import (
        clear_semantic_cache,
        sync_entity_registry_from_semantic,
    )

    clear_semantic_cache()
    sync_entity_registry_from_semantic()
    return manifest
