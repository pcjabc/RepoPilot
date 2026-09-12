"""PDF 课件解析（PyMuPDF）+ 可选 OCR 复检。"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from repo_pilot.config import OCR_ENABLED

# 低于此字符数视为稀疏页，触发 OCR 复检（或记入警告）
SPARSE_CHAR_THRESHOLD = 30


def _ocr_page(page) -> str:
    """尝试对单页 OCR。无 Tesseract 时返回空串。"""
    from repo_pilot.ingest.ocr_env import configure_ocr

    cfg = configure_ocr()
    langs = _ocr_langs()
    try:
        # PyMuPDF：依赖本机 tesseract；失败则降级
        tp = page.get_textpage_ocr(language=langs, dpi=200)
        return (page.get_text("text", textpage=tp) or "").strip()
    except Exception:
        pass
    if not cfg.get("available"):
        return ""
    try:
        import pytesseract
        from PIL import Image

        pix = page.get_pixmap(dpi=200)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        return (pytesseract.image_to_string(img, lang=langs) or "").strip()
    except Exception:
        return ""


def _ocr_langs() -> str:
    """优先简体中文；无 chi_sim 时退回 eng。"""
    from repo_pilot.ingest.ocr_env import find_tesseract

    cmd = find_tesseract()
    if not cmd:
        return "eng"
    tessdata = Path(cmd).parent / "tessdata"
    prefix = os.environ.get("TESSDATA_PREFIX")
    if prefix:
        tessdata = Path(prefix)
    if (tessdata / "chi_sim.traineddata").exists() and (tessdata / "chi_sim.traineddata").stat().st_size > 100_000:
        return "chi_sim+eng"
    return "eng"


def parse_pdf(
    path: Path,
    *,
    ocr_enabled: bool | None = None,
    sparse_threshold: int = SPARSE_CHAR_THRESHOLD,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    按页提取文本。
    返回 (pages, stats)：
      pages: [{page, text, source_path, doc_type, ocr}]
      stats: 物理页数、有文本页、稀疏页、OCR 页等
    """
    import fitz  # PyMuPDF

    use_ocr = OCR_ENABLED if ocr_enabled is None else ocr_enabled
    doc = fitz.open(str(path))
    pages: list[dict[str, Any]] = []
    rel = path.name
    stats: dict[str, Any] = {
        "pages_physical": doc.page_count,
        "pages_with_text": 0,
        "pages_sparse": 0,
        "pages_ocr": 0,
        "pages_ocr_recovered": 0,
        "pages_failed": 0,
        "ocr_attempted": False,
        "ocr_available": True,  # 若尝试失败会降为 False
        "sparse_page_nums": [],
        "empty_page_nums": [],
        "failed_page_nums": [],
    }

    ocr_failures = 0
    for i, page in enumerate(doc):
        page_no = i + 1
        try:
            text = (page.get_text("text") or "").strip()
        except Exception:  # 单页损坏不能让整份 PDF 静默丢失
            stats["pages_failed"] += 1
            stats["failed_page_nums"].append(page_no)
            continue
        used_ocr = False

        if len(text) < sparse_threshold:
            stats["pages_sparse"] += 1
            stats["sparse_page_nums"].append(page_no)
            if not text:
                stats["empty_page_nums"].append(page_no)
            if use_ocr:
                stats["ocr_attempted"] = True
                stats["pages_ocr"] += 1
                ocr_text = _ocr_page(page)
                if ocr_text and len(ocr_text) > len(text):
                    text = ocr_text
                    used_ocr = True
                    stats["pages_ocr_recovered"] += 1
                elif not ocr_text:
                    ocr_failures += 1

        if len(text) < 10:
            continue
        stats["pages_with_text"] += 1
        pages.append(
            {
                "page": page_no,
                "text": text,
                "source_path": rel,
                "doc_type": "courseware",
                "ocr": used_ocr,
            }
        )

    if stats["ocr_attempted"] and ocr_failures >= max(1, stats["pages_ocr"]):
        stats["ocr_available"] = False

    physical = stats["pages_physical"] or 1
    stats["page_coverage_ratio"] = round(stats["pages_with_text"] / physical, 4)
    doc.close()
    return pages, stats


def pdf_to_text(path: Path, *, ocr_enabled: bool | None = None) -> str:
    """整份 PDF 拼成纯文本（供习题解析）。"""
    pages, _ = parse_pdf(path, ocr_enabled=ocr_enabled)
    return "\n\n".join(f"[p{p['page']}]\n{p['text']}" for p in pages)
