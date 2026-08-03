"""Shared ingest datatypes."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class TextBlock:
    heading_path: list[str]
    text: str
    page: int | None = None


@dataclass
class CanonicalDoc:
    doc_id: str
    source_path: str
    source_type: str  # pdf|md|docx|txt
    title: str
    raw_text: str
    structure: list[TextBlock] = field(default_factory=list)
    content_hash: str = ""
    front_matter: dict[str, Any] = field(default_factory=dict)


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    text: str  # raw chunk for citations
    heading: str
    heading_path: list[str]
    page_start: int | None = None
    page_end: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    context_prefix: str = ""
    contextual_text: str = ""
