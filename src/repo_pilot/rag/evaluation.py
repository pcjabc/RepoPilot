"""固定黄金集上的 RAG 检索、引用与拒答评测。"""

from __future__ import annotations

from typing import Any, Callable

from repo_pilot.rag.citations import REFUSAL_TEXT, citation_correctness, citation_label
from repo_pilot.tools.web_search import local_rag_sufficient


def _matches_gold(hit: dict[str, Any], item: dict[str, Any]) -> bool:
    sources = {str(x) for x in item.get("expected_sources", [])}
    pages = {int(x) for x in item.get("expected_pages", [])}
    if str(hit.get("source_path") or "") not in sources:
        return False
    return not pages or hit.get("page") in pages


def evaluate_cases(
    cases: list[dict[str, Any]],
    search_fn: Callable[..., list[dict[str, Any]]],
    *,
    subject: str,
) -> dict[str, Any]:
    """分别统计 Recall@3/5、MRR、引用正确率与拒答准确率。"""
    answerable = [c for c in cases if not c.get("should_refuse", False)]
    refusal_cases = [c for c in cases if c.get("should_refuse", False)]
    recall_hits = {3: 0, 5: 0}
    reciprocal_ranks: list[float] = []
    citation_scores: list[float] = []
    refusal_correct = 0
    details: list[dict[str, Any]] = []

    for case in cases:
        hits = search_fn(case["question"], top_k=5, subject=subject)
        predicted_refusal = not local_rag_sufficient(hits)
        row: dict[str, Any] = {
            "id": case.get("id"),
            "should_refuse": bool(case.get("should_refuse", False)),
            "predicted_refusal": predicted_refusal,
            "top_sources": [citation_label(h) for h in hits],
        }
        if case.get("should_refuse", False):
            if predicted_refusal:
                refusal_correct += 1
            row["correct"] = predicted_refusal
        else:
            rank = next((i for i, h in enumerate(hits, 1) if _matches_gold(h, case)), None)
            for k in (3, 5):
                if rank is not None and rank <= k:
                    recall_hits[k] += 1
            reciprocal_ranks.append(1.0 / rank if rank else 0.0)
            # 离线基线把 top-1 当作回答引用；这衡量当前检索链能否给出正确引用。
            baseline_answer = REFUSAL_TEXT if predicted_refusal or not hits else f"依据：{citation_label(hits[0])}"
            score = citation_correctness(baseline_answer, [h for h in hits if _matches_gold(h, case)])
            citation_scores.append(float(score["citation_correctness"]))
            row.update({"rank": rank, "baseline_answer": baseline_answer})
        details.append(row)

    n_answerable = len(answerable) or 1
    n_refusal = len(refusal_cases) or 1
    return {
        "cases_total": len(cases),
        "answerable_total": len(answerable),
        "refusal_total": len(refusal_cases),
        "recall_at_3": recall_hits[3] / n_answerable,
        "recall_at_5": recall_hits[5] / n_answerable,
        "mrr": sum(reciprocal_ranks) / n_answerable,
        "citation_correctness": sum(citation_scores) / n_answerable,
        "refusal_accuracy": refusal_correct / n_refusal,
        "details": details,
    }
