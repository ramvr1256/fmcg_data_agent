"""Execute planned sub-agents sequentially: sql → rag → web → code."""

from __future__ import annotations

from typing import Any

from fmcg_agent.agents.code_agent import run_code_agent
from fmcg_agent.agents.rag_agent import run_rag_agent
from fmcg_agent.agents.sql_agent import run_sql_agent
from fmcg_agent.agents.web_agent import run_web_agent
from fmcg_agent.progress import step


def run_subagents(state: dict[str, Any]) -> dict[str, Any]:
    plan = state.get("plan") or []
    entities = state.get("resolved_entities") or {}
    thread_id = str(state.get("thread_id") or "")
    results: dict[str, Any] = dict(state.get("sub_results") or {})
    sql_frames: dict[str, list] = {}

    order = {"sql": 0, "rag": 1, "web": 2, "code": 3}
    plan_sorted = sorted(
        enumerate(plan), key=lambda x: (order.get(x[1]["agent"], 9), x[0])
    )
    step(
        "execute",
        f"Plan has {len(plan_sorted)} task(s): "
        + ", ".join(t["agent"] for _, t in plan_sorted),
    )

    for idx, task in plan_sorted:
        agent = task["agent"]
        key = f"{agent}_{idx}"
        if agent == "sql":
            step("sql", f"Querying warehouse — {task.get('task', '')[:120]}")
            out = run_sql_agent(task["task"], entities, thread_id=thread_id)
            results[key] = out
            n = len(out.get("rows") or [])
            step(
                "sql_done",
                f"SQL returned {n} row(s)"
                + (f" err={out['error']}" if out.get("error") else ""),
                rows=n,
            )
            if out.get("rows"):
                sql_frames[key] = out["rows"]
            if out.get("assumptions"):
                entities = {
                    **entities,
                    "assumptions": list(entities.get("assumptions") or [])
                    + out["assumptions"],
                }
        elif agent == "rag":
            step("rag", f"Searching documents — {task.get('task', '')[:120]}")
            results[key] = run_rag_agent(
                task["task"], entities, task.get("filters"), thread_id=thread_id
            )
            cites = results[key].get("citations") or []
            step("rag_done", f"RAG found {len(cites)} citation(s)", citations=len(cites))
        elif agent == "web":
            step("web", f"Calling web search — {task.get('task', '')[:120]}")
            results[key] = run_web_agent(task["task"], thread_id=thread_id)
            if results[key].get("error"):
                step("web_done", f"Web unavailable: {results[key]['error']}")
            else:
                step(
                    "web_done",
                    f"Web returned {len(results[key].get('citations') or [])} hit(s)",
                )
        elif agent == "code":
            step("code", f"Running analytics code — {task.get('task', '')[:120]}")
            deps = task.get("depends_on") or []
            dfs: dict[str, list] = {}
            for d in deps:
                # accept 0, "0", "sql_0"
                raw = str(d).strip()
                if raw.startswith("sql_"):
                    k = raw
                else:
                    try:
                        k = f"sql_{int(raw)}"
                    except ValueError:
                        k = raw
                if k in results and results[k].get("rows"):
                    dfs[k] = results[k]["rows"]
                # also try matching by plan index if agent was sql at that index
                elif isinstance(d, int) or str(d).isdigit():
                    alt = f"sql_{int(d)}"
                    if alt in results and results[alt].get("rows"):
                        dfs[alt] = results[alt]["rows"]
            if not dfs:
                dfs = dict(sql_frames) if sql_frames else {"empty": []}
            # Friendly aliases so code can use dfs['fy26'] style if only one/two frames
            if len(dfs) == 1:
                only = next(iter(dfs.values()))
                dfs = {**dfs, "data": only}
            elif len(dfs) >= 2:
                keys_sorted = sorted(dfs.keys())
                dfs = {
                    **dfs,
                    "data_a": dfs[keys_sorted[0]],
                    "data_b": dfs[keys_sorted[1]],
                }
            results[key] = run_code_agent(task["task"], dfs, thread_id=thread_id)
            if results[key].get("error"):
                step("code_done", f"Code error: {results[key]['error'][:200]}")
            else:
                step("code_done", "Code agent finished")

    assumptions = list(state.get("assumptions") or [])
    for a in entities.get("assumptions") or []:
        if a not in assumptions:
            assumptions.append(a)

    return {
        "sub_results": results,
        "assumptions": assumptions,
        "resolved_entities": entities,
    }
