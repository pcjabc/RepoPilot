"""网络搜索：本地 RAG 不足时补充；缓存 + 引文可信度过滤。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, urlparse

from repo_pilot.config import DATA_DIR, WEB_SEARCH_API_KEY, WEB_SEARCH_PROVIDER

# 本地命中判定阈值（混合检索 score）
DEFAULT_MIN_SCORE = float(os.getenv("LOCAL_RAG_MIN_SCORE", "0.12"))
DEFAULT_MIN_CHARS = int(os.getenv("LOCAL_RAG_MIN_CHARS", "120"))
CACHE_TTL = int(os.getenv("WEB_SEARCH_CACHE_TTL", "86400"))  # 秒
CACHE_ENABLED = os.getenv("WEB_SEARCH_CACHE", "true").lower() == "true"
CACHE_DIR = DATA_DIR / "cache" / "web_search"

# 可信域加权 / 低质域降权
_TRUST_SUFFIXES = (
    ".edu",
    ".edu.cn",
    ".gov",
    ".gov.cn",
    "wikipedia.org",
    "zhihu.com",
    "github.com",
    "microsoft.com",
    "oracle.com",
    "cppreference.com",
    "geeksforgeeks.org",
    "runoob.com",
    "liaoxuefeng.com",
    "cnblogs.com",
)
_LOW_TRUST = (
    "douyin.com",
    "tiktok.com",
    "taobao.com",
    "tmall.com",
    "jd.com",
    "porn",
    "casino",
)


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


def trust_score(url: str) -> float:
    """0~1.5，越高越可信；明显垃圾返回 0。"""
    if not url:
        return 0.0
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return 0.0
    if any(bad in host for bad in _LOW_TRUST):
        return 0.0
    score = 0.55
    for suf in _TRUST_SUFFIXES:
        if host.endswith(suf) or host == suf.lstrip("."):
            score = 1.2
            break
    if host.endswith(".edu") or host.endswith(".edu.cn"):
        score = 1.5
    return score


def filter_and_rank_hits(hits: list[dict[str, Any]], *, max_results: int = 5) -> list[dict[str, Any]]:
    """过滤无 URL/无摘要，按可信度 * 基础分排序。"""
    ranked: list[dict[str, Any]] = []
    for h in hits:
        url = (h.get("url") or h.get("source_path") or "").strip()
        snip = (h.get("snippet") or h.get("text") or "").strip()
        title = (h.get("title") or "").strip()
        if title == "网络搜索失败":
            ranked.append(h)
            continue
        if not url or len(snip) < 8:
            continue
        ts = trust_score(url)
        if ts <= 0:
            continue
        item = {**h, "trust": ts, "score": float(h.get("score") or 0.5) * ts}
        ranked.append(item)
    ranked.sort(key=lambda x: x.get("score", 0), reverse=True)
    return ranked[:max_results]


def _cache_key(provider: str, query: str) -> str:
    raw = f"{provider}|{query}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:40]


def _cache_get(provider: str, query: str) -> list[dict[str, Any]] | None:
    if not CACHE_ENABLED or CACHE_TTL <= 0:
        return None
    path = CACHE_DIR / f"{_cache_key(provider, query)}.json"
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if time.time() - float(data.get("ts", 0)) > CACHE_TTL:
            return None
        return list(data.get("hits") or [])
    except Exception:
        return None


def _cache_set(provider: str, query: str, hits: list[dict[str, Any]]) -> None:
    if not CACHE_ENABLED or CACHE_TTL <= 0:
        return
    # 失败结果不缓存
    if len(hits) == 1 and hits[0].get("title") == "网络搜索失败":
        return
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"{_cache_key(provider, query)}.json"
    path.write_text(
        json.dumps({"ts": time.time(), "query": query, "hits": hits}, ensure_ascii=False),
        encoding="utf-8",
    )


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

    kwargs: dict[str, Any] = {"max_results": max(max_results * 2, 8)}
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
    import urllib.request

    if not WEB_SEARCH_API_KEY:
        raise RuntimeError("Brave 提供者需要 WEB_SEARCH_API_KEY")
    url = (
        f"https://api.search.brave.com/res/v1/web/search?"
        f"q={quote_plus(query)}&count={max(max_results * 2, 8)}"
    )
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
    use_cache: bool = True,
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
        hits = [
            _normalize_hit(
                {
                    "title": f"（演示）关于 {q} 的补充说明",
                    "href": "https://example.com/demo-search",
                    "body": "演示模式未真实搜网。配置 WEB_SEARCH_PROVIDER=duckduckgo 并安装 ddgs 后可联网检索。",
                }
            )
        ]
        return filter_and_rank_hits(hits, max_results=max_results)

    if use_cache:
        cached = _cache_get(prov, q)
        if cached is not None:
            return filter_and_rank_hits(cached, max_results=max_results)

    try:
        if prov in {"duckduckgo", "ddg", "ddgs"}:
            raw_hits = _search_ddgs(q, max_results)
        elif prov == "brave":
            raw_hits = _search_brave(q, max_results)
        else:
            raw_hits = []
    except Exception as exc:  # noqa: BLE001
        return [
            _normalize_hit(
                {
                    "title": "网络搜索失败",
                    "href": "",
                    "body": f"{type(exc).__name__}: {exc}",
                }
            )
        ]

    if use_cache:
        _cache_set(prov, q, raw_hits)
    return filter_and_rank_hits(raw_hits, max_results=max_results)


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
