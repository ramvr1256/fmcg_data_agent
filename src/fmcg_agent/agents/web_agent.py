"""Web search sub-agent via Tavily (graceful if no key)."""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlparse


def run_web_agent(task: str, *, thread_id: str = "") -> dict[str, Any]:
    key = os.getenv("TAVILY_API_KEY", "").strip()
    if not key:
        return {
            "result": None,
            "evidence": None,
            "citations": [],
            "error": "web search unavailable in this deployment",
        }
    try:
        from tavily import TavilyClient

        client = TavilyClient(api_key=key)
        res = client.search(task, max_results=5)
    except Exception as e:  # noqa: BLE001
        return {
            "result": None,
            "evidence": None,
            "citations": [],
            "error": f"web search failed: {e}",
        }

    items = []
    citations = []
    for r in res.get("results") or []:
        url = r.get("url") or ""
        domain = urlparse(url).netloc
        citations.append({"title": r.get("title"), "url": url, "domain": domain})
        items.append(
            f"- {r.get('title')} [W:{domain}]\n  {r.get('content') or r.get('snippet') or ''}"
        )
    return {
        "result": "\n".join(items) if items else "No web results.",
        "evidence": "; ".join(f"[W:{c['domain']}]" for c in citations),
        "citations": citations,
        "error": None,
    }
