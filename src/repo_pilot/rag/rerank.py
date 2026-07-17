"""检索后重排（特征 rerank，默认无跨编码器依赖）。"""

from __future__ import annotations

import re
from typing import Any

from repo_pilot.rag.bm25 import tokenize


def _phrase_bonus(query: str, text: str) -> float:
    q = query.strip().lower()
    t = text.lower()
    compact_q = re.sub(r"\s+", "", q)
    compact_t = re.sub(r"\s+", "", t)
    bonus = 0.0
    if len(compact_q) >= 4 and compact_q in compact_t:
        bonus += 0.45
    toks = tokenize(query)
    if len(toks) >= 2:
        hit = 0
        for a, b in zip(toks, toks[1:]):
            if len(a) + len(b) < 2:
                continue
            if a + b in compact_t or f"{a}{b}" in compact_t:
                hit += 1
        bonus += min(0.25, 0.08 * hit)
    # 单字/词覆盖率
    qset = set(toks)
    if qset:
        cover = sum(1 for x in qset if x in compact_t) / len(qset)
        bonus += 0.2 * cover
    return min(1.0, bonus)


def _title_bonus(query: str, meta: dict[str, Any]) -> float:
    blob = " ".join(str(meta.get(k) or "") for k in ("title", "source_path", "parent_id")).lower()
    q_toks = set(tokenize(query))
    if not q_toks or not blob:
        return 0.0
    hits = sum(1 for t in q_toks if t in blob)
    return 0.15 * (hits / len(q_toks))


def _length_penalty(text: str) -> float:
    n = len(text or "")
    if n < 40:
        return -0.05
    if n > 2500:
        return -0.03
    return 0.0


def rerank(
    query: str,
    candidates: list[dict[str, Any]],
    *,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """
    对候选做二次打分：
    final = 0.40*dense_norm + 0.25*bm25_norm + 0.35*lexical_features
    """
    if not candidates:
        return []

    dens = [float(c.get("dense_score") or c.get("vec_score") or 0.0) for c in candidates]
    bm = [float(c.get("bm25_score") or 0.0) for c in candidates]
    dmax = max(dens) or 1.0
    bmax = max(bm) or 1.0

    scored: list[dict[str, Any]] = []
    for c, d, b in zip(candidates, dens, bm):
        text = c.get("text") or ""
        lex = _phrase_bonus(query, text) + _title_bonus(query, c) + _length_penalty(text)
        if c.get("from_parent"):
            lex += 0.08
        lex = max(0.0, min(1.0, lex))
        final = 0.40 * (d / dmax) + 0.25 * (b / bmax) + 0.35 * lex
        item = dict(c)
        item["score"] = final
        item["rerank_score"] = final
        item["lex_bonus"] = lex
        scored.append(item)

    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:top_k]
