"""重排：轻量特征重排（默认）或可选 Cross-Encoder。"""

from __future__ import annotations

import re
from typing import Any

from repo_pilot.config import RAG_RERANKER


def _tokens(text: str) -> set[str]:
    """中英混合浅层分词：英文词 + 汉字 unigram/bigram。"""
    text = (text or "").lower()
    toks: set[str] = set(re.findall(r"[a-z0-9_]+", text))
    for span in re.findall(r"[\u4e00-\u9fff]+", text):
        for ch in span:
            toks.add(ch)
        for i in range(len(span) - 1):
            toks.add(span[i : i + 2])
    return toks


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def feature_rerank(query: str, candidates: list[dict[str, Any]], top_k: int = 5) -> list[dict[str, Any]]:
    """
    无额外模型的重排：融合检索分、词重叠、标题/路径命中、长度惩罚。
    """
    q_tok = _tokens(query)
    scored: list[dict[str, Any]] = []
    for c in candidates:
        text = c.get("text") or ""
        src = c.get("source_path") or ""
        title = c.get("title") or ""
        t_tok = _tokens(text)
        overlap = _jaccard(q_tok, t_tok)
        # 查询词覆盖率（召回向）
        cover = (len(q_tok & t_tok) / len(q_tok)) if q_tok else 0.0
        path_hit = 1.0 if any(t in src.lower() or t in title.lower() for t in q_tok if len(t) > 1) else 0.0
        # 过短/过长片段降权
        n = len(text)
        length_pen = 1.0
        if n < 40:
            length_pen = 0.6
        elif n > 1200:
            length_pen = 0.85
        base = float(c.get("score") or 0.0)
        # 归一化 base 到 0~1 近似（FAISS IP 常见范围）
        base_n = max(0.0, min(1.0, base))
        final = (
            0.25 * base_n
            + 0.40 * cover
            + 0.25 * overlap
            + 0.10 * path_hit
        ) * length_pen
        item = dict(c)
        item["score"] = final
        item["rerank_score"] = final
        item["rerank_features"] = {
            "base": round(base_n, 4),
            "cover": round(cover, 4),
            "overlap": round(overlap, 4),
            "path_hit": path_hit,
        }
        scored.append(item)
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:top_k]


def cross_encoder_rerank(query: str, candidates: list[dict[str, Any]], top_k: int = 5) -> list[dict[str, Any]]:
    """可选 Cross-Encoder；不可用时回退 feature_rerank。"""
    try:
        from sentence_transformers import CrossEncoder
    except ImportError:
        return feature_rerank(query, candidates, top_k=top_k)

    model_name = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    model = CrossEncoder(model_name)
    pairs = [(query, (c.get("text") or "")[:512]) for c in candidates]
    if not pairs:
        return []
    scores = model.predict(pairs)
    out = []
    for c, s in zip(candidates, scores):
        item = dict(c)
        item["score"] = float(s)
        item["rerank_score"] = float(s)
        out.append(item)
    out.sort(key=lambda x: x["score"], reverse=True)
    return out[:top_k]


def rerank(
    query: str,
    candidates: list[dict[str, Any]],
    *,
    top_k: int = 5,
    method: str | None = None,
) -> list[dict[str, Any]]:
    if not candidates:
        return []
    m = (method or RAG_RERANKER or "feature").lower()
    if m in {"cross-encoder", "ce", "cross_encoder"}:
        return cross_encoder_rerank(query, candidates, top_k=top_k)
    return feature_rerank(query, candidates, top_k=top_k)


def reciprocal_rank_fusion(
    rankings: list[list[dict[str, Any]]],
    *,
    k: int = 60,
    id_key: str = "chunk_id",
) -> list[dict[str, Any]]:
    """多路排序 RRF 融合。"""
    scores: dict[str, float] = {}
    payloads: dict[str, dict[str, Any]] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            cid = str(item.get(id_key) or item.get("parent_id") or id(item))
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
            if cid not in payloads:
                payloads[cid] = dict(item)
    merged = []
    for cid, s in scores.items():
        item = payloads[cid]
        item = dict(item)
        item["score"] = s
        item["rrf_score"] = s
        merged.append(item)
    merged.sort(key=lambda x: x["score"], reverse=True)
    return merged
