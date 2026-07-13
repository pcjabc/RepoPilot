"""统一语料 ingest：课件 PDF + 习题 + md/txt，按科目隔离。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from repo_pilot.config import CHUNK_OVERLAP, CHUNK_SIZE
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


def _iter_files(corpus_root: Path) -> list[Path]:
    exts = {".md", ".txt", ".py", ".pdf", ".docx"}
    files: list[Path] = []
    if not corpus_root.exists():
        return files
    for p in corpus_root.rglob("*"):
        if p.is_file() and p.suffix.lower() in exts:
            files.append(p)
    return sorted(files)


def ingest_subject(subject: str, corpus_path: Path) -> dict[str, Any]:
    """解析用户资料目录，写入科目知识库。"""
    ensure_subject_dirs(subject)
    chunks: list[dict] = []
    questions: list[dict] = []
    manifest = {
        "subject": subject,
        "corpus_path": str(corpus_path),
        "files": [],
        "pages_total": 0,
        "questions_total": 0,
        "warnings": [],
    }

    for fp in _iter_files(corpus_path):
        try:
            rel = fp.relative_to(corpus_path).as_posix()
        except ValueError:
            rel = fp.name
        entry = {"path": rel, "type": fp.suffix.lower(), "chunks": 0, "questions": 0}

        if fp.suffix.lower() == ".pdf":
            pages = parse_pdf(fp)
            manifest["pages_total"] += len(pages)
            for pg in pages:
                for i, piece in enumerate(_chunk_text(pg["text"], CHUNK_SIZE, CHUNK_OVERLAP)):
                    if len(piece.strip()) < 30:
                        continue
                    chunks.append(
                        {
                            "chunk_id": f"{rel}#p{pg['page']}#{i}",
                            "source_path": rel,
                            "page": pg["page"],
                            "text": piece,
                            "doc_type": "courseware",
                        }
                    )
            entry["chunks"] = len(pages)
            qs = parse_exercises(fp)  # pdf 习题较少，主要靠 docx/md
            if qs:
                questions.extend(qs)
                entry["questions"] = len(qs)
        elif fp.suffix.lower() in {".docx", ".md", ".txt"}:
            if any(k in rel.lower() for k in ("习题", "作业", "真题", "试卷", "练习", "exam", "homework")):
                qs = parse_exercises(fp)
                questions.extend({**q, "source_path": rel} for q in qs)
                entry["questions"] = len(qs)
                for q in qs:
                    text = f"{q['stem']}\n" + "\n".join(q.get("options", []))
                    chunks.append(
                        {
                            "chunk_id": f"{q['id']}",
                            "source_path": rel,
                            "text": text,
                            "doc_type": "exercise",
                        }
                    )
            else:
                text = _read_text_file(fp)
                for i, piece in enumerate(_chunk_text(text, CHUNK_SIZE, CHUNK_OVERLAP)):
                    if len(piece.strip()) < 30:
                        continue
                    chunks.append(
                        {
                            "chunk_id": f"{rel}#{i}",
                            "source_path": rel,
                            "text": piece,
                            "doc_type": "note",
                        }
                    )
                entry["chunks"] = len(chunks)
        elif fp.suffix.lower() == ".py":
            text = _read_file(fp)
            for i, piece in enumerate(_chunk_text(text, CHUNK_SIZE, CHUNK_OVERLAP)):
                if len(piece.strip()) < 30:
                    continue
                chunks.append({"chunk_id": f"{rel}#{i}", "source_path": rel, "text": piece})

        manifest["files"].append(entry)

    manifest["questions_total"] = len(questions)

    with subject_chunks(subject).open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    with subject_questions(subject).open("w", encoding="utf-8") as f:
        for q in questions:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")

    if chunks:
        build_subject_index(subject, chunks)

    subject_manifest(subject).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest
