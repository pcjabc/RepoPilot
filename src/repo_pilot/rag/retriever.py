"""RAG 检索：层级粗排 → 混合召回（稠密+稀疏 RRF）→ 特征 rerank。"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any

from repo_pilot.config import (
    CHUNKS_PATH,
    FAISS_PATH,
    INDEX_DIR,
    META_PATH,
    RAG_CANDIDATE_MULTIPLIER,
    RAG_HIERARCHY,
    RAG_HYBRID,
    RAG_PARENT_TOP,
    RAG_RERANK,
)
from repo_pilot.rag.bm25 import BM25Index, rrf_fuse
from repo_pilot.rag.index import (
    VectorIndex,
    load_subject_bm25,
    load_subject_index,
    load_subject_parent_bm25,
    load_subject_parent_index,
    load_subject_parents_map,
)
from repo_pilot.rag.rerank import rerank
from repo_pilot.subject_paths import subject_chunks


def _keyword_score(query: str, text: str) -> float:
    tokens = set(re.findall(r"[\w\u4e00-\u9fff]+", query.lower()))
    if not tokens:
        return 0.0
    lower = text.lower()
    hits = sum(1 for t in tokens if t in lower)
    return hits / len(tokens)


@lru_cache(maxsize=8)
def _load_bundle(subject: str) -> dict[str, Any]:
    """按科目（或全局）加载稠密/稀疏/层级索引。"""
    if subject:
        child_vi = load_subject_index(subject)
        if child_vi is None:
            return {}
        return {
            "child_vi": child_vi,
            "parent_vi": load_subject_parent_index(subject),
            "child_bm25": load_subject_bm25(subject),
            "parent_bm25": load_subject_parent_bm25(subject),
            "parents": load_subject_parents_map(subject),
        }

    if not (FAISS_PATH.exists() and META_PATH.exists()):
        return {}
    child_vi = VectorIndex()
    parent_vi = None
    p_faiss = INDEX_DIR / "faiss_parents.index"
    p_meta = INDEX_DIR / "parents_meta.json"
    if p_faiss.exists() and p_meta.exists():
        parent_vi = VectorIndex(p_faiss, p_meta, str(INDEX_DIR / "embedder_parent"))
    child_bm25 = BM25Index.load(INDEX_DIR / "bm25_children.pkl") if (INDEX_DIR / "bm25_children.pkl").exists() else None
    parent_bm25 = BM25Index.load(INDEX_DIR / "bm25_parents.pkl") if (INDEX_DIR / "bm25_parents.pkl").exists() else None
    parents: dict[str, dict] = {}
    pj = INDEX_DIR / "parents.json"
    if pj.exists():
        parents = {p["parent_id"]: p for p in json.loads(pj.read_text(encoding="utf-8"))}
    return {
        "child_vi": child_vi,
        "parent_vi": parent_vi,
        "child_bm25": child_bm25,
        "parent_bm25": parent_bm25,
        "parents": parents,
    }


def clear_index_cache() -> None:
    _load_bundle.cache_clear()


def _dense_rank(vi: VectorIndex | None, query: str, top_k: int) -> list[tuple[str, float]]:
    if vi is None:
        return []
    id_key = "chunk_id" if vi.meta and "chunk_id" in vi.meta[0] else "parent_id"
    out: list[tuple[str, float]] = []
    for meta, score in vi.search_vectors(query, top_k=top_k):
        doc_id = meta.get(id_key) or meta.get("chunk_id") or meta.get("parent_id")
        if doc_id:
            out.append((str(doc_id), float(score)))
    return out


def _sparse_rank(bm25: BM25Index | None, query: str, top_k: int) -> list[tuple[str, float]]:
    if bm25 is None:
        return []
    return bm25.search(query, top_k=top_k)


def _hybrid_ids(
    dense: list[tuple[str, float]],
    sparse: list[tuple[str, float]],
    *,
    hybrid: bool,
    top_k: int,
) -> list[tuple[str, float]]:
    if not hybrid:
        return dense[:top_k]
    if not dense and not sparse:
        return []
    if not sparse:
        return dense[:top_k]
    if not dense:
        return sparse[:top_k]
    return rrf_fuse([dense, sparse], weights=[1.0, 1.0])[:top_k]


def _score_maps(
    dense: list[tuple[str, float]], sparse: list[tuple[str, float]]
) -> tuple[dict[str, float], dict[str, float]]:
    return dict(dense), dict(sparse)


def search(
    query: str,
    top_k: int = 5,
    hybrid: bool | None = None,
    subject: str = "",
    *,
    hierarchy: bool | None = None,
    do_rerank: bool | None = None,
) -> list[dict[str, Any]]:
    """
    完整管线：
    1)（可选）parent 层混合粗排
    2) child 层稠密 FAISS + 稀疏 BM25，RRF 融合；并并入 parent 下的 children
    3)（可选）特征 rerank 取 top_k
    """
    use_hybrid = RAG_HYBRID if hybrid is None else hybrid
    use_hier = RAG_HIERARCHY if hierarchy is None else hierarchy
    use_rerank = RAG_RERANK if do_rerank is None else do_rerank

    bundle = _load_bundle(subject or "")
    if not bundle:
        return _fallback_keyword_search(query, top_k, subject)

    child_vi: VectorIndex = bundle["child_vi"]
    parent_vi: VectorIndex | None = bundle.get("parent_vi")
    child_bm25: BM25Index | None = bundle.get("child_bm25")
    parent_bm25: BM25Index | None = bundle.get("parent_bm25")
    parents: dict[str, dict] = bundle.get("parents") or {}

    cand_n = max(top_k * RAG_CANDIDATE_MULTIPLIER, top_k + 2)
    from_parent_ids: set[str] = set()

    # —— 层级粗排 —— #
    if use_hier and (parent_vi is not None or parent_bm25 is not None):
        p_dense = _dense_rank(parent_vi, query, RAG_PARENT_TOP * 2)
        p_sparse = _sparse_rank(parent_bm25, query, RAG_PARENT_TOP * 2)
        parent_hits = _hybrid_ids(p_dense, p_sparse, hybrid=use_hybrid, top_k=RAG_PARENT_TOP)
        for pid, _ in parent_hits:
            p = parents.get(pid)
            if not p:
                # parent meta 可能在 parent_vi
                meta = parent_vi.get(pid) if parent_vi else None
                child_ids = (meta or {}).get("child_ids") or []
            else:
                child_ids = p.get("child_ids") or []
            for cid in child_ids:
                from_parent_ids.add(cid)

    # —— child 混合召回 —— #
    c_dense = _dense_rank(child_vi, query, cand_n)
    c_sparse = _sparse_rank(child_bm25, query, cand_n) if use_hybrid else []
    fused = _hybrid_ids(c_dense, c_sparse, hybrid=use_hybrid, top_k=cand_n)
    dense_map, sparse_map = _score_maps(c_dense, c_sparse)

    # 并入层级展开的 children（即使未进入 RRF）
    ordered_ids: list[str] = []
    seen: set[str] = set()
    for cid, _ in fused:
        if cid not in seen:
            ordered_ids.append(cid)
            seen.add(cid)
    for cid in from_parent_ids:
        if cid not in seen:
            ordered_ids.append(cid)
            seen.add(cid)

    candidates: list[dict[str, Any]] = []
    for cid in ordered_ids:
        meta = child_vi.get(cid)
        if not meta:
            continue
        candidates.append(
            {
                "text": meta.get("text", ""),
                "source_path": meta.get("source_path", ""),
                "chunk_id": cid,
                "parent_id": meta.get("parent_id"),
                "page": meta.get("page"),
                "doc_type": meta.get("doc_type"),
                "dense_score": dense_map.get(cid, 0.0),
                "bm25_score": sparse_map.get(cid, 0.0),
                "from_parent": cid in from_parent_ids,
                "score": dense_map.get(cid, 0.0),
            }
        )

    if not candidates:
        return _fallback_keyword_search(query, top_k, subject)

    if use_rerank:
        return rerank(query, candidates, top_k=top_k)

    # 无 rerank：用 RRF 序，补一个简易 score
    out = []
    for i, c in enumerate(candidates[:top_k]):
        item = dict(c)
        item["score"] = 1.0 / (1 + i) + 0.1 * float(c.get("dense_score") or 0)
        out.append(item)
    return out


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
