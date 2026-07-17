"""FAISS / BM25 / 层级 parent 索引构建与加载。"""

from __future__ import annotations

import json
from typing import Any

import faiss
import numpy as np

from repo_pilot.config import FAISS_PATH, INDEX_DIR, META_PATH
from repo_pilot.rag.bm25 import BM25Index
from repo_pilot.rag.embedder import TfidfEmbedder, create_embedder, embedder_path_prefix
from repo_pilot.rag.faiss_io import read_index as faiss_read_index
from repo_pilot.rag.faiss_io import write_index as faiss_write_index
from repo_pilot.rag.hierarchy import annotate_chunks_with_parents, build_parents
from repo_pilot.subject_paths import (
    subject_bm25,
    subject_bm25_parents,
    subject_embedder_prefix,
    subject_faiss,
    subject_index_dir,
    subject_meta,
    subject_parent_embedder_prefix,
    subject_parent_faiss,
    subject_parent_meta,
    subject_parents,
)


def _write_dense(texts: list[str], faiss_path, embed_prefix: str, embedder=None):
    embedder = embedder or create_embedder()
    embedder.fit(texts)
    vectors = embedder.encode(texts)
    dim = vectors.shape[1]
    index = faiss.IndexFlatIP(dim)
    faiss.normalize_L2(vectors)
    index.add(vectors)
    faiss_path.parent.mkdir(parents=True, exist_ok=True)
    faiss_write_index(index, faiss_path)
    embedder.save(embed_prefix)
    return embedder


def _build_index_at(
    chunks: list[dict[str, Any]],
    faiss_path,
    meta_path,
    embed_prefix: str,
    *,
    bm25_path=None,
    parents_path=None,
    parent_faiss_path=None,
    parent_meta_path=None,
    parent_embed_prefix: str | None = None,
    parent_bm25_path=None,
) -> None:
    chunks = annotate_chunks_with_parents(chunks)
    texts = [c["text"] for c in chunks]
    _write_dense(texts, faiss_path, embed_prefix)

    meta = [
        {
            "chunk_id": c["chunk_id"],
            "source_path": c["source_path"],
            "text": c["text"],
            "parent_id": c.get("parent_id"),
            **{k: c[k] for k in ("page", "doc_type", "title") if k in c},
        }
        for c in chunks
    ]
    meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")

    if bm25_path is not None:
        BM25Index().fit(texts, ids=[c["chunk_id"] for c in chunks]).save(bm25_path)

    parents = build_parents(chunks)
    if parents_path is not None:
        parents_path.write_text(json.dumps(parents, ensure_ascii=False), encoding="utf-8")

    if parents and parent_faiss_path is not None and parent_meta_path is not None:
        p_texts = [p["text"] for p in parents]
        p_prefix = parent_embed_prefix or str(faiss_path.parent / "embedder_parent")
        _write_dense(p_texts, parent_faiss_path, p_prefix)
        parent_meta_path.write_text(
            json.dumps(
                [
                    {
                        "parent_id": p["parent_id"],
                        "source_path": p["source_path"],
                        "text": p["text"],
                        "title": p.get("title", ""),
                        "child_ids": p.get("child_ids", []),
                        **{k: p[k] for k in ("page", "doc_type") if k in p},
                    }
                    for p in parents
                ],
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        if parent_bm25_path is not None:
            BM25Index().fit(p_texts, ids=[p["parent_id"] for p in parents]).save(parent_bm25_path)


def build_index(chunks: list[dict[str, Any]]) -> None:
    idx = INDEX_DIR
    idx.mkdir(parents=True, exist_ok=True)
    _build_index_at(
        chunks,
        FAISS_PATH,
        META_PATH,
        embedder_path_prefix(),
        bm25_path=idx / "bm25_children.pkl",
        parents_path=idx / "parents.json",
        parent_faiss_path=idx / "faiss_parents.index",
        parent_meta_path=idx / "parents_meta.json",
        parent_embed_prefix=str(idx / "embedder_parent"),
        parent_bm25_path=idx / "bm25_parents.pkl",
    )


def build_subject_index(subject: str, chunks: list[dict[str, Any]]) -> None:
    subject_index_dir(subject).mkdir(parents=True, exist_ok=True)
    _build_index_at(
        chunks,
        subject_faiss(subject),
        subject_meta(subject),
        subject_embedder_prefix(subject),
        bm25_path=subject_bm25(subject),
        parents_path=subject_parents(subject),
        parent_faiss_path=subject_parent_faiss(subject),
        parent_meta_path=subject_parent_meta(subject),
        parent_embed_prefix=subject_parent_embedder_prefix(subject),
        parent_bm25_path=subject_bm25_parents(subject),
    )


class VectorIndex:
    def __init__(self, faiss_path=FAISS_PATH, meta_path=META_PATH, embed_prefix: str | None = None) -> None:
        self.faiss_path = faiss_path
        self.index = faiss_read_index(faiss_path)
        self.meta: list[dict] = json.loads(meta_path.read_text(encoding="utf-8"))
        self._id_to_meta = {m["chunk_id"]: m for m in self.meta if "chunk_id" in m}
        # parent meta 可能用 parent_id
        for m in self.meta:
            if "parent_id" in m and "chunk_id" not in m:
                self._id_to_meta[m["parent_id"]] = m
        prefix = embed_prefix or embedder_path_prefix()
        tfidf = faiss_path.parent / "embedder_tfidf.pkl"
        # parent 索引用 embedder_parent_tfidf.pkl
        parent_tfidf = faiss_path.parent / "embedder_parent_tfidf.pkl"
        if "parent" in str(faiss_path.name) or "parents" in str(faiss_path.name):
            if parent_tfidf.exists() or (faiss_path.parent / "embedder_parent_tfidf.pkl").exists():
                self.embedder = TfidfEmbedder.load(str(faiss_path.parent / "embedder_parent"))
            elif tfidf.exists():
                self.embedder = TfidfEmbedder.load(prefix)
            else:
                from repo_pilot.rag.embedder import SentenceTransformerEmbedder

                self.embedder = SentenceTransformerEmbedder.load(prefix)
        elif tfidf.exists():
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

    def get(self, doc_id: str) -> dict | None:
        return self._id_to_meta.get(doc_id)


def load_subject_index(subject: str) -> VectorIndex | None:
    fp, mp = subject_faiss(subject), subject_meta(subject)
    if not fp.exists() or not mp.exists():
        return None
    return VectorIndex(fp, mp, subject_embedder_prefix(subject))


def load_subject_parent_index(subject: str) -> VectorIndex | None:
    fp, mp = subject_parent_faiss(subject), subject_parent_meta(subject)
    if not fp.exists() or not mp.exists():
        return None
    return VectorIndex(fp, mp, subject_parent_embedder_prefix(subject))


def load_subject_bm25(subject: str) -> BM25Index | None:
    path = subject_bm25(subject)
    if not path.exists():
        return None
    return BM25Index.load(path)


def load_subject_parent_bm25(subject: str) -> BM25Index | None:
    path = subject_bm25_parents(subject)
    if not path.exists():
        return None
    return BM25Index.load(path)


def load_subject_parents_map(subject: str) -> dict[str, dict]:
    path = subject_parents(subject)
    if not path.exists():
        return {}
    parents = json.loads(path.read_text(encoding="utf-8"))
    return {p["parent_id"]: p for p in parents}
