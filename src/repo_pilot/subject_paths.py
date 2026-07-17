"""科目路径与多科目数据隔离。"""

from __future__ import annotations

import re
from pathlib import Path

from repo_pilot.config import DATA_DIR, OUTPUT_DIR


def sanitize_subject(name: str) -> str:
    s = name.strip()
    s = re.sub(r'[<>:"/\\|?*]', "_", s)
    return s or "default"


def subject_root(subject: str) -> Path:
    return DATA_DIR / "subjects" / sanitize_subject(subject)


def subject_chunks(subject: str) -> Path:
    return subject_root(subject) / "chunks.jsonl"


def subject_questions(subject: str) -> Path:
    return subject_root(subject) / "questions.jsonl"


def subject_index_dir(subject: str) -> Path:
    return subject_root(subject) / "index"


def subject_faiss(subject: str) -> Path:
    return subject_index_dir(subject) / "faiss.index"


def subject_meta(subject: str) -> Path:
    return subject_index_dir(subject) / "meta.json"


def subject_parents(subject: str) -> Path:
    return subject_index_dir(subject) / "parents.json"


def subject_bm25(subject: str) -> Path:
    return subject_index_dir(subject) / "bm25_children.pkl"


def subject_bm25_parents(subject: str) -> Path:
    return subject_index_dir(subject) / "bm25_parents.pkl"


def subject_parent_faiss(subject: str) -> Path:
    return subject_index_dir(subject) / "faiss_parents.index"


def subject_parent_meta(subject: str) -> Path:
    return subject_index_dir(subject) / "parents_meta.json"


def subject_embedder_prefix(subject: str) -> str:
    return str(subject_index_dir(subject) / "embedder")


def subject_parent_embedder_prefix(subject: str) -> str:
    return str(subject_index_dir(subject) / "embedder_parent")


def subject_outputs(subject: str) -> Path:
    d = OUTPUT_DIR / sanitize_subject(subject)
    d.mkdir(parents=True, exist_ok=True)
    return d


def subject_manifest(subject: str) -> Path:
    return subject_root(subject) / "ingest_manifest.json"


def ensure_subject_dirs(subject: str) -> Path:
    root = subject_root(subject)
    subject_index_dir(subject).mkdir(parents=True, exist_ok=True)
    return root
