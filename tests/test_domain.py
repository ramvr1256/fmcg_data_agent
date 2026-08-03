"""Domain context resolves to FMCG pack without ingest artifacts."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fmcg_agent.domain import FMCG_FAMILY, clear_domain_cache, get_domain


def test_fmcg_when_no_ingest(monkeypatch):
    clear_domain_cache()
    monkeypatch.setattr(
        "fmcg_agent.domain._has_ingest_artifacts", lambda: False
    )
    monkeypatch.setattr("fmcg_agent.domain._entities_from_semantic", lambda: [])
    monkeypatch.setattr("fmcg_agent.domain._candidate_domain_files", lambda: [])
    clear_domain_cache()
    ctx = get_domain()
    assert ctx.family == FMCG_FAMILY
    assert "domain_name" in ctx.prompt_vars()
    assert ctx.sql_guardrails
