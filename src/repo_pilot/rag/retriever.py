"""RAG 检索与 prompt 构建（支持按科目）。"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any

from repo_pilot.config import CHUNKS_PATH, FAISS_PATH, META_PATH
from repo_pilot.rag.index import VectorIndex, load_subject_index
from repo_pilot.subject_paths import subject_chunks


def _keyword_score(query: str, text: str) -> float:
    tokens = set(re.findall(r"[\w\u4e00-\u9fff]+", query.lower()))
    if not tokens:
        return 0.0
    lower = text.lower()
    hits = sum(1 for t in tokens if t in lower)
    return hits / len(tokens)


@lru_cache(maxsize=8)
def _load_index(subject: str) -> VectorIndex | None:
    if subject:
        vi = load_subject_index(subject)
        if vi:
            return vi
    if FAISS_PATH.exists() and META_PATH.exists():
        return VectorIndex()
    return None


def clear_index_cache() -> None:
    _load_index.cache_clear()


def search(
    query: str,
    top_k: int = 5,
    hybrid: bool = True,
    subject: str = "",
) -> list[dict[str, Any]]:
    vi = _load_index(subject or "")
    if vi is None:
        return _fallback_keyword_search(query, top_k, subject)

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


def _fallback_keyword_search(query: str, top_k: int, subject: str) -> list[dict[str, Any]]:
    cpath = subject_chunks(subject) if subject else CHUNKS_PATH
    if not cpath.exists():
        return []
    hits: list[dict] = []
    with cpath.open(encoding="utf-8") as f:
        for line in f:
            c = json.loads(line)
            s = _keyword_score(query, c["text"])
            if s > 0:
                hits.append({**c, "score": s})
    hits.sort(key=lambda x: x["score"], reverse=True)
    return hits[:top_k]


def build_prompt(
    query: str,
    chunks: list[dict[str, Any]],
    web_chunks: list[dict[str, Any]] | None = None,
) -> str:
    web_chunks = web_chunks or []
    if not chunks and not web_chunks:
        return (
            f"用户问题：{query}\n\n"
            "【检索结果】无相关文档。\n"
            "请明确回答「资料未提及」，不要编造。"
        )
    ctx_lines = []
    for i, c in enumerate(chunks, 1):
        ctx_lines.append(
            f"[{i}] source_path={c['source_path']} chunk_id={c['chunk_id']}\n{c['text']}"
        )
    ctx = "\n\n".join(ctx_lines) if ctx_lines else "（本地无命中）"
    web_block = ""
    if web_chunks:
        wlines = []
        for i, c in enumerate(web_chunks, 1):
            wlines.append(
                f"[W{i}] url={c.get('source_path', '')}\n"
                f"{c.get('title', '')}\n{c.get('snippet') or c.get('text', '')}"
            )
        web_block = "\n\n【网络补充】\n" + "\n\n".join(wlines)
    return (
        f"用户问题：{query}\n\n"
        f"【本地检索片段】\n{ctx}{web_block}\n\n"
        "回答要求：\n"
        "1. 优先依据本地 source_path；使用网页时必须写出 URL\n"
        "2. 本地不足且无可用网页时，明确说「资料未提及」\n"
        "3. 结合用户复习进度与错题给出可执行建议"
    )
