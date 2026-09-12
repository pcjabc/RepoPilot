"""FAISS 索引构建与加载（child chunk + parent 层级）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import faiss

from repo_pilot.config import FAISS_PATH, META_PATH
from repo_pilot.rag.embedder import TfidfEmbedder, create_embedder, embedder_path_prefix
from repo_pilot.rag.faiss_io import read_index as faiss_read_index
from repo_pilot.rag.faiss_io import write_index as faiss_write_index
from repo_pilot.rag.hierarchy import annotate_chunks_with_parents, build_parents
from repo_pilot.subject_paths import (
    subject_embedder_prefix,
    subject_faiss,
    subject_meta,
    subject_parent_embedder_prefix,
    subject_parent_faiss,
    subject_parent_meta,
)


def _build_index_at(
    chunks: list[dict[str, Any]],
    faiss_path,
    meta_path,
    embed_prefix: str,
    *,
    id_field: str = "chunk_id",
) -> None:
    texts = [c["text"] for c in chunks]
    embedder = create_embedder()
    embedder.fit(texts)
    vectors = embedder.encode(texts)
    dim = vectors.shape[1]
    index = faiss.IndexFlatIP(dim)
    faiss.normalize_L2(vectors)
    index.add(vectors)

    Path(faiss_path).parent.mkdir(parents=True, exist_ok=True)
    faiss_write_index(index, faiss_path)
    embedder.save(embed_prefix)

    meta = []
    for c in chunks:
        row: dict[str, Any] = {
            "chunk_id": c.get(id_field) or c.get("chunk_id") or c.get("parent_id"),
            "source_path": c.get("source_path", ""),
            "text": c.get("text", ""),
        }
        for k in ("page", "doc_type", "parent_id", "title", "child_ids", "document_hash", "index_version"):
            if k in c and c[k] is not None:
                row[k] = c[k]
        if id_field == "parent_id":
            row["parent_id"] = c.get("parent_id")
            row["chunk_id"] = c.get("parent_id")
        meta.append(row)
    Path(meta_path).write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")


def build_index(chunks: list[dict[str, Any]]) -> None:
    annotated = annotate_chunks_with_parents(chunks)
    _build_index_at(annotated, FAISS_PATH, META_PATH, embedder_path_prefix())


def build_subject_index(subject: str, chunks: list[dict[str, Any]]) -> None:
    """构建 child 向量索引 + parent 层级索引。"""
    annotated = annotate_chunks_with_parents(chunks)
    _build_index_at(
        annotated,
        subject_faiss(subject),
        subject_meta(subject),
        subject_embedder_prefix(subject),
    )
    parents = build_parents(annotated)
    if parents:
        _build_index_at(
            parents,
            subject_parent_faiss(subject),
            subject_parent_meta(subject),
            subject_parent_embedder_prefix(subject),
            id_field="parent_id",
        )


class VectorIndex:
    def __init__(
        self,
        faiss_path=FAISS_PATH,
        meta_path=META_PATH,
        embed_prefix: str | None = None,
    ) -> None:
        self.faiss_path = Path(faiss_path)
        self.index = faiss_read_index(faiss_path)
        self.meta: list[dict] = json.loads(Path(meta_path).read_text(encoding="utf-8"))
        prefix = embed_prefix or embedder_path_prefix()
        parent_tfidf = self.faiss_path.parent / "parent_embedder_tfidf.pkl"
        child_tfidf = self.faiss_path.parent / "embedder_tfidf.pkl"
        if "parent" in self.faiss_path.name and parent_tfidf.exists():
            self.embedder = TfidfEmbedder.load(str(self.faiss_path.parent / "parent_embedder"))
        elif child_tfidf.exists() or Path(f"{prefix}_tfidf.pkl").exists():
            self.embedder = TfidfEmbedder.load(prefix)
        else:
            from repo_pilot.rag.embedder import SentenceTransformerEmbedder

            self.embedder = SentenceTransformerEmbedder.load(prefix)

        self._by_id = {m.get("chunk_id"): m for m in self.meta}
        self._by_parent: dict[str, list[dict]] = {}
        for m in self.meta:
            pid = m.get("parent_id")
            if pid:
                self._by_parent.setdefault(str(pid), []).append(m)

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

    def get_by_id(self, chunk_id: str) -> dict | None:
        return self._by_id.get(chunk_id)

    def children_of(self, parent_id: str) -> list[dict]:
        return list(self._by_parent.get(parent_id, []))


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
