"""将高可信搜网结果追加写入科目知识库。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from repo_pilot.rag.index import build_subject_index
from repo_pilot.rag.retriever import clear_index_cache
from repo_pilot.subject_paths import ensure_subject_dirs, subject_chunks
from repo_pilot.tools.web_search import trust_score

DEFAULT_MIN_TRUST = 1.0  # 仅.edu / wikipedia 等高质量默认入库


def _load_chunks(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    items = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                items.append(json.loads(line))
    return items


def ingest_web_hits(
    subject: str,
    hits: list[dict[str, Any]],
    *,
    min_trust: float = DEFAULT_MIN_TRUST,
    rebuild_index: bool = True,
) -> dict[str, Any]:
    """
    追加 doc_type=web 的 chunks；已存在相同 URL 则跳过。
    返回 {added, skipped, paths}
    """
    if not subject:
        return {"added": 0, "skipped": 0, "paths": []}
    ensure_subject_dirs(subject)
    cpath = subject_chunks(subject)
    existing = _load_chunks(cpath)
    seen_urls = {
        (c.get("source_path") or c.get("url") or "")
        for c in existing
        if c.get("doc_type") == "web"
    }

    added_items: list[dict[str, Any]] = []
    skipped = 0
    now = datetime.now(timezone.utc).isoformat()
    for h in hits:
        url = (h.get("url") or h.get("source_path") or "").strip()
        if not url or h.get("title") == "网络搜索失败":
            skipped += 1
            continue
        ts = float(h.get("trust") or trust_score(url))
        if ts < min_trust:
            skipped += 1
            continue
        if url in seen_urls:
            skipped += 1
            continue
        text = (h.get("text") or f"{h.get('title', '')}\n{h.get('snippet', '')}").strip()
        if len(text) < 20:
            skipped += 1
            continue
        item = {
            "chunk_id": f"web::{url}",
            "source_path": url,
            "text": text[:2000],
            "doc_type": "web",
            "title": h.get("title", ""),
            "trust": ts,
            "ingested_at": now,
        }
        existing.append(item)
        added_items.append(item)
        seen_urls.add(url)

    if added_items:
        with cpath.open("w", encoding="utf-8") as f:
            for c in existing:
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
        if rebuild_index:
            build_subject_index(subject, existing)
            clear_index_cache()

    return {
        "added": len(added_items),
        "skipped": skipped,
        "paths": [a["source_path"] for a in added_items],
    }
