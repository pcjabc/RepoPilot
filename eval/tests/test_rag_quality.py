"""页码引用、黄金集指标与拒答策略测试。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from repo_pilot.rag.citations import append_citation_if_missing, citation_correctness, citation_label  # noqa: E402
from repo_pilot.rag.evaluation import evaluate_cases  # noqa: E402


def test_pdf_citation_contains_page_and_validates():
    evidence = [{"source_path": "课件/内存.pdf", "page": 12, "text": "分页", "score": 0.8}]
    assert citation_label(evidence[0]) == "[课件/内存.pdf, p.12]"
    answer = append_citation_if_missing("分页使用页表。", evidence)
    assert citation_correctness(answer, evidence)["citation_correctness"] == 1.0


def test_wrong_page_is_not_a_correct_citation():
    evidence = [{"source_path": "课件/内存.pdf", "page": 12}]
    assert citation_correctness("见 [课件/内存.pdf, p.13]", evidence)["citation_correctness"] == 0.0


def test_evaluate_cases_separates_recall_and_refusal():
    def fake_search(query, top_k, subject):
        if "不存在" in query:
            return []
        return [{"source_path": "a.pdf", "page": 2, "text": "有效证据" * 30, "score": 0.9, "chunk_id": "a"}]

    cases = [
        {"id": "a", "question": "有效问题", "expected_sources": ["a.pdf"], "expected_pages": [2]},
        {"id": "b", "question": "不存在的问题", "should_refuse": True},
    ]
    report = evaluate_cases(cases, fake_search, subject="x")
    assert report["recall_at_3"] == 1.0
    assert report["citation_correctness"] == 1.0
    assert report["refusal_accuracy"] == 1.0
