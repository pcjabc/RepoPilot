"""全局配置，从 .env 加载。"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
INDEX_DIR = DATA_DIR / "index"
USERS_DIR = DATA_DIR / "users"
CHUNKS_PATH = DATA_DIR / "chunks.jsonl"
FAISS_PATH = INDEX_DIR / "faiss.index"
META_PATH = INDEX_DIR / "meta.json"

CORPUS_PATH = Path(os.getenv("CORPUS_PATH", "E:/projects/hello-agents"))
EMBED_MODEL = os.getenv("EMBED_MODEL", "tfidf").lower()
LLM_MODEL_ID = os.getenv("LLM_MODEL_ID", "gpt-4o-mini")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")

# 默认 corpus 子路径（相对 CORPUS_PATH）
DEFAULT_CORPUS_SUBPATHS = [
    "docs",
    "code/chapter8",
    "code/chapter9",
    "README.md",
]

CHUNK_SIZE = 800
CHUNK_OVERLAP = 100
