"""RAG 检索与 prompt 构建。"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any

from repo_pilot.config import CHUNKS_PATH, FAISS_PATH, META_PATH
from repo_pilot.rag.index import VectorIndex


def _keyword_score(query: str, text: str) -> float:
    tokens = set(re.findall(r"[\w\u4e00-\u9fff]+", query.lower()))
    if not tokens:
        return 0.0
    lower = text.lower()
    hits = sum(1 for t in tokens if t in lower)
    return hits / len(tokens)


@lru_cache(maxsize=1)
def _load_index() -> VectorIndex | None:
    if not FAISS_PATH.exists() or not META_PATH.exists():
        return None
    return VectorIndex()


def search(query: str, top_k: int = 5, hybrid: bool = True) -> list[dict[str, Any]]:
    """检索文档块，返回 [{text, source_path, chunk_id, score}]。"""
    vi = _load_index()
    if vi is None:
        return _fallback_keyword_search(query, top_k)

    vec_results = vi.search_vectors(query, top_k=top_k * 2 if hybrid else top_k)
    scored: dict[str, dict] = {}
    for meta, vscore in vec_results:
        cid = meta["chunk_id"]
        kscore = _keyword_score(query, meta["text"]) if hybrid else 0.0
        combined = 0.7 * vscore + 0.3 * kscore if hybrid else vscore
        scored[cid] = {
            "text": meta["text"],
            "source_path": meta["source_path"],
            "chunk_id": cid,
            "score": combined,
        }

    ranked = sorted(scored.values(), key=lambda x: x["score"], reverse=True)
    return ranked[:top_k]


def _fallback_keyword_search(query: str, top_k: int) -> list[dict[str, Any]]:
    if not CHUNKS_PATH.exists():
        return []
    hits: list[dict] = []
    with CHUNKS_PATH.open(encoding="utf-8") as f:
        for line in f:
            c = json.loads(line)
            s = _keyword_score(query, c["text"])
            if s > 0:
                hits.append({**c, "score": s})
    hits.sort(key=lambda x: x["score"], reverse=True)
    return hits[:top_k]


def build_prompt(query: str, chunks: list[dict[str, Any]]) -> str:
    """构建带引用要求的 RAG prompt。"""
    if not chunks:
        return (
            f"用户问题：{query}\n\n"
            "【检索结果】无相关文档。\n"
            "请明确回答「文档未提及」，不要编造。"
        )
    ctx_lines = []
    for i, c in enumerate(chunks, 1):
        ctx_lines.append(
            f"[{i}] source_path={c['source_path']} chunk_id={c['chunk_id']}\n{c['text']}"
        )
    ctx = "\n\n".join(ctx_lines)
    return (
        f"用户问题：{query}\n\n"
        f"【检索片段】\n{ctx}\n\n"
        "回答要求：\n"
        "1. 必须引用至少一条 source_path（格式如：依据 docs/xxx.md）\n"
        "2. 若片段不足以回答，明确说「文档未提及」\n"
        "3. 结合用户上下文（若有）给出可执行建议"
    )


def clear_index_cache() -> None:
    _load_index.cache_clear()
