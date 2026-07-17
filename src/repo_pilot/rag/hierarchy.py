"""层级检索：parent（文档/页）→ child（chunk）。"""

from __future__ import annotations

import re
from typing import Any


def parent_id_of(chunk: dict[str, Any]) -> str:
    """同一 source_path（+page）归为一个 parent。"""
    src = chunk.get("source_path") or "unknown"
    page = chunk.get("page")
    if page is not None:
        return f"{src}#p{page}"
    # 无页码时按文件；习题 chunk_id 也可回落到 source
    return str(src)


def build_parents(chunks: list[dict[str, Any]], *, max_chars: int = 1600) -> list[dict[str, Any]]:
    """
    由 child chunks 聚合 parent 节点。
    parent.text 供粗排检索；child_ids 供细排展开。
    """
    groups: dict[str, list[dict[str, Any]]] = {}
    order: list[str] = []
    for c in chunks:
        pid = parent_id_of(c)
        if pid not in groups:
            groups[pid] = []
            order.append(pid)
        groups[pid].append(c)

    parents: list[dict[str, Any]] = []
    for pid in order:
        kids = groups[pid]
        src = kids[0].get("source_path", "")
        page = kids[0].get("page")
        parts: list[str] = []
        total = 0
        for k in kids:
            t = (k.get("text") or "").strip()
            if not t:
                continue
            if total + len(t) > max_chars:
                remain = max_chars - total
                if remain > 40:
                    parts.append(t[:remain] + "…")
                break
            parts.append(t)
            total += len(t)
        title = _guess_title(src, parts[0] if parts else "")
        parents.append(
            {
                "parent_id": pid,
                "source_path": src,
                "page": page,
                "title": title,
                "text": "\n".join(parts),
                "child_ids": [k["chunk_id"] for k in kids],
                "doc_type": kids[0].get("doc_type", ""),
            }
        )
    return parents


def _guess_title(source_path: str, sample: str) -> str:
    name = re.sub(r"[\\/]+", "/", source_path).split("/")[-1]
    name = re.sub(r"\.[^.]+$", "", name)
    m = re.search(r"^#{1,3}\s*(.+)$", sample, re.M)
    if m:
        return m.group(1).strip()[:60]
    m2 = re.search(r"第[一二三四五六七八九十\d]+[章节].{0,20}", sample)
    if m2:
        return m2.group(0).strip()[:60]
    return name or source_path


def annotate_chunks_with_parents(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """给每个 chunk 写入 parent_id（原地友好：返回新 list）。"""
    out = []
    for c in chunks:
        nc = dict(c)
        nc["parent_id"] = parent_id_of(c)
        out.append(nc)
    return out
