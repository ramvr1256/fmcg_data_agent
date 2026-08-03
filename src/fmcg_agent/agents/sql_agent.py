"""SQL sub-agent: generate SELECT, validate, execute, hierarchy fallback."""

from __future__ import annotations

from typing import Any

from fmcg_agent.config import get_settings
from fmcg_agent.domain import get_domain
from fmcg_agent.llm import chat_json
from fmcg_agent.prompts import SQL_FIX_SYSTEM, SQL_SYSTEM
from fmcg_agent.semantic.layer import get_ddl, get_join_hints, get_metrics_block
from fmcg_agent.tools import sql_safety


def _kpi_meta() -> str:
    semantic = get_metrics_block()
    try:
        from fmcg_agent.warehouse import get_backend

        backend = get_backend()
        tables = {t.split(".")[-1] for t in backend.list_tables()}
        if "meta_kpi" not in tables:
            return semantic or "(no KPI metadata)"
        result = backend.query(
            "SELECT kpi_id, formula_sql, definition, unit FROM meta_kpi"
        )
        if result.error:
            return semantic or f"(meta_kpi error: {result.error})"
        db_block = "\n".join(
            f"- {r.get('kpi_id')}: {r.get('formula_sql')} ({r.get('unit')}) — "
            f"{r.get('definition')}"
            for r in result.rows
        )
        if semantic:
            return db_block + "\n\nSemantic layer metrics:\n" + semantic
        return db_block
    except Exception:
        return semantic or "(no KPI metadata)"


def run_sql_agent(
    task: str,
    entities: dict[str, Any],
    *,
    thread_id: str = "",
) -> dict[str, Any]:
    """Generate and execute SQL for a structured retrieval task."""
    retries = int(get_settings()["retries"]["sql_self_correct"])
    ddl = get_ddl()
    join_hints = get_join_hints()
    domain = get_domain()
    messages = [
        {
            "role": "system",
            "content": SQL_SYSTEM.format(
                ddl=ddl,
                kpi_meta=_kpi_meta(),
                join_hints=join_hints,
                entities=entities,
                task=task,
                **domain.prompt_vars(),
            ),
        },
        {"role": "user", "content": task},
    ]
    sql = ""
    last_err = None
    for attempt in range(retries + 1):
        data = chat_json(
            messages
            if attempt == 0
            else [
                {
                    "role": "system",
                    "content": SQL_FIX_SYSTEM.format(
                        error=last_err,
                        sql=sql,
                        ddl=ddl,
                        **domain.prompt_vars(),
                    ),
                },
                {"role": "user", "content": "Fix the SQL."},
            ],
            tier="worker",
            node="sql_agent",
            thread_id=thread_id,
        )
        sql = (data.get("sql") or "").strip()
        result = sql_safety.execute_safe(sql)
        if not result.get("error"):
            if not result["rows"]:
                fb = _hierarchy_fallback(
                    task, entities, thread_id=thread_id, ddl=ddl
                )
                if fb:
                    return fb
            return {
                "sql": sql,
                "rows": result["rows"],
                "columns": result["columns"],
                "fallback_applied": False,
                "error": None,
                "evidence": f"[SQL] {sql}",
            }
        last_err = result["error"]

    return {
        "sql": sql,
        "rows": [],
        "columns": [],
        "fallback_applied": False,
        "error": last_err,
        "evidence": None,
    }


def _hierarchy_fallback(
    task: str,
    entities: dict[str, Any],
    *,
    thread_id: str,
    ddl: str,
) -> dict[str, Any] | None:
    """If city-level asked, fall back to state (Mumbai → Maharashtra)."""
    assumptions = list(entities.get("assumptions") or [])
    states = entities.get("states") or []
    if not states:
        return {
            "sql": None,
            "rows": [],
            "columns": [],
            "fallback_applied": True,
            "error": (
                "No data at requested granularity; city level is unsupported. "
                "Available geography: region > state."
            ),
            "evidence": None,
            "assumptions": assumptions
            + ["City-level geography is not in the warehouse; use state/region."],
        }

    new_task = (
        f"{task}\nNote: city grain is unsupported. Aggregate at state level for "
        f"states={states}. State-level answer is required."
    )
    data = chat_json(
        [
            {
                "role": "system",
                "content": SQL_SYSTEM.format(
                    ddl=ddl,
                    kpi_meta=_kpi_meta(),
                    join_hints=get_join_hints(),
                    entities=entities,
                    task=new_task,
                    **get_domain().prompt_vars(),
                ),
            },
            {"role": "user", "content": new_task},
        ],
        tier="worker",
        node="sql_agent_fallback",
        thread_id=thread_id,
    )
    sql = (data.get("sql") or "").strip()
    result = sql_safety.execute_safe(sql)
    return {
        "sql": sql,
        "rows": result.get("rows") or [],
        "columns": result.get("columns") or [],
        "fallback_applied": True,
        "error": result.get("error"),
        "evidence": f"[SQL] {sql}" if not result.get("error") else None,
        "assumptions": assumptions
        + [f"Fell back from city to state grain ({', '.join(states)})"],
    }
