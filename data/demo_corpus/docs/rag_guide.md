# Chapter 8 — RAG 检索增强生成

RAG（Retrieval-Augmented Generation）通过向量检索从文档库获取相关片段，再交给 LLM 生成回答。

## 核心步骤

1. **Ingest**：扫描 `.md` / `.py`，分块（chunk_size=800, overlap=100）
2. **Embedding**：TF-IDF（免下载）或 sentence-transformers
3. **Index**：FAISS 本地向量索引
4. **Search**：混合检索（向量 + 关键词）

## embedding 配置

在 `.env` 设置 `EMBED_MODEL=tfidf` 或 `sentence-transformers`。
常见失败原因：模型未下载、维度不匹配、corpus 路径错误。

## FAISS

使用 `faiss-cpu` 构建 `IndexFlatIP`，检索前对向量 L2 归一化。
