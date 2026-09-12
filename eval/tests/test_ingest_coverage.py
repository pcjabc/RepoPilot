"""测试 PDF OCR 路径、覆盖率报告、PDF 习题抽取。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from repo_pilot.ingest.coverage import build_coverage_report, format_coverage_summary  # noqa: E402
from repo_pilot.ingest.corpus_ingest import ingest_subject  # noqa: E402
from repo_pilot.ingest.exercise_parser import parse_exercises  # noqa: E402
from repo_pilot.ingest.pdf_parser import parse_pdf  # noqa: E402
from repo_pilot.tools.web_search import filter_and_rank_hits, trust_score, web_search  # noqa: E402


def _cjk_font() -> str | None:
    candidates = [
        Path(r"C:\Windows\Fonts\msyh.ttc"),
        Path(r"C:\Windows\Fonts\simsun.ttc"),
        Path(r"C:\Windows\Fonts\simhei.ttf"),
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    return None


def _make_pdf(path: Path, lines: list[str], *, blank_pages: int = 0) -> None:
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    font = _cjk_font()
    fontname = "helv"
    if font:
        fontname = "cjk"
        page.insert_font(fontname=fontname, fontfile=font)
    y = 72
    for line in lines:
        page.insert_text((72, y), line, fontsize=11, fontname=fontname)
        y += 16
    for _ in range(blank_pages):
        doc.new_page()
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))
    doc.close()


def test_parse_pdf_coverage_stats(tmp_path):
    pdf = tmp_path / "课件.pdf"
    _make_pdf(pdf, ["第二章 内存管理", "分页是把地址空间分成固定大小的页。"], blank_pages=1)
    pages, stats = parse_pdf(pdf, ocr_enabled=False)
    assert len(pages) >= 1
    assert stats["pages_physical"] == 2
    assert stats["pages_with_text"] >= 1
    assert stats["pages_sparse"] >= 1
    assert 0 < stats["page_coverage_ratio"] <= 1


def test_parse_exercises_from_pdf(tmp_path):
    pdf = tmp_path / "习题_第一章.pdf"
    _make_pdf(
        pdf,
        [
            "1. 下列关于进程的说法正确的是？",
            "A. 进程是程序本身",
            "B. 进程是程序的一次执行",
            "C. 进程不能并发",
            "D. 进程没有状态",
            "答案：B",
            "2. 虚拟内存的主要作用是____。",
            "答案：扩大逻辑地址空间",
        ],
    )
    qs = parse_exercises(pdf)
    assert len(qs) >= 2
    assert qs[0]["type"] == "choice"
    assert len(qs[0]["options"]) >= 2
    assert qs[0]["answer"].upper().startswith("B")


def test_parse_exercises_md_still_works(tmp_path):
    p = tmp_path / "homework.md"
    p.write_text(
        "1. 什么是死锁？\n答案：多个进程互相等待\n\n"
        "2. 选择题示例\nA. 1\nB. 2\n答案：A\n",
        encoding="utf-8",
    )
    qs = parse_exercises(p)
    assert len(qs) >= 2


def test_ingest_manifest_coverage(tmp_path, monkeypatch):
    from repo_pilot import config
    from repo_pilot import subject_paths

    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(subject_paths, "DATA_DIR", tmp_path / "data")
    # subject_paths helpers bind DATA_DIR at call time via import — patch module attr
    corpus = tmp_path / "corpus"
    _make_pdf(
        corpus / "课件" / "ch1.pdf",
        ["第一章 进程", "进程有就绪、运行、阻塞三种状态。" * 2],
        blank_pages=1,
    )
    _make_pdf(
        corpus / "习题" / "练习1.pdf",
        [
            "1. 调度算法包括？",
            "A. FCFS",
            "B. 只有堆栈",
            "答案：A",
        ],
    )
    (corpus / "笔记.md").write_text("这是一段足够长的复习笔记内容，用于生成 chunk。\n" * 5, encoding="utf-8")

    manifest = ingest_subject("CovTest", corpus)
    assert "coverage" in manifest
    cov = manifest["coverage"]
    assert cov["pages_physical"] >= 2
    assert cov["chunks_total"] >= 1
    assert cov["questions_total"] >= 1
    assert "page_coverage_ratio" in cov
    assert "pages_failed" in cov
    assert "summary" in manifest
    assert len(manifest["index_version"]) == 16
    chunks = [json.loads(line) for line in (tmp_path / "data" / "subjects" / "CovTest" / "chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    assert all(c.get("document_hash") and c.get("index_version") == manifest["index_version"] for c in chunks)
    assert (tmp_path / "data" / "subjects" / "CovTest" / "ingest_manifest.json").exists()


def test_build_coverage_report_warnings():
    cov = build_coverage_report(
        subject="x",
        corpus_path="/tmp",
        file_entries=[{"path": "a.pdf", "chunks": 0, "questions": 0}],
        pdf_stats_by_path={
            "a.pdf": {
                "pages_physical": 10,
                "pages_with_text": 5,
                "pages_sparse": 5,
                "pages_ocr": 0,
                "pages_ocr_recovered": 0,
            }
        },
        chunks=[],
        questions=[],
        warnings=[],
    )
    assert cov["page_coverage_ratio"] == 0.5
    assert not cov["checks"]["page_coverage_ok"]
    assert any("覆盖率偏低" in w for w in cov["warnings"])
    assert "页覆盖" in format_coverage_summary(cov)


def test_trust_and_filter():
    assert trust_score("https://example.edu.cn/os") >= 1.2
    assert trust_score("https://zh.wikipedia.org/wiki/x") >= 1.0
    assert trust_score("https://www.douyin.com/x") == 0.0
    hits = filter_and_rank_hits(
        [
            {
                "title": "good",
                "url": "https://en.wikipedia.org/wiki/Process",
                "snippet": "A process is an instance of a program",
                "source_path": "https://en.wikipedia.org/wiki/Process",
                "score": 0.5,
            },
            {
                "title": "bad",
                "url": "https://www.douyin.com/xxx",
                "snippet": "funny video about OS",
                "source_path": "https://www.douyin.com/xxx",
                "score": 0.9,
            },
            {"title": "empty", "url": "", "snippet": "", "source_path": "", "score": 0.5},
        ],
        max_results=5,
    )
    assert len(hits) == 1
    assert "wikipedia" in hits[0]["url"]


def test_web_search_cache(tmp_path, monkeypatch):
    import repo_pilot.tools.web_search as ws_mod

    monkeypatch.setattr(ws_mod, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(ws_mod, "CACHE_ENABLED", True)
    monkeypatch.setattr(ws_mod, "CACHE_TTL", 3600)
    calls = {"n": 0}

    def fake_ddgs(query, max_results):
        calls["n"] += 1
        return [
            {
                "title": "cached page",
                "url": "https://example.edu/a",
                "snippet": "enough snippet text here",
                "source_path": "https://example.edu/a",
                "text": "cached page",
                "score": 0.5,
                "doc_type": "web",
                "chunk_id": "w",
            }
        ]

    monkeypatch.setattr(ws_mod, "_search_ddgs", fake_ddgs)
    a = ws_mod.web_search("进程 调度", provider="duckduckgo", subject="")
    b = ws_mod.web_search("进程 调度", provider="duckduckgo", subject="")
    assert calls["n"] == 1
    assert len(a) == 1 and len(b) == 1
