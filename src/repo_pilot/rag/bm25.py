"""轻量 Okapi BM25（稀疏索引，无额外依赖）。"""

from __future__ import annotations

import math
import pickle
import re
from collections import Counter
from pathlib import Path
from typing import Iterable


_TOKEN_RE = re.compile(r"[a-z0-9_]+|[\u4e00-\u9fff]+", re.IGNORECASE)


def tokenize(text: str) -> list[str]:
    """英文按词；中文按字 + 二元组，避免『进程调度』整词无法命中『进程』。"""
    tokens: list[str] = []
    for m in _TOKEN_RE.finditer(text or ""):
        piece = m.group(0).lower()
        if re.match(r"^[a-z0-9_]+$", piece):
            tokens.append(piece)
            continue
        tokens.extend(list(piece))
        tokens.extend(piece[i : i + 2] for i in range(len(piece) - 1))
    return tokens


class BM25Index:
    """Okapi BM25 over a fixed corpus of documents."""

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.doc_tokens: list[list[str]] = []
        self.doc_len: list[int] = []
        self.avgdl = 0.0
        self.df: Counter[str] = Counter()
        self.N = 0
        self.ids: list[str] = []

    def fit(self, docs: list[str], ids: list[str] | None = None) -> "BM25Index":
        self.doc_tokens = [tokenize(d) for d in docs]
        self.doc_len = [len(t) for t in self.doc_tokens]
        self.N = len(self.doc_tokens)
        self.avgdl = (sum(self.doc_len) / self.N) if self.N else 0.0
        self.df = Counter()
        for toks in self.doc_tokens:
            for t in set(toks):
                self.df[t] += 1
        self.ids = list(ids) if ids is not None else [str(i) for i in range(self.N)]
        return self

    def _idf(self, term: str) -> float:
        # Robertson–Sparck Jones IDF with +0.5 smoothing
        n = self.df.get(term, 0)
        return math.log(1 + (self.N - n + 0.5) / (n + 0.5))

    def score(self, query: str, doc_idx: int) -> float:
        q_tokens = tokenize(query)
        if not q_tokens or self.N == 0:
            return 0.0
        toks = self.doc_tokens[doc_idx]
        tf = Counter(toks)
        dl = self.doc_len[doc_idx] or 1
        score = 0.0
        for term in q_tokens:
            if term not in tf:
                continue
            freq = tf[term]
            idf = self._idf(term)
            denom = freq + self.k1 * (1 - self.b + self.b * dl / (self.avgdl or 1))
            score += idf * (freq * (self.k1 + 1)) / denom
        return score

    def search(self, query: str, top_k: int = 10) -> list[tuple[str, float]]:
        if self.N == 0:
            return []
        scored = [(self.ids[i], self.score(query, i)) for i in range(self.N)]
        scored.sort(key=lambda x: x[1], reverse=True)
        return [(i, s) for i, s in scored[:top_k] if s > 0]

    def save(self, path: Path | str) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as f:
            pickle.dump(
                {
                    "k1": self.k1,
                    "b": self.b,
                    "doc_tokens": self.doc_tokens,
                    "doc_len": self.doc_len,
                    "avgdl": self.avgdl,
                    "df": self.df,
                    "N": self.N,
                    "ids": self.ids,
                },
                f,
            )

    @classmethod
    def load(cls, path: Path | str) -> "BM25Index":
        with Path(path).open("rb") as f:
            data = pickle.load(f)
        obj = cls(k1=data["k1"], b=data["b"])
        obj.doc_tokens = data["doc_tokens"]
        obj.doc_len = data["doc_len"]
        obj.avgdl = data["avgdl"]
        obj.df = data["df"]
        obj.N = data["N"]
        obj.ids = data["ids"]
        return obj


def rrf_fuse(
    ranked_lists: Iterable[list[tuple[str, float]]],
    *,
    k: int = 60,
    weights: list[float] | None = None,
) -> list[tuple[str, float]]:
    """Reciprocal Rank Fusion across multiple ranked id lists."""
    lists = list(ranked_lists)
    if not lists:
        return []
    if weights is None:
        weights = [1.0] * len(lists)
    scores: dict[str, float] = {}
    for w, ranked in zip(weights, lists):
        for rank, (doc_id, _s) in enumerate(ranked, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + w * (1.0 / (k + rank))
    return sorted(scores.items(), key=lambda x: x[1], reverse=True)
