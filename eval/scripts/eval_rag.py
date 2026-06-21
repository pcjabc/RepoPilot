"""RAG 评估脚本：python eval/scripts/eval_rag.py"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from repo_pilot.rag.retriever import search  # noqa: E402


def eval_top3_hit_rate(qa_path: Path) -> float:
    items = json.loads(qa_path.read_text(encoding="utf-8"))
    hits = 0
    for item in items:
        results = search(item["question"], top_k=3)
        sources = " ".join(r["source_path"] for r in results)
        keywords = item.get("keywords", [])
        expected = item.get("expected_sources", [])
        kw_ok = any(k.lower() in sources.lower() or k in " ".join(r["text"] for r in results) for k in keywords)
        src_ok = any(e.lower() in sources.lower() for e in expected)
        if kw_ok or src_ok:
            hits += 1
    return hits / len(items) if items else 0.0


def main() -> None:
    qa_path = ROOT / "eval" / "qa.json"
    rate = eval_top3_hit_rate(qa_path)
    print(f"top3_hit_rate: {rate:.2%}")
    print(f"({int(rate * 10)}/10 条在 top3 命中关键词或预期路径)")


if __name__ == "__main__":
    main()
