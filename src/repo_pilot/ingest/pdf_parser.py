"""PDF 课件解析（PyMuPDF）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def parse_pdf(path: Path) -> list[dict[str, Any]]:
    """按页提取文本，返回 [{page, text, source_path}]。"""
    import fitz  # PyMuPDF

    doc = fitz.open(str(path))
    pages: list[dict[str, Any]] = []
    rel = path.name
    for i, page in enumerate(doc):
        text = page.get_text("text").strip()
        if len(text) < 10:
            continue
        pages.append(
            {
                "page": i + 1,
                "text": text,
                "source_path": rel,
                "doc_type": "courseware",
            }
        )
    doc.close()
    return pages
