"""嵌入模型：TF-IDF（默认）或 sentence-transformers。"""

from __future__ import annotations

import pickle
from typing import Protocol

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from repo_pilot.config import EMBED_MODEL, INDEX_DIR


class Embedder(Protocol):
    def fit(self, texts: list[str]) -> None: ...
    def encode(self, texts: list[str]) -> np.ndarray: ...
    def save(self, path_prefix: str) -> None: ...
    @classmethod
    def load(cls, path_prefix: str) -> "Embedder": ...


class TfidfEmbedder:
    def __init__(self) -> None:
        self._vec = TfidfVectorizer(max_features=8000, ngram_range=(1, 2))

    def fit(self, texts: list[str]) -> None:
        self._vec.fit(texts)

    def encode(self, texts: list[str]) -> np.ndarray:
        mat = self._vec.transform(texts)
        return mat.toarray().astype(np.float32)

    def save(self, path_prefix: str) -> None:
        with open(f"{path_prefix}_tfidf.pkl", "wb") as f:
            pickle.dump(self._vec, f)

    @classmethod
    def load(cls, path_prefix: str) -> "TfidfEmbedder":
        obj = cls()
        with open(f"{path_prefix}_tfidf.pkl", "rb") as f:
            obj._vec = pickle.load(f)
        return obj


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str = "paraphrase-multilingual-MiniLM-L12-v2") -> None:
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_name)
        self._fitted = True

    def fit(self, texts: list[str]) -> None:
        pass

    def encode(self, texts: list[str]) -> np.ndarray:
        return self._model.encode(texts, normalize_embeddings=True).astype(np.float32)

    def save(self, path_prefix: str) -> None:
        with open(f"{path_prefix}_st.txt", "w", encoding="utf-8") as f:
            f.write("sentence-transformers")

    @classmethod
    def load(cls, path_prefix: str) -> "SentenceTransformerEmbedder":
        return cls()


def create_embedder() -> Embedder:
    if EMBED_MODEL == "sentence-transformers":
        return SentenceTransformerEmbedder()
    return TfidfEmbedder()


def embedder_path_prefix() -> str:
    return str(INDEX_DIR / "embedder")
