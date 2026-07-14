"""FAISS 索引构建与加载。"""

from __future__ import annotations

import json
from typing import Any

import faiss
import numpy as np

from repo_pilot.config import FAISS_PATH, META_PATH
from repo_pilot.rag.embedder import TfidfEmbedder, create_embedder, embedder_path_prefix
from repo_pilot.rag.faiss_io import read_index as faiss_read_index
from repo_pilot.rag.faiss_io import write_index as faiss_write_index
from repo_pilot.subject_paths import (
    subject_embedder_prefix,
    subject_faiss,
    subject_index_dir,
    subject_meta,
)


def _build_index_at(
    chunks: list[dict[str, Any]],
    faiss_path,
    meta_path,
    embed_prefix: str,
) -> None:
    texts = [c["text"] for c in chunks]
    embedder = create_embedder()
    embedder.fit(texts)
    vectors = embedder.encode(texts)
    dim = vectors.shape[1]
    index = faiss.IndexFlatIP(dim)
    faiss.normalize_L2(vectors)
    index.add(vectors)

    faiss_path.parent.mkdir(parents=True, exist_ok=True)
    faiss_write_index(index, faiss_path)
    embedder.save(embed_prefix)

    meta = [
        {
            "chunk_id": c["chunk_id"],
            "source_path": c["source_path"],
            "text": c["text"],
            **{k: c[k] for k in ("page", "doc_type") if k in c},
        }
        for c in chunks
    ]
    meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")


def build_index(chunks: list[dict[str, Any]]) -> None:
    _build_index_at(chunks, FAISS_PATH, META_PATH, embedder_path_prefix())


def build_subject_index(subject: str, chunks: list[dict[str, Any]]) -> None:
    _build_index_at(
        chunks,
        subject_faiss(subject),
        subject_meta(subject),
        subject_embedder_prefix(subject),
    )


class VectorIndex:
    def __init__(self, faiss_path=FAISS_PATH, meta_path=META_PATH, embed_prefix: str | None = None) -> None:
        self.index = faiss_read_index(faiss_path)
        self.meta: list[dict] = json.loads(meta_path.read_text(encoding="utf-8"))
        prefix = embed_prefix or embedder_path_prefix()
        tfidf = faiss_path.parent / "embedder_tfidf.pkl"
        if tfidf.exists():
            self.embedder = TfidfEmbedder.load(prefix)
        else:
            from repo_pilot.rag.embedder import SentenceTransformerEmbedder

            self.embedder = SentenceTransformerEmbedder.load(prefix)

    def search_vectors(self, query: str, top_k: int = 5) -> list[tuple[dict, float]]:
        qv = self.embedder.encode([query])
        faiss.normalize_L2(qv)
        scores, indices = self.index.search(qv, top_k)
        results: list[tuple[dict, float]] = []
        for score, idx in zip(scores[0], indices[0]):
            if idx < 0:
                continue
            results.append((self.meta[idx], float(score)))
        return results


def load_subject_index(subject: str) -> VectorIndex | None:
    fp, mp = subject_faiss(subject), subject_meta(subject)
    if not fp.exists() or not mp.exists():
        return None
    return VectorIndex(fp, mp, subject_embedder_prefix(subject))
