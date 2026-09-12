"""统一语料 ingest：课件 PDF + 习题 + md/txt，按科目隔离。"""

from __future__ import annotations

import json
import hashlib
import re
from pathlib import Path
from typing import Any

from repo_pilot.config import CHUNK_OVERLAP, CHUNK_SIZE
from repo_pilot.ingest.coverage import build_coverage_report, format_coverage_summary
from repo_pilot.ingest.exercise_parser import parse_exercises
from repo_pilot.ingest.pdf_parser import parse_pdf
from repo_pilot.ingest.scanner import _chunk_text, _read_file
from repo_pilot.rag.index import build_subject_index
from repo_pilot.subject_paths import (
    ensure_subject_dirs,
    subject_chunks,
    subject_manifest,
    subject_questions,
)

_EXERCISE_HINTS = ("习题", "作业", "真题", "试卷", "练习", "exam", "homework", "exercise")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _iter_files(corpus_root: Path) -> list[Path]:
    exts = {".md", ".txt", ".py", ".pdf", ".docx"}
    files: list[Path] = []
    if not corpus_root.exists():
        return files
    for p in corpus_root.rglob("*"):
        if p.is_file() and p.suffix.lower() in exts:
            files.append(p)
    return sorted(files)


def _is_exercise_path(rel: str) -> bool:
    low = rel.lower()
    return any(k in low for k in _EXERCISE_HINTS)


def _append_text_chunks(
    chunks: list[dict],
    *,
    rel: str,
    text: str,
    doc_type: str,
    page: int | None = None,
) -> int:
    n = 0
    for i, piece in enumerate(_chunk_text(text, CHUNK_SIZE, CHUNK_OVERLAP)):
        if len(piece.strip()) < 30:
            continue
        item: dict[str, Any] = {
            "chunk_id": f"{rel}#p{page}#{i}" if page is not None else f"{rel}#{i}",
            "source_path": rel,
            "text": piece,
            "doc_type": doc_type,
        }
        if page is not None:
            item["page"] = page
        chunks.append(item)
        n += 1
    return n


def ingest_subject(subject: str, corpus_path: Path) -> dict[str, Any]:
    """解析用户资料目录，写入科目知识库，并生成覆盖率报告。"""
    ensure_subject_dirs(subject)
    chunks: list[dict] = []
    questions: list[dict] = []
    file_entries: list[dict[str, Any]] = []
    pdf_stats_by_path: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []
    document_hashes: dict[str, str] = {}

    for fp in _iter_files(corpus_path):
        try:
            rel = fp.relative_to(corpus_path).as_posix()
        except ValueError:
            rel = fp.name
        entry: dict[str, Any] = {
            "path": rel,
            "type": fp.suffix.lower(),
            "chunks": 0,
            "questions": 0,
            "pages_physical": 0,
            "pages_with_text": 0,
            "page_coverage_ratio": None,
            "status": "pending",
        }

        try:
            document_hashes[rel] = _sha256(fp)
            entry["document_hash"] = document_hashes[rel]
            if fp.suffix.lower() == ".pdf":
                pages, stats = parse_pdf(fp)
                pdf_stats_by_path[rel] = stats
                entry["pages_physical"] = stats["pages_physical"]
                entry["pages_with_text"] = stats["pages_with_text"]
                entry["page_coverage_ratio"] = stats["page_coverage_ratio"]
                entry["pages_sparse"] = stats["pages_sparse"]
                entry["pages_ocr_recovered"] = stats["pages_ocr_recovered"]
                entry["pages_failed"] = stats.get("pages_failed", 0)
                file_chunks = 0
                for pg in pages:
                    file_chunks += _append_text_chunks(
                        chunks,
                        rel=rel,
                        text=pg["text"],
                        doc_type="courseware",
                        page=pg["page"],
                    )
                entry["chunks"] = file_chunks

                # PDF 习题：路径含关键词，或正文看起来像题库
                if _is_exercise_path(rel) or _looks_like_exercise_pdf(pages):
                    qs = parse_exercises(fp)
                    if qs:
                        questions.extend({**q, "source_path": rel} for q in qs)
                        entry["questions"] = len(qs)

            elif fp.suffix.lower() in {".docx", ".md", ".txt"}:
                if _is_exercise_path(rel):
                    qs = parse_exercises(fp)
                    questions.extend({**q, "source_path": rel} for q in qs)
                    entry["questions"] = len(qs)
                    for q in qs:
                        text = f"{q['stem']}\n" + "\n".join(q.get("options", []))
                        entry["chunks"] += _append_text_chunks(
                            chunks, rel=rel, text=text, doc_type="exercise"
                        )
                else:
                    text = _read_file(fp)
                    entry["chunks"] = _append_text_chunks(
                        chunks, rel=rel, text=text, doc_type="note"
                    )
            elif fp.suffix.lower() == ".py":
                text = _read_file(fp)
                entry["chunks"] = _append_text_chunks(
                    chunks, rel=rel, text=text, doc_type="code"
                )
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"{rel}: {type(exc).__name__}: {exc}")
            entry["error"] = str(exc)

        entry["status"] = "failed" if entry.get("error") else ("empty" if entry["chunks"] == 0 and entry["questions"] == 0 else "parsed")

        file_entries.append(entry)

    version_payload = "|".join(f"{path}:{document_hashes[path]}" for path in sorted(document_hashes))
    index_version = hashlib.sha256(version_payload.encode("utf-8")).hexdigest()[:16]
    for chunk in chunks:
        chunk["document_hash"] = document_hashes.get(str(chunk.get("source_path") or ""), "")
        chunk["index_version"] = index_version

    coverage = build_coverage_report(
        subject=subject,
        corpus_path=str(corpus_path),
        file_entries=file_entries,
        pdf_stats_by_path=pdf_stats_by_path,
        chunks=chunks,
        questions=questions,
        warnings=warnings,
    )

    with subject_chunks(subject).open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    with subject_questions(subject).open("w", encoding="utf-8") as f:
        for q in questions:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")

    if chunks:
        try:
            build_subject_index(subject, chunks)
        except Exception as exc:  # noqa: BLE001 — 中文路径等 FAISS 失败时仍保留 chunks
            coverage["warnings"].append(f"索引构建失败: {type(exc).__name__}: {exc}")
            coverage["checks"]["index_ok"] = False
        else:
            coverage["checks"]["index_ok"] = True
    else:
        coverage["checks"]["index_ok"] = False

    manifest = {
        "subject": subject,
        "corpus_path": str(corpus_path),
        "files": file_entries,
        "pages_total": coverage["pages_with_text"],
        "pages_physical": coverage["pages_physical"],
        "questions_total": coverage["questions_total"],
        "chunks_total": coverage["chunks_total"],
        "warnings": coverage["warnings"],
        "coverage": coverage,
        "index_version": index_version,
        "summary": format_coverage_summary(coverage),
    }

    subject_manifest(subject).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


def _looks_like_exercise_pdf(pages: list[dict]) -> bool:
    """正文含大量题号/选项时也按习题解析。"""
    sample = "\n".join(p.get("text", "")[:500] for p in pages[:5])
    qmarks = len(
        re.findall(r"(?m)^(?:【?\d{1,3}】?|[（(]\d{1,3}[）)])\s*[\.、]", sample)
    )
    opts = len(re.findall(r"(?m)^[A-D][\.、]", sample))
    return qmarks >= 2 or (qmarks >= 1 and opts >= 2)
