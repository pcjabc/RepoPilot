"""RAG 检索：层级索引 → 混合检索 → RRF → 重排。"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any

from repo_pilot.config import (
    CHUNKS_PATH,
    FAISS_PATH,
    META_PATH,
    RAG_CANDIDATE_MULTIPLIER,
    RAG_HIERARCHICAL,
    RAG_HYBRID,
    RAG_PARENT_TOP_K,
    RAG_RERANK,
)
from repo_pilot.rag.index import VectorIndex, load_subject_index, load_subject_parent_index
from repo_pilot.rag.citations import citation_label
from repo_pilot.rag.rerank import reciprocal_rank_fusion, rerank
from repo_pilot.subject_paths import subject_chunks


def _tokens(text: str) -> set[str]:
    text = (text or "").lower()
    toks: set[str] = set(re.findall(r"[a-z0-9_]+", text))
    for span in re.findall(r"[\u4e00-\u9fff]+", text):
        for ch in span:
            toks.add(ch)
        for i in range(len(span) - 1):
            toks.add(span[i : i + 2])
    return toks


def _keyword_score(query: str, text: str) -> float:
    tokens = _tokens(query)
    if not tokens:
        return 0.0
    lower = (text or "").lower()
    hits = sum(1 for t in tokens if t in lower)
    return hits / len(tokens)


def _to_hit(meta: dict[str, Any], score: float) -> dict[str, Any]:
    return {
        "text": meta.get("text", ""),
        "source_path": meta.get("source_path", ""),
        "chunk_id": meta.get("chunk_id", ""),
        "score": float(score),
        "parent_id": meta.get("parent_id"),
        "page": meta.get("page"),
        "doc_type": meta.get("doc_type"),
        "title": meta.get("title"),
        "document_hash": meta.get("document_hash"),
        "index_version": meta.get("index_version"),
    }


def _keyword_rank(query: str, metas: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
    hits = []
    for m in metas:
        s = _keyword_score(query, m.get("text", ""))
        if s > 0:
            hits.append(_to_hit(m, s))
    hits.sort(key=lambda x: x["score"], reverse=True)
    return hits[:top_k]


def _vector_rank(vi: VectorIndex, query: str, top_k: int) -> list[dict[str, Any]]:
    return [_to_hit(m, s) for m, s in vi.search_vectors(query, top_k=top_k)]


def _hybrid_rank(vi: VectorIndex, query: str, top_k: int, *, hybrid: bool) -> list[dict[str, Any]]:
    """向量召回 + 关键词排序，RRF 融合（或线性加权）。"""
    pool = max(top_k * 2, top_k + 2)
    vec = _vector_rank(vi, query, pool)
    if not hybrid:
        return vec[:top_k]
    kw = _keyword_rank(query, vi.meta, pool)
    # 线性加权保留一份；再与 RRF 融合，兼顾分数可解释性
    linear: dict[str, dict] = {}
    for m, vscore in vi.search_vectors(query, top_k=pool):
        cid = m["chunk_id"]
        kscore = _keyword_score(query, m.get("text", ""))
        combined = 0.7 * float(vscore) + 0.3 * kscore
        linear[cid] = _to_hit(m, combined)
    fused = reciprocal_rank_fusion([vec, kw, list(linear.values())], id_key="chunk_id")
    # 用线性分覆盖展示分，便于后续重排特征
    for item in fused:
        cid = item["chunk_id"]
        if cid in linear:
            item["score"] = linear[cid]["score"]
            item["hybrid_score"] = linear[cid]["score"]
    return fused[:top_k]


@lru_cache(maxsize=8)
def _load_index(subject: str) -> VectorIndex | None:
    if subject:
        vi = load_subject_index(subject)
        if vi:
            return vi
    if FAISS_PATH.exists() and META_PATH.exists():
        return VectorIndex()
    return None


@lru_cache(maxsize=8)
def _load_parent_index(subject: str) -> VectorIndex | None:
    if not subject:
        return None
    return load_subject_parent_index(subject)


def clear_index_cache() -> None:
    _load_index.cache_clear()
    _load_parent_index.cache_clear()


def _expand_from_parents(
    child_vi: VectorIndex,
    parent_hits: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """父节点命中后展开其 child chunks。"""
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for ph in parent_hits:
        pid = ph.get("parent_id") or ph.get("chunk_id")
        kids = child_vi.children_of(str(pid)) if pid else []
        # parent_meta 里也可能带 child_ids
        if not kids and ph.get("child_ids"):
            for cid in ph["child_ids"]:
                m = child_vi.get_by_id(cid)
                if m:
                    kids.append(m)
        for m in kids:
            cid = m.get("chunk_id")
            if not cid or cid in seen:
                continue
            seen.add(cid)
            hit = _to_hit(m, float(ph.get("score") or 0.0) * 0.9)
            hit["from_parent"] = pid
            out.append(hit)
    return out


def search(
    query: str,
    top_k: int = 5,
    hybrid: bool | None = None,
    subject: str = "",
    *,
    hierarchical: bool | None = None,
    do_rerank: bool | None = None,
) -> list[dict[str, Any]]:
    """
    检索流水线：
    1)（可选）Parent 粗排 → 展开 child
    2) Child 混合检索（向量 + 关键词 + RRF）
    3) 候选合并 →（可选）重排截断 top_k
    """
    use_hybrid = RAG_HYBRID if hybrid is None else hybrid
    use_hier = RAG_HIERARCHICAL if hierarchical is None else hierarchical
    use_rerank = RAG_RERANK if do_rerank is None else do_rerank

    child_vi = _load_index(subject or "")
    if child_vi is None:
        return _fallback_keyword_search(query, top_k, subject)

    cand_n = max(top_k * RAG_CANDIDATE_MULTIPLIER, top_k + 3)
    candidate_lists: list[list[dict[str, Any]]] = []

    # —— 层级：parent 粗排 ——
    if use_hier:
        parent_vi = _load_parent_index(subject or "")
        if parent_vi is not None:
            parent_hits = _hybrid_rank(parent_vi, query, RAG_PARENT_TOP_K, hybrid=use_hybrid)
            expanded = _expand_from_parents(child_vi, parent_hits)
            if expanded:
                candidate_lists.append(expanded)

    # —— child 直接混合检索 ——
    child_hits = _hybrid_rank(child_vi, query, cand_n, hybrid=use_hybrid)
    candidate_lists.append(child_hits)

    if len(candidate_lists) == 1:
        merged = candidate_lists[0]
    else:
        merged = reciprocal_rank_fusion(candidate_lists, id_key="chunk_id")
        # 保留更好的 hybrid_score
        best: dict[str, float] = {}
        for lst in candidate_lists:
            for h in lst:
                cid = h["chunk_id"]
                best[cid] = max(best.get(cid, 0.0), float(h.get("score") or 0.0))
        for h in merged:
            if h["chunk_id"] in best:
                h["score"] = best[h["chunk_id"]]

    # 去重保序
    uniq: list[dict[str, Any]] = []
    seen: set[str] = set()
    for h in merged:
        cid = h.get("chunk_id")
        if not cid or cid in seen:
            continue
        seen.add(cid)
        uniq.append(h)

    if use_rerank:
        return rerank(query, uniq[: max(cand_n, top_k * 2)], top_k=top_k)

    uniq.sort(key=lambda x: x.get("score", 0.0), reverse=True)
    return uniq[:top_k]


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
    ranked = hits[: max(top_k * 3, top_k)]
    if RAG_RERANK and ranked:
        return rerank(query, ranked, top_k=top_k)
    return ranked[:top_k]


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
        extra = ""
        if c.get("parent_id"):
            extra = f" parent_id={c['parent_id']}"
        if c.get("rerank_score") is not None:
            extra += f" rerank={c['rerank_score']:.3f}"
        ctx_lines.append(
            f"[{i}] citation={citation_label(c)} source_path={c['source_path']} "
            f"page={c.get('page')} chunk_id={c['chunk_id']}{extra}\n{c['text']}"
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
        "1. 本地引用必须使用检索片段给出的 citation（含 PDF 页码）；使用网页时必须写出 URL\n"
        "2. 本地不足且无可用网页时，明确说「资料未提及」\n"
        "3. 结合用户复习进度与错题给出可执行建议"
    )
