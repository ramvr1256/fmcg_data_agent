"""Discover inbox files and compute content hashes."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

CSV_EXT = {".csv"}
DOC_EXT = {".md", ".markdown", ".pdf", ".docx", ".txt"}
HINT_NAMES = {"domain.yaml", "domain.yml"}
SKIP_DIR_NAMES = {"ingest", "semantic", ".git", "__pycache__", "chroma", "runs"}


@dataclass
class InboxInventory:
    csvs: list[Path]
    docs: list[Path]
    domain_yaml: Path | None
    root: Path


def content_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()[:16]


def sanitize_table_name(path: Path) -> str:
    name = path.stem.lower()
    name = re.sub(r"[^a-z0-9_]+", "_", name).strip("_")
    if not name or name[0].isdigit():
        name = f"t_{name}"
    return name[:64]


def _should_skip(path: Path, root: Path) -> bool:
    try:
        rel_parts = path.relative_to(root).parts
    except ValueError:
        rel_parts = path.parts
    if any(p in SKIP_DIR_NAMES for p in rel_parts[:-1]):
        return True
    # when scanning repo data/, ignore generate scripts siblings already filtered by ext
    if path.name in {
        "chunk_store.json",
        "entity_registry.json",
        "ingest_report.md",
        "README.md",
        "README.txt",
    }:
        return True
    return False



def discover_inbox(root: Path) -> InboxInventory:
    root = root.resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Inbox directory not found: {root}")

    csvs: list[Path] = []
    docs: list[Path] = []
    domain_yaml: Path | None = None

    # Special-case repo data/: only raw CSVs + documents/ (avoid double-counting)
    raw_dir = root / "raw"
    docs_dir = root / "documents"
    if raw_dir.is_dir() or docs_dir.is_dir():
        if raw_dir.is_dir():
            csvs.extend(sorted(raw_dir.glob("*.csv")))
        if docs_dir.is_dir():
            for path in sorted(docs_dir.iterdir()):
                if not path.is_file():
                    continue
                if path.name.startswith("DOC-") and path.suffix.lower() == ".md":
                    # skip ingest-normalized copies sitting beside originals
                    continue
                if path.name in HINT_NAMES:
                    domain_yaml = path
                    continue
                if _should_skip(path, root):
                    continue
                if path.suffix.lower() in DOC_EXT:
                    docs.append(path)
        for path in root.glob("domain.y*ml"):
            domain_yaml = path
        return InboxInventory(csvs=csvs, docs=docs, domain_yaml=domain_yaml, root=root)

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.name.startswith("."):
            continue
        if _should_skip(path, root):
            continue
        if path.name in HINT_NAMES:
            domain_yaml = path
            continue
        ext = path.suffix.lower()
        if ext in CSV_EXT:
            csvs.append(path)
        elif ext in DOC_EXT:
            docs.append(path)

    return InboxInventory(csvs=csvs, docs=docs, domain_yaml=domain_yaml, root=root)



def list_dataset_dirs(inbox: Path) -> list[Path]:
    """Immediate subfolders of inbox/ that look like datasets."""
    if not inbox.is_dir():
        return []
    out: list[Path] = []
    for p in sorted(inbox.iterdir()):
        if not p.is_dir() or p.name.startswith("."):
            continue
        if p.name in SKIP_DIR_NAMES:
            continue
        inv = discover_inbox(p)
        if inv.csvs or inv.docs:
            out.append(p)
    return out


def default_inbox_candidates(repo_root: Path) -> Path:
    """Prefer a single inbox/<dataset>/; else data/; never silently mix datasets."""
    inbox = repo_root / "inbox"
    if inbox.is_dir():
        datasets = list_dataset_dirs(inbox)
        if len(datasets) == 1:
            return datasets[0]
        if len(datasets) > 1:
            # Caller should require explicit DIR=./inbox/<name>
            return inbox
        try:
            inv = discover_inbox(inbox)
            if inv.csvs or inv.docs:
                return inbox
        except FileNotFoundError:
            pass
    data = repo_root / "data"
    if (data / "raw").is_dir() or (data / "documents").is_dir():
        return data
    return inbox
