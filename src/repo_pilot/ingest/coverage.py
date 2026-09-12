"""ingest_manifest 覆盖率报告。"""

from __future__ import annotations

from collections import Counter
from typing import Any


def build_coverage_report(
    *,
    subject: str,
    corpus_path: str,
    file_entries: list[dict[str, Any]],
    pdf_stats_by_path: dict[str, dict[str, Any]],
    chunks: list[dict[str, Any]],
    questions: list[dict[str, Any]],
    warnings: list[str],
) -> dict[str, Any]:
    """汇总页级覆盖率、题量校验与文件级状态。"""
    pages_physical = 0
    pages_with_text = 0
    pages_sparse = 0
    pages_ocr = 0
    pages_ocr_recovered = 0
    pages_failed = 0
    ocr_unavailable = False

    for stats in pdf_stats_by_path.values():
        pages_physical += int(stats.get("pages_physical") or 0)
        pages_with_text += int(stats.get("pages_with_text") or 0)
        pages_sparse += int(stats.get("pages_sparse") or 0)
        pages_ocr += int(stats.get("pages_ocr") or 0)
        pages_ocr_recovered += int(stats.get("pages_ocr_recovered") or 0)
        pages_failed += int(stats.get("pages_failed") or 0)
        if stats.get("ocr_attempted") and not stats.get("ocr_available", True):
            ocr_unavailable = True

    if pages_physical:
        page_coverage_ratio = round(pages_with_text / pages_physical, 4)
    else:
        page_coverage_ratio = 1.0 if chunks else 0.0

    files_empty = [
        e["path"]
        for e in file_entries
        if e.get("chunks", 0) == 0 and e.get("questions", 0) == 0
    ]
    origin_counter = Counter(q.get("origin", "unknown") for q in questions)
    type_counter = Counter(q.get("type", "unknown") for q in questions)

    warn = list(warnings)
    if page_coverage_ratio < 0.85 and pages_physical:
        warn.append(
            f"页覆盖率偏低：{page_coverage_ratio:.0%} "
            f"（有文本 {pages_with_text}/{pages_physical}），建议开启 OCR_ENABLED=true"
        )
    if pages_sparse and pages_ocr_recovered == 0:
        warn.append(f"检测到 {pages_sparse} 个稀疏/空页，未通过 OCR 恢复文本")
    if ocr_unavailable:
        warn.append("已尝试 OCR 但环境不可用（需安装 Tesseract 或 pytesseract）")
    if pages_failed:
        warn.append(f"{pages_failed} 个 PDF 页面解析异常，详见 pdf_stats.failed_page_nums")
    if files_empty:
        warn.append(f"{len(files_empty)} 个文件未产出 chunks/题目")

    # 工程校验：非口头 100%，给达标门槛
    checks = {
        "page_coverage_ok": page_coverage_ratio >= 0.85 or pages_physical == 0,
        "has_chunks": len(chunks) > 0,
        "questions_extracted": len(questions),
    }

    return {
        "subject": subject,
        "corpus_path": corpus_path,
        "pages_physical": pages_physical,
        "pages_with_text": pages_with_text,
        "pages_sparse": pages_sparse,
        "pages_ocr": pages_ocr,
        "pages_ocr_recovered": pages_ocr_recovered,
        "pages_failed": pages_failed,
        "page_coverage_ratio": page_coverage_ratio,
        "chunks_total": len(chunks),
        "questions_total": len(questions),
        "questions_by_origin": dict(origin_counter),
        "questions_by_type": dict(type_counter),
        "files_total": len(file_entries),
        "files_empty": files_empty,
        "pdf_files": len(pdf_stats_by_path),
        "checks": checks,
        "warnings": warn,
        "pdf_stats": pdf_stats_by_path,
    }


def format_coverage_summary(coverage: dict[str, Any]) -> str:
    ratio = coverage.get("page_coverage_ratio", 0)
    pct = f"{float(ratio) * 100:.0f}%"
    parts = [
        f"页覆盖 {pct}（{coverage.get('pages_with_text', 0)}/{coverage.get('pages_physical', 0)}）",
        f"chunks {coverage.get('chunks_total', 0)}",
        f"习题 {coverage.get('questions_total', 0)}",
    ]
    ocr_n = coverage.get("pages_ocr_recovered", 0)
    if ocr_n:
        parts.append(f"OCR 恢复 {ocr_n} 页")
    warns = coverage.get("warnings") or []
    if warns:
        parts.append(f"警告 {len(warns)}")
    return " | ".join(parts)
