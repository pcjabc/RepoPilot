"""RAG 单元测试。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from repo_pilot.ingest.scanner import _chunk_text, build_chunks  # noqa: E402
from repo_pilot.rag.retriever import build_prompt, search  # noqa: E402
from repo_pilot.context.builder import ContextBuilder  # noqa: E402
from repo_pilot.notes.user_state import UserState, get_summary, add_blocker  # noqa: E402


def test_chunk_overlap():
    text = "a" * 1000
    chunks = _chunk_text(text, chunk_size=800, overlap=100)
    assert len(chunks) >= 2
    assert len(chunks[0]) == 800


def test_build_prompt_requires_source():
    chunks = [{"text": "RAG 是检索增强生成", "source_path": "docs/rag.md", "chunk_id": "docs/rag.md#0", "score": 0.9}]
    prompt = build_prompt("什么是 RAG", chunks)
    assert "source_path" in prompt
    assert "docs/rag.md" in prompt


def test_search_returns_schema(tmp_path, monkeypatch):
    chunks = [
        {"chunk_id": "a#0", "source_path": "docs/a.md", "text": "embedding 向量检索 FAISS 配置"},
        {"chunk_id": "b#0", "source_path": "code/chapter8/x.py", "text": "Chapter8 RAG ingest pipeline"},
    ]
    cpath = tmp_path / "chunks.jsonl"
    with cpath.open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    import repo_pilot.config as cfg
    import repo_pilot.rag.retriever as rag_retriever

    monkeypatch.setattr(cfg, "CHUNKS_PATH", cpath)
    monkeypatch.setattr(cfg, "FAISS_PATH", tmp_path / "missing.index")
    rag_retriever.clear_index_cache()

    results = search("embedding FAISS", top_k=2, hybrid=False)
    assert results
    assert all(k in results[0] for k in ("text", "source_path", "chunk_id", "score"))


def test_context_builder_trims():
    long_msgs = [{"role": "user", "content": "x" * 5000} for _ in range(10)]
    msgs = ContextBuilder.build("摘要", [], long_msgs, max_tokens=800)
    total = sum(len(m["content"]) for m in msgs)
    assert total < 50000


def test_context_builder_keeps_current_question_and_does_not_require_duplicate_evidence():
    history = [{"role": "user", "content": "old" * 2000}]
    current = {"role": "user", "content": "当前问题：什么是分页？"}
    chunks = [{"source_path": "内存.pdf", "page": 3, "text": "页表负责地址映射"}]
    msgs = ContextBuilder.build("摘要", chunks, history + [current], max_tokens=700)
    assert any("当前问题" in m["content"] for m in msgs)
    rag_messages = [m for m in msgs if "【RAG 检索】" in m["content"]]
    assert len(rag_messages) == 1
    assert "[内存.pdf, p.3]" in rag_messages[0]["content"]


def test_blocker_summary():
    state = UserState(subject="操作系统", goal="期末 85+", exam_date="2026-07-30")
    add_blocker(state, "页面置换算法混淆")
    summary = get_summary(state)
    assert "操作系统" in summary or "错题" in summary or "页面" in summary
