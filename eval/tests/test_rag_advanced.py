"""层级 / 混合 / rerank 检索测试。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from repo_pilot.rag.bm25 import BM25Index, rrf_fuse  # noqa: E402
from repo_pilot.rag.hierarchy import build_parents, parent_id_of  # noqa: E402
from repo_pilot.rag.index import build_subject_index, load_subject_index  # noqa: E402
from repo_pilot.rag.rerank import rerank  # noqa: E402
from repo_pilot.rag.retriever import clear_index_cache, search  # noqa: E402


def test_bm25_and_rrf():
    bm = BM25Index().fit(
        ["进程调度算法包括时间片轮转", "虚拟内存与分页机制", "死锁的四个必要条件"],
        ids=["a", "b", "c"],
    )
    hits = bm.search("进程 调度", top_k=2)
    assert hits and hits[0][0] == "a"
    fused = rrf_fuse([[("a", 0.9), ("b", 0.5)], [("b", 1.0), ("c", 0.2)]])
    assert fused[0][0] in {"a", "b"}


def test_hierarchy_parents():
    chunks = [
        {"chunk_id": "f#p1#0", "source_path": "课件/ch1.pdf", "page": 1, "text": "# 第一章 进程\n进程是程序的一次执行。"},
        {"chunk_id": "f#p1#1", "source_path": "课件/ch1.pdf", "page": 1, "text": "就绪、运行、阻塞是基本状态。"},
        {"chunk_id": "f#p2#0", "source_path": "课件/ch1.pdf", "page": 2, "text": "调度算法：FCFS 与时间片轮转。"},
    ]
    assert parent_id_of(chunks[0]) == "课件/ch1.pdf#p1"
    parents = build_parents(chunks)
    assert len(parents) == 2
    p1 = next(p for p in parents if p["parent_id"].endswith("#p1"))
    assert len(p1["child_ids"]) == 2


def test_rerank_prefers_phrase():
    cands = [
        {
            "chunk_id": "1",
            "text": "完全不相关的内容关于网络协议",
            "source_path": "a.md",
            "dense_score": 0.9,
            "bm25_score": 0.1,
        },
        {
            "chunk_id": "2",
            "text": "页面置换算法包括 LRU 与 FIFO，缺页中断会触发置换。",
            "source_path": "mem.md",
            "dense_score": 0.5,
            "bm25_score": 0.8,
        },
    ]
    out = rerank("页面置换算法 LRU", cands, top_k=2)
    assert out[0]["chunk_id"] == "2"


def test_full_pipeline_subject(tmp_path, monkeypatch):
    from repo_pilot import config
    from repo_pilot import subject_paths

    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(subject_paths, "DATA_DIR", tmp_path / "data")

    subject = "RAG管线测"
    chunks = [
        {
            "chunk_id": "os#p1#0",
            "source_path": "课件/进程.pdf",
            "page": 1,
            "text": "进程是程序的一次执行过程，具有就绪、运行、阻塞状态。",
            "doc_type": "courseware",
        },
        {
            "chunk_id": "os#p1#1",
            "source_path": "课件/进程.pdf",
            "page": 1,
            "text": "进程控制块 PCB 保存进程的上下文信息。",
            "doc_type": "courseware",
        },
        {
            "chunk_id": "os#p2#0",
            "source_path": "课件/内存.pdf",
            "page": 1,
            "text": "虚拟内存通过页表完成逻辑地址到物理地址映射，缺页时触发页面置换。",
            "doc_type": "courseware",
        },
        {
            "chunk_id": "os#p3#0",
            "source_path": "课件/死锁.pdf",
            "page": 1,
            "text": "死锁需要互斥、占有且等待、不可抢占、循环等待四个条件。",
            "doc_type": "courseware",
        },
    ]
    build_subject_index(subject, chunks)
    clear_index_cache()
    assert load_subject_index(subject) is not None

    # 路径文件应齐全
    idx = subject_paths.subject_index_dir(subject)
    assert (idx / "bm25_children.pkl").exists()
    assert (idx / "faiss_parents.index").exists()
    assert (idx / "parents.json").exists()

    hits = search(
        "页面置换 缺页",
        top_k=2,
        subject=subject,
        hybrid=True,
        hierarchy=True,
        do_rerank=True,
    )
    assert hits
    assert all(k in hits[0] for k in ("text", "source_path", "chunk_id", "score"))
    # 应偏向内存页
    joined = " ".join(h["text"] for h in hits)
    assert "页" in joined or "虚拟" in joined
