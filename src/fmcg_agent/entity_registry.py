"""Entity alias / abbreviation / fuzzy resolution.

Pipeline:
1. Exact + alias match (deterministic).
2. Ask the router LLM which leftover tokens are entity candidates (typos/abbrevs).
3. Fuzzy-match ONLY those candidates — never ordinary words like "last".
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Callable

from rapidfuzz import fuzz, process

from fmcg_agent.config import resolve_path

CandidateClassifier = Callable[[list[str], str, dict[str, list[str]]], list[str]]


@dataclass
class Match:
    canonical: str
    type: str
    score: float
    matched_alias: str


@lru_cache(maxsize=1)
def load_registry() -> list[dict[str, Any]]:
    path = resolve_path("entity_registry")
    if not path.exists():
        return []
    return json.loads(path.read_text())


def _alias_index() -> dict[str, tuple[str, str]]:
    """Lowercase alias/canonical -> (canonical, type)."""
    idx: dict[str, tuple[str, str]] = {}
    for row in load_registry():
        idx[row["canonical"].lower()] = (row["canonical"], row["type"])
        for alias in row.get("aliases", []):
            idx[str(alias).lower()] = (row["canonical"], row["type"])
    return idx


def _empty_found() -> dict[str, list[str]]:
    return {
        "brands": [],
        "skus": [],
        "regions": [],
        "states": [],
        "channels": [],
        "kpis": [],
    }


_TYPE_MAP = {
    "brand": "brands",
    "sku": "skus",
    "region": "regions",
    "state": "states",
    "channel": "channels",
    "kpi": "kpis",
}


def resolve_token_exact(token: str) -> Match | None:
    """Exact / alias lookup only (no fuzzy)."""
    key = token.strip().lower()
    if not key:
        return None
    idx = _alias_index()
    if key in idx:
        canonical, typ = idx[key]
        return Match(canonical, typ, 100.0, key)
    return None


def fuzzy_resolve_token(token: str, threshold: int = 90) -> Match | None:
    """Fuzzy-match one token that was already classified as an entity candidate."""
    key = token.strip().lower()
    if not key or len(key) < 3:
        return None
    # Prefer exact if somehow still present
    exact = resolve_token_exact(key)
    if exact:
        return exact
    idx = _alias_index()
    hit = process.extractOne(key, list(idx.keys()), scorer=fuzz.WRatio)
    if hit and hit[1] >= threshold:
        canonical, typ = idx[hit[0]]
        return Match(canonical, typ, float(hit[1]), hit[0])
    return None


# Back-compat name used in older call sites/tests
def resolve_token(token: str, threshold: int = 90) -> Match | None:
    exact = resolve_token_exact(token)
    if exact:
        return exact
    return fuzzy_resolve_token(token, threshold=threshold)


def llm_classify_fuzzy_candidates(
    tokens: list[str],
    query: str,
    resolved: dict[str, list[str]],
    *,
    thread_id: str = "",
) -> list[str]:
    """Ask the router model which leftover tokens should be fuzzy-matched."""
    if not tokens:
        return []
    from fmcg_agent.domain import get_domain
    from fmcg_agent.llm import chat_json
    from fmcg_agent.prompts import TOKEN_FUZZY_CANDIDATE_SYSTEM

    try:
        data = chat_json(
            [
                {
                    "role": "system",
                    "content": TOKEN_FUZZY_CANDIDATE_SYSTEM.format(
                        query=query,
                        resolved={k: v for k, v in resolved.items() if v},
                        tokens=tokens,
                        **get_domain().prompt_vars(),
                    ),
                },
                {"role": "user", "content": "Return candidates JSON only."},
            ],
            tier="router",
            node="entity_fuzzy_gate",
            thread_id=thread_id,
            max_tokens=256,
        )
    except Exception:
        return []

    raw = data.get("candidates") or []
    allowed = {t.lower() for t in tokens}
    out: list[str] = []
    for t in raw:
        if not isinstance(t, str):
            continue
        key = t.strip().lower()
        if key in allowed and key not in out:
            out.append(key)
    return out


def resolve_query(
    text: str,
    *,
    use_llm: bool = True,
    thread_id: str = "",
    candidate_classifier: CandidateClassifier | None = None,
) -> tuple[dict[str, list[str]], list[str]]:
    """Find entities in text.

    1) Exact/alias match.
    2) Classify leftover tokens (LLM by default) as entity candidates vs ordinary words.
    3) Fuzzy-match candidates only.
    """
    found = _empty_found()
    assumptions: list[str] = []

    aliases = sorted(_alias_index().keys(), key=len, reverse=True)
    remaining = text.lower()
    for alias in aliases:
        if len(alias) < 2:
            continue
        pattern = r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])"
        if re.search(pattern, remaining):
            canonical, typ = _alias_index()[alias]
            bucket = _TYPE_MAP[typ]
            if canonical not in found[bucket]:
                found[bucket].append(canonical)
                if alias != canonical.lower():
                    assumptions.append(f"Interpreted '{alias}' as {canonical}")
            remaining = re.sub(pattern, " ", remaining)

    leftovers = re.findall(r"[a-zA-Z][a-zA-Z0-9\-]{2,}", remaining)
    # de-dupe preserve order
    seen: set[str] = set()
    leftovers_unique: list[str] = []
    for tok in leftovers:
        key = tok.lower()
        if key not in seen:
            seen.add(key)
            leftovers_unique.append(key)

    if not leftovers_unique:
        return found, assumptions

    if candidate_classifier is not None:
        candidates = candidate_classifier(leftovers_unique, text, found)
    elif use_llm:
        candidates = llm_classify_fuzzy_candidates(
            leftovers_unique, text, found, thread_id=thread_id
        )
    else:
        # Offline / unit-test path: no fuzzy without an explicit classifier
        candidates = []

    for tok in candidates:
        m = fuzzy_resolve_token(tok, threshold=90)
        if not m:
            continue
        bucket = _TYPE_MAP[m.type]
        if m.canonical not in found[bucket]:
            found[bucket].append(m.canonical)
            if m.score < 100:
                assumptions.append(f"Interpreted '{tok}' as {m.canonical}")
    return found, assumptions
