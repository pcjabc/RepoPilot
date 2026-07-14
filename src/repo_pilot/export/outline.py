"""从科目 chunks 构建复习大纲（离线启发式，可选 LLM 精炼）。"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from repo_pilot.llm.client import chat
from repo_pilot.subject_paths import subject_chunks

# 超简导图 / 精简 Word 的上限
MAX_SECTIONS = 12
MAX_BULLETS_DETAILED = 12
MAX_BULLETS_CONCISE = 5
MAX_BULLETS_MINDMAP = 3
MAX_SNIPPET_CHARS = 220


def load_chunks(subject: str) -> list[dict[str, Any]]:
    path = subject_chunks(subject)
    if not path.exists():
        return []
    items: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            items.append(json.loads(line))
    return items


def _source_title(source_path: str) -> str:
    name = Path(source_path).stem
    name = re.sub(r"[_-]+", " ", name).strip()
    return name or source_path


def _is_heading_line(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 60:
        return False
    if s.startswith("#"):
        return True
    if re.match(r"^第?[一二三四五六七八九十\d]+[章节部分节]\s*", s):
        return True
    if re.match(r"^\d+(\.\d+)*\s+\S+", s):
        return True
    return False


def _clean_line(line: str) -> str:
    s = re.sub(r"^#+\s*", "", line.strip())
    s = re.sub(r"\s+", " ", s)
    return s.strip(" -•*\t")


def _extract_bullets(texts: list[str], limit: int) -> list[str]:
    bullets: list[str] = []
    seen: set[str] = set()

    for text in texts:
        for raw in text.splitlines():
            line = _clean_line(raw)
            if not line or len(line) < 4:
                continue
            if _is_heading_line(raw) or len(line) <= 40:
                key = line.lower()
                if key not in seen:
                    seen.add(key)
                    bullets.append(line[:120])
            if len(bullets) >= limit:
                return bullets

    for text in texts:
        # 取首句作要点
        piece = re.sub(r"\s+", " ", text.strip())
        if len(piece) < 20:
            continue
        sentence = re.split(r"[。！？；\n]", piece)[0].strip()
        if len(sentence) < 8:
            continue
        if len(sentence) > MAX_SNIPPET_CHARS:
            sentence = sentence[: MAX_SNIPPET_CHARS - 1] + "…"
        key = sentence.lower()
        if key in seen:
            continue
        seen.add(key)
        bullets.append(sentence)
        if len(bullets) >= limit:
            break
    return bullets[:limit]


def _group_by_source(chunks: list[dict[str, Any]]) -> list[tuple[str, list[str]]]:
    groups: dict[str, list[str]] = defaultdict(list)
    order: list[str] = []
    for c in chunks:
        src = c.get("source_path") or "未命名"
        if src not in groups:
            order.append(src)
        text = (c.get("text") or "").strip()
        if text:
            groups[src].append(text)
    return [(src, groups[src]) for src in order]


def build_outline_heuristic(subject: str, chunks: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """离线大纲：按资料文件分节，抽取要点。"""
    chunks = chunks if chunks is not None else load_chunks(subject)
    sections: list[dict[str, Any]] = []
    for src, texts in _group_by_source(chunks)[:MAX_SECTIONS]:
        detailed = _extract_bullets(texts, MAX_BULLETS_DETAILED)
        if not detailed:
            continue
        concise = detailed[:MAX_BULLETS_CONCISE]
        mind = detailed[:MAX_BULLETS_MINDMAP]
        # 详情正文：拼前几段摘录
        body_parts: list[str] = []
        for t in texts[:4]:
            t = re.sub(r"\s+", " ", t.strip())
            if len(t) > 400:
                t = t[:399] + "…"
            body_parts.append(t)
        sections.append(
            {
                "title": _source_title(src),
                "source": src,
                "bullets_detailed": detailed,
                "bullets_concise": concise,
                "bullets_mindmap": mind,
                "body": body_parts,
            }
        )
    return {
        "subject": subject,
        "sections": sections,
        "source": "heuristic",
    }


def _try_llm_refine(outline: dict[str, Any]) -> dict[str, Any]:
    """有 API 时把各节要点压成更短的复习骨架；失败则原样返回。"""
    if not outline.get("sections"):
        return outline
    slim = [
        {
            "title": s["title"],
            "points": s["bullets_detailed"][:8],
        }
        for s in outline["sections"][:MAX_SECTIONS]
    ]
    prompt = (
        "你是期末复习助教。根据下列资料要点，输出 JSON（不要 markdown）：\n"
        '{"sections":[{"title":"...","bullets_detailed":["..."],'
        '"bullets_concise":["..."],"bullets_mindmap":["..."]}]}\n'
        "约束：bullets_concise≤5、bullets_mindmap≤3，短语化，便于突击。\n"
        f"科目：{outline['subject']}\n"
        f"素材：{json.dumps(slim, ensure_ascii=False)}"
    )
    try:
        raw = chat([{"role": "user", "content": prompt}], temperature=0.2)
    except Exception:
        return outline
    if "演示模式" in raw or not raw.strip():
        return outline
    m = re.search(r"\{[\s\S]*\}", raw)
    if not m:
        return outline
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return outline
    refined: list[dict[str, Any]] = []
    by_title = {s["title"]: s for s in outline["sections"]}
    for sec in data.get("sections", []):
        title = str(sec.get("title", "")).strip()
        base = by_title.get(title) or {}
        refined.append(
            {
                "title": title or base.get("title", "未命名"),
                "source": base.get("source", ""),
                "bullets_detailed": list(sec.get("bullets_detailed") or base.get("bullets_detailed", []))[
                    :MAX_BULLETS_DETAILED
                ],
                "bullets_concise": list(sec.get("bullets_concise") or base.get("bullets_concise", []))[
                    :MAX_BULLETS_CONCISE
                ],
                "bullets_mindmap": list(sec.get("bullets_mindmap") or base.get("bullets_mindmap", []))[
                    :MAX_BULLETS_MINDMAP
                ],
                "body": base.get("body", []),
            }
        )
    if not refined:
        return outline
    outline = {**outline, "sections": refined, "source": "llm"}
    return outline


def build_outline(subject: str, use_llm: bool = True) -> dict[str, Any]:
    outline = build_outline_heuristic(subject)
    if use_llm and outline["sections"]:
        outline = _try_llm_refine(outline)
    return outline
