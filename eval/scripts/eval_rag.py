"""可复现 RAG 评测：python eval/scripts/eval_rag.py。"""

from __future__ import annotations

import json
import argparse
import sys
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from repo_pilot.ingest.corpus_ingest import ingest_subject  # noqa: E402
from repo_pilot.rag.evaluation import evaluate_cases  # noqa: E402
from repo_pilot.rag.retriever import clear_index_cache, search  # noqa: E402


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def build_eval_corpus(target: Path) -> None:
    """复制演示语料并生成固定两页 PDF，使页码指标走真实解析链。"""
    shutil.copytree(ROOT / "data" / "demo_corpus", target, dirs_exist_ok=True)
    import fitz

    doc = fitz.open()
    page1 = doc.new_page()
    page1.insert_text(
        (72, 72),
        "Operating Systems\nA process is a program in execution.\n"
        "Process states include ready, running, and blocked.\n"
        "FCFS and round-robin are CPU scheduling algorithms.",
        fontsize=11,
    )
    page2 = doc.new_page()
    page2.insert_text(
        (72, 72),
        "Virtual Memory\nPage tables map virtual addresses to physical addresses.\n"
        "Page replacement algorithms include FIFO, LRU, and Clock.",
        fontsize=11,
    )
    doc.save(str(target / "course_notes.pdf"))
    doc.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=ROOT / "eval" / "golden_qa.jsonl")
    parser.add_argument("--subject", default="ExamPilotGolden")
    parser.add_argument("--output", type=Path, default=ROOT / "eval" / "results" / "latest.json")
    parser.add_argument("--no-rebuild", action="store_true")
    args = parser.parse_args()

    if not args.no_rebuild:
        with tempfile.TemporaryDirectory(prefix="exampilot_eval_") as tmp:
            corpus = Path(tmp) / "corpus"
            build_eval_corpus(corpus)
            manifest = ingest_subject(args.subject, corpus)
        if not manifest.get("coverage", {}).get("checks", {}).get("index_ok"):
            raise SystemExit("索引构建失败，请检查 faiss-cpu 与 manifest warnings")
        clear_index_cache()

    report = evaluate_cases(load_jsonl(args.dataset), search, subject=args.subject)
    report["dataset"] = str(args.dataset.relative_to(ROOT))
    report["subject"] = args.subject
    report["measured_at"] = datetime.now(timezone.utc).isoformat()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        " | ".join(
            [
                f"Recall@3={report['recall_at_3']:.2%}",
                f"Recall@5={report['recall_at_5']:.2%}",
                f"MRR={report['mrr']:.3f}",
                f"Citation={report['citation_correctness']:.2%}",
                f"Refusal={report['refusal_accuracy']:.2%}",
            ]
        )
    )
    print(f"report={args.output}")


if __name__ == "__main__":
    main()
