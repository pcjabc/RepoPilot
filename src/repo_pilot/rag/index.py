"""FAISS 索引构建与加载。"""

from __future__ import annotations

import json
from typing import Any

import faiss
import numpy as np

from repo_pilot.config import FAISS_PATH, META_PATH
from repo_pilot.rag.embedder import create_embedder, embedder_path_prefix


def build_index(chunks: list[dict[str, Any]]) -> None:
    texts = [c["text"] for c in chunks]
    embedder = create_embedder()
    embedder.fit(texts)
    vectors = embedder.encode(texts)
    dim = vectors.shape[1]
    index = faiss.IndexFlatIP(dim)
    faiss.normalize_L2(vectors)
    index.add(vectors)

    FAISS_PATH.parent.mkdir(parents=True, exist_ok=True)
    faiss.write_index(index, str(FAISS_PATH))
    embedder.save(embedder_path_prefix())

    meta = [{"chunk_id": c["chunk_id"], "source_path": c["source_path"], "text": c["text"]} for c in chunks]
    META_PATH.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")


class VectorIndex:
    def __init__(self) -> None:
        self.index = faiss.read_index(str(FAISS_PATH))
        self.meta: list[dict] = json.loads(META_PATH.read_text(encoding="utf-8"))
        prefix = embedder_path_prefix()
        if (FAISS_PATH.parent / "embedder_tfidf.pkl").exists():
            from repo_pilot.rag.embedder import TfidfEmbedder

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
