"""Runtime semantic layer loaded from data/semantic/."""

from fmcg_agent.semantic.layer import (
    get_capability_card,
    get_ddl,
    get_documents_catalog,
    is_agent_ready,
    load_semantic_layer,
)

__all__ = [
    "get_capability_card",
    "get_ddl",
    "get_documents_catalog",
    "is_agent_ready",
    "load_semantic_layer",
]
