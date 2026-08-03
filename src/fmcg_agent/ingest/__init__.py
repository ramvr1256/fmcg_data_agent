"""Drop-folder ingestion: raw inbox → warehouse + docs + semantic layer."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["run_ingest"]


def run_ingest(*args: Any, **kwargs: Any):
    from fmcg_agent.ingest.pipeline import run_ingest as _run

    return _run(*args, **kwargs)
