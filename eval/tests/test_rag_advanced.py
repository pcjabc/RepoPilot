"""层级索引 / 混合检索 / 重排 测试。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from repo_pilot.rag.hierarchy import build_parents, parent_id_of  # noqa: E402
from repo_pilot.rag.index import build_subject_index, load_subject_index, load_subject_parent_index  # noqa: E402
from repo_pilot.rag.rerank import feature_rerank, reciprocal_rank_fusion, rerank  # noqa: E402
from repo_pilot.rag.retriever import clear_index_cache, search  # noqa: E402


def test_parent_id_and_build_parents():
    chunks = [
        {"chunk_id": "a#p1#0", "source_path": "课件/进程.pdf", "page": 1, "text": "进程是程序的一次执行。就绪运行阻塞。"},
        {"chunk_id": "a#p1#1", "source_path": "课件/进程.pdf", "page": 1, "text": "调度算法包括 FCFS 与时间片轮转。"},
        {"chunk_id": "a#p2#0", "source_path": "课件/进程.pdf", "page": 2, "text": "死锁四个必要条件。"},
    ]
    assert parent_id_of(chunks[0]) == "课件/进程.pdf#p1"
    parents = build_parents(chunks)
    assert len(parents) == 2
    p1 = next(p for p in parents if p["parent_id"].endswith("#p1"))
    assert len(p1["child_ids"]) == 2


def test_feature_rerank_prefers_relevant():
    q = "进程调度算法"
    cands = [
        {"chunk_id": "1", "source_path": "a.md", "text": "天气很好今天出门", "score": 0.9},
        {"chunk_id": "2", "source_path": "进程.md", "text": "进程调度算法包括 FCFS 与优先级调度", "score": 0.4},
    ]
    out = feature_rerank(q, cands, top_k=2)
    assert out[0]["chunk_id"] == "2"
    assert "rerank_score" in out[0]


def test_rrf_merges_lists():
    a = [{"chunk_id": "x", "score": 1}, {"chunk_id": "y", "score": 0.5}]
    b = [{"chunk_id": "y", "score": 1}, {"chunk_id": "z", "score": 0.8}]
    m = reciprocal_rank_fusion([a, b])
    ids = [i["chunk_id"] for i in m]
    assert "y" in ids and ids[0] == "y"


def test_hierarchical_hybrid_rerank_pipeline(tmp_path, monkeypatch):
    from repo_pilot import config
    from repo_pilot import subject_paths

    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(subject_paths, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "RAG_HIERARCHICAL", True)
    monkeypatch.setattr(config, "RAG_HYBRID", True)
    monkeypatch.setattr(config, "RAG_RERANK", True)

    subject = "RAG测"
    chunks = [
        {
            "chunk_id": "c1",
            "source_path": "docs/进程.md",
            "page": 1,
            "text": "进程是程序的一次执行过程。进程有就绪、运行、阻塞状态。",
        },
        {
            "chunk_id": "c2",
            "source_path": "docs/进程.md",
            "page": 1,
            "text": "进程调度算法：FCFS、短作业优先、时间片轮转、优先级调度。",
        },
        {
            "chunk_id": "c3",
            "source_path": "docs/内存.md",
            "page": 1,
            "text": "分页内存管理用页表映射逻辑地址到物理地址，缺页会产生中断。",
        },
        {
            "chunk_id": "c4",
            "source_path": "docs/内存.md",
            "page": 2,
            "text": "页面置换算法包括 FIFO、LRU、Clock。",
        },
    ]
    build_subject_index(subject, chunks)
    clear_index_cache()

    assert load_subject_index(subject) is not None
    assert load_subject_parent_index(subject) is not None

    hits = search("进程调度 FCFS", top_k=2, subject=subject)
    assert len(hits) <= 2
    assert hits
    # 应偏向进程相关，而非纯内存
    joined = " ".join(h["text"] for h in hits)
    assert "调度" in joined or "进程" in joined
    assert any(h.get("rerank_score") is not None or h.get("score") is not None for h in hits)


def test_search_can_disable_stages(tmp_path, monkeypatch):
    from repo_pilot import config
    from repo_pilot import subject_paths

    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(subject_paths, "DATA_DIR", tmp_path / "data")

    subject = "RAG关"
    chunks = [
        {"chunk_id": "1", "source_path": "a.md", "text": "FAISS 向量检索与关键词混合检索示例文本足够长。"},
        {"chunk_id": "2", "source_path": "b.md", "text": "完全无关的烹饪食谱红烧肉做法步骤说明。"},
    ]
    build_subject_index(subject, chunks)
    clear_index_cache()
    hits = search("FAISS 混合检索", top_k=1, subject=subject, hierarchical=False, do_rerank=False, hybrid=True)
    assert hits[0]["chunk_id"] == "1"
