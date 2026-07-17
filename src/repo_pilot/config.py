"""全局配置，从 .env 加载。"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
SUBJECTS_DIR = DATA_DIR / "subjects"
USERS_DIR = DATA_DIR / "users"
OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", str(ROOT / "outputs")))

# 兼容旧版全局索引路径（demo / hello-agents）
INDEX_DIR = DATA_DIR / "index"
CHUNKS_PATH = DATA_DIR / "chunks.jsonl"
FAISS_PATH = INDEX_DIR / "faiss.index"
META_PATH = INDEX_DIR / "meta.json"

CORPUS_PATH = Path(os.getenv("CORPUS_PATH", ""))
EMBED_MODEL = os.getenv("EMBED_MODEL", "tfidf").lower()
LLM_MODEL_ID = os.getenv("LLM_MODEL_ID", "deepseek-chat")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1")

WEB_SEARCH_PROVIDER = os.getenv("WEB_SEARCH_PROVIDER", "duckduckgo").lower()
WEB_SEARCH_API_KEY = os.getenv("WEB_SEARCH_API_KEY", "")
# 本地 RAG 不足时才搜网；设为 false 可关闭自动搜网（仍可用 /search）
WEB_SEARCH_AUTO = os.getenv("WEB_SEARCH_AUTO", "true").lower() == "true"
# 搜网高可信结果自动写入科目 chunks（trust≥阈值）
WEB_SEARCH_INGEST = os.getenv("WEB_SEARCH_INGEST", "true").lower() == "true"
WEB_INGEST_MIN_TRUST = float(os.getenv("WEB_INGEST_MIN_TRUST", "1.0"))
OCR_ENABLED = os.getenv("OCR_ENABLED", "false").lower() == "true"
# 若设置则优先使用（Windows 自定义安装路径）
_TESS_CMD = os.getenv("TESSERACT_CMD", "").strip()
if _TESS_CMD:
    os.environ["TESSERACT_CMD"] = _TESS_CMD
_TESSDATA = os.getenv("TESSDATA_PREFIX", "").strip()
if _TESSDATA:
    os.environ["TESSDATA_PREFIX"] = _TESSDATA

DEFAULT_CORPUS_SUBPATHS = ["docs", "code/chapter8", "code/chapter9", "README.md"]

CHUNK_SIZE = 800
CHUNK_OVERLAP = 100

# RAG：层级检索 / 混合检索 / 重排
RAG_HIERARCHICAL = os.getenv("RAG_HIERARCHICAL", "true").lower() == "true"
RAG_HYBRID = os.getenv("RAG_HYBRID", "true").lower() == "true"
RAG_RERANK = os.getenv("RAG_RERANK", "true").lower() == "true"
# feature = 轻量特征重排（默认）；cross-encoder 需安装 sentence-transformers
RAG_RERANKER = os.getenv("RAG_RERANKER", "feature").lower()
RAG_PARENT_TOP_K = int(os.getenv("RAG_PARENT_TOP_K", "5"))
RAG_CANDIDATE_MULTIPLIER = int(os.getenv("RAG_CANDIDATE_MULTIPLIER", "4"))

# 题库优先级
ORIGIN_PRIORITY = {
    "past_exam": 100,
    "homework": 80,
    "courseware": 50,
    "generated": 20,
    "web": 10,
}
