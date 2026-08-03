"""Extract PDF / DOCX / MD / TXT into canonical document records."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from fmcg_agent.ingest.discover import content_hash
from fmcg_agent.ingest.types import CanonicalDoc, TextBlock


def _parse_front_matter(text: str) -> tuple[dict[str, Any], str]:
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    meta: dict[str, Any] = {}
    for line in parts[1].strip().splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if v.startswith("[") and v.endswith("]"):
            inner = v[1:-1].strip()
            meta[k] = [x.strip().strip("\"'") for x in inner.split(",") if x.strip()]
        else:
            meta[k] = v.strip().strip("\"'")
    return meta, parts[2].strip()


def _doc_id_from_path(path: Path, meta: dict[str, Any]) -> str:
    if meta.get("doc_id"):
        return str(meta["doc_id"])
    stem = re.sub(r"[^A-Za-z0-9]+", "_", path.stem).strip("_").upper()
    return f"DOC-{stem[:40]}"


def _title_from(meta: dict[str, Any], path: Path, body: str) -> str:
    if meta.get("title"):
        return str(meta["title"]).strip("\"'")
    for line in body.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return path.stem.replace("_", " ").title()


def extract_markdown(path: Path) -> CanonicalDoc:
    text = path.read_text(encoding="utf-8", errors="replace")
    meta, body = _parse_front_matter(text)
    structure: list[TextBlock] = []
    sections = re.split(r"(?m)^(#{1,3} .+)$", body)
    path_stack: list[str] = []
    if sections and sections[0].strip():
        structure.append(
            TextBlock(heading_path=["Intro"], text=sections[0].strip())
        )
    i = 1
    while i < len(sections):
        heading_line = sections[i]
        content = sections[i + 1].strip() if i + 1 < len(sections) else ""
        level = len(heading_line) - len(heading_line.lstrip("#"))
        heading = heading_line.lstrip("# ").strip()
        path_stack = path_stack[: max(0, level - 1)]
        path_stack.append(heading)
        if content:
            structure.append(
                TextBlock(heading_path=list(path_stack), text=content)
            )
        i += 2
    return CanonicalDoc(
        doc_id=_doc_id_from_path(path, meta),
        source_path=str(path),
        source_type="md",
        title=_title_from(meta, path, body),
        raw_text=body,
        structure=structure or [TextBlock(heading_path=["Body"], text=body)],
        content_hash=content_hash(path),
        front_matter=meta,
    )


def extract_txt(path: Path) -> CanonicalDoc:
    text = path.read_text(encoding="utf-8", errors="replace")
    return CanonicalDoc(
        doc_id=_doc_id_from_path(path, {}),
        source_path=str(path),
        source_type="txt",
        title=path.stem.replace("_", " ").title(),
        raw_text=text,
        structure=[TextBlock(heading_path=["Body"], text=text)],
        content_hash=content_hash(path),
    )


def extract_docx(path: Path) -> CanonicalDoc:
    try:
        from docx import Document  # type: ignore
    except ImportError as e:
        raise ImportError(
            "python-docx is required for .docx ingest. pip install python-docx"
        ) from e

    document = Document(str(path))
    structure: list[TextBlock] = []
    path_stack: list[str] = []
    buf: list[str] = []

    def flush() -> None:
        nonlocal buf
        text = "\n".join(buf).strip()
        if text:
            structure.append(
                TextBlock(
                    heading_path=list(path_stack) or ["Body"],
                    text=text,
                )
            )
        buf = []

    for para in document.paragraphs:
        style = (para.style.name or "") if para.style else ""
        text = (para.text or "").strip()
        if not text:
            continue
        if style.startswith("Heading"):
            flush()
            try:
                level = int(style.split()[-1])
            except ValueError:
                level = 1
            path_stack = path_stack[: max(0, level - 1)]
            path_stack.append(text)
        else:
            buf.append(text)
    flush()

    raw = "\n\n".join(
        (" > ".join(b.heading_path) + "\n" + b.text) for b in structure
    )
    return CanonicalDoc(
        doc_id=_doc_id_from_path(path, {}),
        source_path=str(path),
        source_type="docx",
        title=path_stack[0] if path_stack else path.stem.replace("_", " ").title(),
        raw_text=raw,
        structure=structure or [TextBlock(heading_path=["Body"], text=raw)],
        content_hash=content_hash(path),
    )


def extract_pdf(path: Path) -> CanonicalDoc:
    """Extract PDF text with page markers. Uses pypdf."""
    try:
        from pypdf import PdfReader  # type: ignore
    except ImportError as e:
        raise ImportError(
            "pypdf is required for .pdf ingest. pip install pypdf"
        ) from e

    reader = PdfReader(str(path))
    structure: list[TextBlock] = []
    pages_text: list[str] = []
    low_quality = False
    for i, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if not text:
            low_quality = True
            continue
        pages_text.append(text)
        structure.append(
            TextBlock(heading_path=[f"Page {i}"], text=text, page=i)
        )

    raw = "\n\n".join(pages_text)
    meta: dict[str, Any] = {}
    if low_quality and not raw.strip():
        meta["extract_warning"] = "image_only_or_empty_pdf"
    elif low_quality:
        meta["extract_warning"] = "some_pages_empty_possible_scan"

    title = path.stem.replace("_", " ").title()
    if reader.metadata and reader.metadata.title:
        title = str(reader.metadata.title)

    return CanonicalDoc(
        doc_id=_doc_id_from_path(path, {}),
        source_path=str(path),
        source_type="pdf",
        title=title,
        raw_text=raw,
        structure=structure
        or [TextBlock(heading_path=["Body"], text=raw or "[empty extract]")],
        content_hash=content_hash(path),
        front_matter=meta,
    )


def extract_document(path: Path) -> CanonicalDoc:
    ext = path.suffix.lower()
    if ext in {".md", ".markdown"}:
        return extract_markdown(path)
    if ext == ".txt":
        return extract_txt(path)
    if ext == ".docx":
        return extract_docx(path)
    if ext == ".pdf":
        return extract_pdf(path)
    raise ValueError(f"Unsupported document type: {path}")


def persist_normalized(doc: CanonicalDoc, out_dir: Path) -> Path:
    """Write a normalized markdown copy for inspection / fallback indexing."""
    out_dir.mkdir(parents=True, exist_ok=True)
    fm = doc.front_matter or {}
    brands = fm.get("brands", [])
    regions = fm.get("regions", [])
    tags = fm.get("tags", [])
    if isinstance(brands, str):
        brands = [brands]
    if isinstance(regions, str):
        regions = [regions]
    if isinstance(tags, str):
        tags = [tags]

    lines = [
        "---",
        f"doc_id: {doc.doc_id}",
        f'title: "{doc.title}"',
        f"doc_type: {fm.get('doc_type', 'document')}",
        f"brands: [{', '.join(brands)}]",
        f"regions: [{', '.join(regions)}]",
        f"period_start: {fm.get('period_start', '')}",
        f"period_end: {fm.get('period_end', '')}",
        f"published: {fm.get('published', '')}",
        f"tags: [{', '.join(tags)}]",
        f"source_type: {doc.source_type}",
        f"source_path: {doc.source_path}",
        "---",
        "",
        f"# {doc.title}",
        "",
    ]
    for block in doc.structure:
        heading = block.heading_path[-1] if block.heading_path else "Section"
        lines.append(f"## {heading}")
        lines.append("")
        lines.append(block.text)
        lines.append("")

    # stable filename from doc_id
    safe = re.sub(r"[^A-Za-z0-9_\-]+", "_", doc.doc_id)
    out = out_dir / f"{safe}.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    return out
