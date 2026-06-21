"""Corpus 扫描与分块。"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Iterator

from repo_pilot.config import CHUNK_OVERLAP, CHUNK_SIZE


def _extract_py_text(path: Path) -> str:
    """取 module docstring + 前 50 行注释。"""
    raw = path.read_text(encoding="utf-8", errors="ignore")
    parts: list[str] = []
    try:
        tree = ast.parse(raw)
        doc = ast.get_docstring(tree)
        if doc:
            parts.append(doc)
    except SyntaxError:
        pass

    comment_lines: list[str] = []
    for line in raw.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            comment_lines.append(stripped.lstrip("#").strip())
        elif not stripped and comment_lines:
            comment_lines.append("")
        elif comment_lines:
            break
        if len(comment_lines) >= 50:
            break
    if comment_lines:
        parts.append("\n".join(comment_lines))
    return "\n\n".join(parts) if parts else raw[:2000]


def _read_file(path: Path) -> str:
    if path.suffix == ".py":
        return _extract_py_text(path)
    return path.read_text(encoding="utf-8", errors="ignore")


def _chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    text = re.sub(r"\n{3,}", "\n\n", text.strip())
    if not text:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = end - overlap
    return chunks


def iter_corpus_files(corpus_root: Path, subpaths: list[str]) -> Iterator[Path]:
    for sub in subpaths:
        target = corpus_root / sub
        if target.is_file():
            if target.suffix in {".md", ".py"}:
                yield target
            continue
        if not target.is_dir():
            continue
        for path in target.rglob("*"):
            if path.suffix in {".md", ".py"} and path.is_file():
                yield path


def build_chunks(corpus_root: Path, subpaths: list[str]) -> list[dict]:
    """扫描 corpus 并返回 chunk 列表。"""
    chunks: list[dict] = []
    chunk_id = 0
    for file_path in iter_corpus_files(corpus_root, subpaths):
        try:
            rel = file_path.relative_to(corpus_root).as_posix()
        except ValueError:
            rel = file_path.as_posix()
        text = _read_file(file_path)
        for i, piece in enumerate(_chunk_text(text)):
            if len(piece.strip()) < 30:
                continue
            chunks.append(
                {
                    "chunk_id": f"{rel}#{i}",
                    "source_path": rel,
                    "text": piece,
                }
            )
            chunk_id += 1
    return chunks
