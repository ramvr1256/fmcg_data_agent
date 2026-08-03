"""Entity registry resolution tests."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


@pytest.fixture(scope="module", autouse=True)
def ensure_registry():
    path = ROOT / "data" / "entity_registry.json"
    if not path.exists():
        pytest.skip("entity_registry.json missing — run make data first")


def test_alias_aquafiz():
    from fmcg_agent.entity_registry import resolve_query

    ents, assumptions = resolve_query("aquafiz net revenue", use_llm=False)
    assert "AquaFizz" in ents["brands"]
    assert any("AquaFizz" in a for a in assumptions)


def test_kpi_nr():
    from fmcg_agent.entity_registry import resolve_query

    ents, _ = resolve_query("NR in south", use_llm=False)
    assert "net_revenue" in ents["kpis"]
    assert "South" in ents["regions"]


def test_kirana_channel():
    from fmcg_agent.entity_registry import resolve_query

    ents, _ = resolve_query("kirana volume", use_llm=False)
    assert "GT" in ents["channels"]


def test_mumbai_maps_to_maharashtra():
    from fmcg_agent.entity_registry import resolve_query

    ents, assumptions = resolve_query("revenue by city for Mumbai", use_llm=False)
    assert "Maharashtra" in ents["states"]
    assert any("Mumbai" in a or "mumbai" in a.lower() for a in assumptions)


def test_last_not_fuzzy_without_llm():
    from fmcg_agent.entity_registry import resolve_query

    ents, assumptions = resolve_query(
        "aquafiz net revnue last quater in south", use_llm=False
    )
    assert "AquaFizz" in ents["brands"]
    assert "South" in ents["regions"]
    assert "East" not in ents["regions"]
    assert not any("last" in a.lower() for a in assumptions)


def test_llm_gate_only_fuzzies_entity_candidates():
    from fmcg_agent.entity_registry import resolve_query

    def classifier(tokens, query, resolved):
        # Ordinary words must not be candidates; typo KPI may be.
        return [t for t in tokens if t in {"revnue", "aquafiz"}]

    ents, assumptions = resolve_query(
        "aquafiz net revnue last quater in south",
        use_llm=False,
        candidate_classifier=classifier,
    )
    assert "AquaFizz" in ents["brands"]
    assert "South" in ents["regions"]
    assert "East" not in ents["regions"]
    assert "net_revenue" in ents["kpis"]
    assert not any("last" in a.lower() for a in assumptions)


def test_llm_classify_prompt_excludes_last():
    from fmcg_agent.entity_registry import llm_classify_fuzzy_candidates

    with patch(
        "fmcg_agent.llm.chat_json",
        return_value={"candidates": ["revnue"]},
    ) as mocked:
        out = llm_classify_fuzzy_candidates(
            ["revnue", "last", "quater", "net"],
            "aquafiz net revnue last quater in south",
            {"brands": ["AquaFizz"], "regions": ["South"]},
        )
    assert out == ["revnue"]
    assert "last" not in out
    mocked.assert_called_once()
