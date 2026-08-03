"""Lightweight BM25 index over contextual chunk texts."""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

from fmcg_agent.config import ROOT, get_settings

_TOKEN = re.compile(r"[a-z0-9][a-z0-9\-_./]*", re.I)


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN.findall(text or "")]


class BM25Index:
    """Okapi BM25 over an in-memory corpus; persistable to JSON."""

    def __init__(
        self,
        *,
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self.k1 = k1
        self.b = b
        self.doc_ids: list[str] = []
        self.raw_texts: list[str] = []
        self.metadatas: list[dict[str, Any]] = []
        self._tf: list[Counter[str]] = []
        self._df: Counter[str] = Counter()
        self._doc_len: list[int] = []
        self._avgdl = 0.0
        self._N = 0

    def build(
        self,
        ids: list[str],
        texts: list[str],
        metadatas: list[dict[str, Any]] | None = None,
    ) -> None:
        self.doc_ids = list(ids)
        self.raw_texts = list(texts)
        self.metadatas = list(metadatas or [{} for _ in ids])
        self._tf = []
        self._df = Counter()
        self._doc_len = []
        for text in texts:
            toks = _tokenize(text)
            tf = Counter(toks)
            self._tf.append(tf)
            self._doc_len.append(len(toks))
            for term in tf:
                self._df[term] += 1
        self._N = len(texts)
        self._avgdl = (
            sum(self._doc_len) / self._N if self._N else 0.0
        )

    def search(self, query: str, n: int = 40) -> list[dict[str, Any]]:
        if not self._N:
            return []
        q_terms = _tokenize(query)
        scores = [0.0] * self._N
        for term in q_terms:
            df = self._df.get(term, 0)
            if df == 0:
                continue
            idf = math.log(1 + (self._N - df + 0.5) / (df + 0.5))
            for i, tf in enumerate(self._tf):
                f = tf.get(term, 0)
                if not f:
                    continue
                dl = self._doc_len[i]
                denom = f + self.k1 * (
                    1 - self.b + self.b * dl / (self._avgdl or 1)
                )
                scores[i] += idf * (f * (self.k1 + 1)) / denom
        ranked = sorted(range(self._N), key=lambda i: scores[i], reverse=True)
        out: list[dict[str, Any]] = []
        for i in ranked[:n]:
            if scores[i] <= 0:
                break
            cid = self.doc_ids[i]
            display = self.raw_texts[i]
            try:
                from fmcg_agent.tools.vectorstore import _raw_for_id

                display = _raw_for_id(cid, display)
            except Exception:
                pass
            out.append(
                {
                    "chunk_id": cid,
                    "chunk": display,
                    "metadata": self.metadatas[i],
                    "score": float(scores[i]),
                    "source": "bm25",
                }
            )
        return out

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "k1": self.k1,
            "b": self.b,
            "doc_ids": self.doc_ids,
            "raw_texts": self.raw_texts,
            "metadatas": self.metadatas,
        }
        path.write_text(json.dumps(payload))

    @classmethod
    def load(cls, path: Path) -> BM25Index:
        data = json.loads(path.read_text())
        idx = cls(k1=float(data.get("k1", 1.5)), b=float(data.get("b", 0.75)))
        idx.build(
            data["doc_ids"],
            data["raw_texts"],
            data.get("metadatas"),
        )
        return idx


def bm25_path() -> Path:
    settings = get_settings()
    rel = settings.get("paths", {}).get("bm25", "data/bm25_index.json")
    return ROOT / rel


def build_and_save_bm25(
    ids: list[str],
    texts: list[str],
    metadatas: list[dict[str, Any]],
) -> BM25Index:
    idx = BM25Index()
    idx.build(ids, texts, metadatas)
    idx.save(bm25_path())
    return idx


_cached: BM25Index | None = None


def get_bm25() -> BM25Index | None:
    global _cached
    path = bm25_path()
    if not path.exists():
        return None
    if _cached is None:
        _cached = BM25Index.load(path)
    return _cached


def clear_bm25_cache() -> None:
    global _cached
    _cached = None
