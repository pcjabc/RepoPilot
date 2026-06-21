"""建索引入口：python -m repo_pilot.ingest.ingest"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# 确保 src 在 path 中
_SRC = Path(__file__).resolve().parents[2]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from repo_pilot.config import (  # noqa: E402
    CHUNKS_PATH,
    CORPUS_PATH,
    DEFAULT_CORPUS_SUBPATHS,
    INDEX_DIR,
)
from repo_pilot.ingest.scanner import build_chunks  # noqa: E402
from repo_pilot.rag.index import build_index  # noqa: E402


def main() -> None:
    if not CORPUS_PATH.exists():
        print(f"[ERROR] CORPUS_PATH 不存在: {CORPUS_PATH}")
        print("请 clone hello-agents 并在 .env 设置 CORPUS_PATH")
        sys.exit(1)

    print(f"扫描 corpus: {CORPUS_PATH}")
    chunks = build_chunks(CORPUS_PATH, DEFAULT_CORPUS_SUBPATHS)
    if not chunks:
        print("[WARN] 未找到任何 chunk，请检查 corpus 路径与子目录")
        sys.exit(1)

    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    CHUNKS_PATH.parent.mkdir(parents=True, exist_ok=True)

    with CHUNKS_PATH.open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(f"写入 {len(chunks)} chunks -> {CHUNKS_PATH}")

    build_index(chunks)
    print("FAISS 索引构建完成")


if __name__ == "__main__":
    main()
