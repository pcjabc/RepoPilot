"""网络搜索：本地 RAG 不足时补充；默认 DuckDuckGo（ddgs）。"""

from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import quote_plus

from repo_pilot.config import WEB_SEARCH_API_KEY, WEB_SEARCH_PROVIDER

# 本地命中判定阈值（混合检索 score）
DEFAULT_MIN_SCORE = float(os.getenv("LOCAL_RAG_MIN_SCORE", "0.12"))
DEFAULT_MIN_CHARS = int(os.getenv("LOCAL_RAG_MIN_CHARS", "120"))


def local_rag_sufficient(
    chunks: list[dict[str, Any]],
    *,
    min_score: float = DEFAULT_MIN_SCORE,
    min_chars: int = DEFAULT_MIN_CHARS,
) -> bool:
    """本地片段是否足够回答：有命中、分数够、文本够长。"""
    if not chunks:
        return False
    best = max(float(c.get("score") or 0.0) for c in chunks)
    if best < min_score:
        return False
    total = sum(len((c.get("text") or "").strip()) for c in chunks)
    return total >= min_chars


def _normalize_hit(item: dict[str, Any]) -> dict[str, Any]:
    title = (item.get("title") or "").strip()
    url = (item.get("href") or item.get("url") or item.get("link") or "").strip()
    body = (item.get("body") or item.get("snippet") or item.get("content") or "").strip()
    return {
        "title": title,
        "url": url,
        "snippet": body,
        "source_path": url or title or "web",
        "text": f"{title}\n{body}".strip(),
        "chunk_id": f"web::{url or title}",
        "doc_type": "web",
        "score": 0.5,
    }


def _search_ddgs(query: str, max_results: int) -> list[dict[str, Any]]:
    try:
        from ddgs import DDGS
    except ImportError:
        try:
            from duckduckgo_search import DDGS  # type: ignore
        except ImportError as e:
            raise RuntimeError("未安装 ddgs，请 pip install ddgs") from e

    kwargs: dict[str, Any] = {"max_results": max_results}
    # 中文复习场景默认简体区域
    region = os.getenv("WEB_SEARCH_REGION", "wt-wt")
    if region:
        kwargs["region"] = region
    backend = os.getenv("WEB_SEARCH_BACKEND", "duckduckgo")
    if backend:
        kwargs["backend"] = backend

    raw = DDGS().text(query, **kwargs) or []
    return [_normalize_hit(dict(r)) for r in raw]


def _search_brave(query: str, max_results: int) -> list[dict[str, Any]]:
    """可选 Brave Search API（需 WEB_SEARCH_API_KEY）。"""
    import json
    import urllib.request

    if not WEB_SEARCH_API_KEY:
        raise RuntimeError("Brave 提供者需要 WEB_SEARCH_API_KEY")
    url = f"https://api.search.brave.com/res/v1/web/search?q={quote_plus(query)}&count={max_results}"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "X-Subscription-Token": WEB_SEARCH_API_KEY,
        },
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    hits = []
    for r in (data.get("web") or {}).get("results") or []:
        hits.append(
            _normalize_hit(
                {
                    "title": r.get("title"),
                    "href": r.get("url"),
                    "body": r.get("description"),
                }
            )
        )
    return hits


def web_search(
    query: str,
    *,
    max_results: int = 5,
    subject: str = "",
    provider: str | None = None,
) -> list[dict[str, Any]]:
    """
    搜索网页，返回与 RAG chunk 近似的结构（含 source_path=url）。
    provider=off/none/disabled 时返回空列表。
    """
    q = query.strip()
    if not q:
        return []
    if subject and subject not in q:
        q = f"{subject} {q}"

    prov = (provider or WEB_SEARCH_PROVIDER or "duckduckgo").lower().strip()
    if prov in {"off", "none", "disabled", "false"}:
        return []

    if prov in {"mock", "demo"}:
        return [
            _normalize_hit(
                {
                    "title": f"（演示）关于 {q} 的补充说明",
                    "href": "https://example.com/demo-search",
                    "body": "演示模式未真实搜网。配置 WEB_SEARCH_PROVIDER=duckduckgo 并安装 ddgs 后可联网检索。",
                }
            )
        ]

    try:
        if prov in {"duckduckgo", "ddg", "ddgs"}:
            return _search_ddgs(q, max_results)[:max_results]
        if prov == "brave":
            return _search_brave(q, max_results)[:max_results]
    except Exception as exc:  # noqa: BLE001 — 搜网失败时降级为空，不打断问答
        return [
            _normalize_hit(
                {
                    "title": "网络搜索失败",
                    "href": "",
                    "body": f"{type(exc).__name__}: {exc}",
                }
            )
        ]

    return []


def wants_web_search(text: str) -> bool:
    """用户是否显式要求搜网。"""
    t = text.strip()
    if t.lower().startswith("/search"):
        return True
    keys = ("搜网", "搜一下", "网上查", "搜索一下", "web search", "查一下网")
    return any(k in t for k in keys)


def extract_search_query(text: str) -> str:
    """从 /search … 或自然语言中抽出查询串。"""
    t = text.strip()
    m = re.match(r"(?i)/search\s+(.+)", t)
    if m:
        return m.group(1).strip()
    for prefix in ("搜网", "搜一下", "网上查", "搜索一下", "查一下网"):
        if t.startswith(prefix):
            return t[len(prefix) :].strip(" ：:，,") or t
    return t
