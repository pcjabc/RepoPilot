"""FAISS 中文路径、搜网入库、OCR 探测。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))


def test_faiss_write_read_chinese_subject(tmp_path, monkeypatch):
    from repo_pilot import config
    from repo_pilot import subject_paths
    from repo_pilot.rag.index import build_subject_index, load_subject_index
    from repo_pilot.rag.retriever import clear_index_cache

    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(subject_paths, "DATA_DIR", tmp_path / "data")
    clear_index_cache()

    subject = "操作系统复习"
    chunks = [
        {
            "chunk_id": "1",
            "source_path": "课件/进程.md",
            "text": "进程是程序的一次执行过程，具有就绪运行阻塞等状态。",
        },
        {
            "chunk_id": "2",
            "source_path": "课件/内存.md",
            "text": "分页内存管理用页表完成逻辑地址到物理地址的映射。",
        },
    ]
    build_subject_index(subject, chunks)
    vi = load_subject_index(subject)
    assert vi is not None
    hits = vi.search_vectors("进程状态", top_k=2)
    assert hits
    assert hits[0][0]["chunk_id"] in {"1", "2"}


def test_ingest_web_hits(tmp_path, monkeypatch):
    from repo_pilot import config
    from repo_pilot import subject_paths
    from repo_pilot.tools.web_ingest import ingest_web_hits

    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(subject_paths, "DATA_DIR", tmp_path / "data")

    subject = "OS科"
    hits = [
        {
            "title": "Process (computing)",
            "url": "https://en.wikipedia.org/wiki/Process_(computing)",
            "snippet": "In computing, a process is an instance of a computer program that is being executed.",
            "text": "Process\nIn computing, a process is an instance of a computer program.",
            "source_path": "https://en.wikipedia.org/wiki/Process_(computing)",
            "trust": 1.2,
        },
        {
            "title": "junk",
            "url": "https://www.douyin.com/x",
            "snippet": "short video",
            "text": "junk",
            "source_path": "https://www.douyin.com/x",
            "trust": 0.0,
        },
    ]
    r1 = ingest_web_hits(subject, hits, min_trust=1.0, rebuild_index=True)
    assert r1["added"] == 1
    r2 = ingest_web_hits(subject, hits, min_trust=1.0, rebuild_index=False)
    assert r2["added"] == 0  # 去重
    cpath = subject_paths.subject_chunks(subject)
    lines = cpath.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    assert "wikipedia" in lines[0]


def test_find_tesseract_none_or_path():
    from repo_pilot.ingest.ocr_env import configure_ocr, find_tesseract

    # 不强制本机已装；只保证 API 稳定
    cmd = find_tesseract()
    info = configure_ocr()
    assert "available" in info
    if cmd:
        assert info["available"] is True
        assert info["cmd"]
