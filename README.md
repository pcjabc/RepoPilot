# ExamPilot — 期末复习领航 Agent

> 在 RepoPilot 骨架上演进：**用户运行时提供科目、资料、日期** | RAG + 错题本 + 快速答题

## 快速开始

```powershell
cd E:\tools\skills\repo_pilot
.\start.ps1
# 浏览器 http://localhost:8501
```

## 用户配置（运行时）

**侧边栏表单** 或聊天命令：

```
/setup 操作系统 E:/复习/OS 2026-07-20 2026-07-30
```

自动完成：资料扫描 → PDF/习题解析 → 建索引 → 生成复习计划。

## 命令

| 命令 | 作用 |
|------|------|
| `/setup 科目 路径 开始日期 考试日期` | 配置并索引资料 |
| `/plan` | 按用户日期重新生成计划 |
| `/quiz [章节]` | 开始刷题（真题>课后题>AI生成） |
| `/progress` | 今日任务 + 进度 |
| `/wrong` | 查看错题本 |
| `/export` | 导出详细 + 精简两份 Word 总结 |
| `/mindmap` | 超简思维导图（markmap md + html） |
| `/search 关键词` | 强制搜网（本地不足时也会自动搜） |
| `/coverage` | 查看 ingest 页覆盖率 / 题量报告 |
| `/ocr` | 检测本机 Tesseract / OCR 配置 |
| `/reindex` | 资料更新后重新解析 |
| `/clear` | 清空对话 |

产出物默认写到 `outputs/{科目}/`。搜网默认 DuckDuckGo（`ddgs`），结果有缓存与可信域加权；高可信条目可自动入库（`WEB_SEARCH_INGEST`）。  
PDF 稀疏页可设 `OCR_ENABLED=true`（`/ocr` 检测 Tesseract；支持 `TESSERACT_CMD`）。

## 资料目录建议

```
E:/复习/操作系统/
├── 课件/          # PDF（PPT 导出）
├── 习题/          # docx/md/txt（含答案解析）
├── 真题/
└── 笔记/
```

## 架构

- **ingest/**：PDF（PyMuPDF）+ 习题结构化 + 多科目 `data/subjects/{科目}/`
- **quiz/**：题库优先级出题 + 判分 + 错题收录
- **notes/**：科目、路径、日期、计划、错题本（CE）
- **rag/**：层级 parent→child + FAISS 稠密 / BM25 稀疏（RRF）+ 特征 rerank
- **plan/**：用户自定起止日期排计划
- **export/**：Word 详细/精简总结 + Markmap 思维导图
- **tools/**：`web_search`（本地优先，不足再搜网）

### RAG 管线（默认开启）

1. **层级检索**：先在「文档/页」parent 上粗排，再展开到 child chunks  
2. **混合索引**：FAISS（稠密）+ BM25（稀疏），用 **RRF** 融合  
3. **Rerank**：短语/标题/长度等特征二次打分后取 top_k  

可用 `.env` 中 `RAG_HYBRID` / `RAG_HIERARCHY` / `RAG_RERANK` 开关。科目资料变更后请 `/reindex`。

## 测试

```powershell
$env:PYTHONPATH = "E:\tools\skills\repo_pilot\src"
python -m pytest eval/tests/ -v
```

## 版本

- `v0.1-original` — 原版 RepoPilot（开源贡献场景）
- `feature/exam-review` — 期末复习改造（当前）
