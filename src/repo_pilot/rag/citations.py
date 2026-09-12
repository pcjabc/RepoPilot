"""可追溯引用格式与确定性校验。"""

from __future__ import annotations

import re
from typing import Any

REFUSAL_TEXT = "资料未提及"


def citation_label(chunk: dict[str, Any]) -> str:
    """统一输出可回到文件与页码的引用标签。"""
    source = str(chunk.get("source_path") or "未知来源")
    page = chunk.get("page")
    return f"[{source}, p.{page}]" if page is not None else f"[{source}]"


def append_citation_if_missing(answer: str, chunks: list[dict[str, Any]]) -> str:
    """LLM 漏写引用时，为有证据的回答补上首条检索证据。"""
    if not chunks or REFUSAL_TEXT in answer:
        return answer
    valid_labels = {citation_label(c) for c in chunks}
    if any(label in answer for label in valid_labels):
        return answer
    return f"{answer.rstrip()}\n\n依据：{citation_label(chunks[0])}"


def extract_citations(answer: str) -> list[tuple[str, int | None]]:
    """解析 ``[source, p.N]`` 与无页码的 ``[source]``。"""
    refs: list[tuple[str, int | None]] = []
    for raw in re.findall(r"\[([^\[\]\n]+)\]", answer or ""):
        match = re.match(r"^(.+?),\s*p\.(\d+)$", raw.strip(), re.I)
        if match:
            refs.append((match.group(1).strip(), int(match.group(2))))
        elif not raw.strip().isdigit() and not raw.strip().upper().startswith("W"):
            refs.append((raw.strip(), None))
    return refs


def citation_correctness(answer: str, evidence: list[dict[str, Any]]) -> dict[str, Any]:
    """只按实际提供给回答器的证据校验引用，避免模型自报来源。"""
    refs = extract_citations(answer)
    allowed = {
        (str(c.get("source_path") or ""), int(c["page"]) if c.get("page") is not None else None)
        for c in evidence
    }
    correct = sum(1 for ref in refs if ref in allowed)
    return {
        "citations_total": len(refs),
        "citations_correct": correct,
        "citation_correctness": correct / len(refs) if refs else 0.0,
        "has_citation": bool(refs),
    }
