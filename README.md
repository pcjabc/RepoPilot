# ExamPilot — 期末复习领航 Agent

> 面向大学课程资料的可追溯复习工作台：页级 RAG 引用 + 测验驱动学习状态 + 考试日期计划。

## 技术栈

Python 3.11 · Streamlit · PyMuPDF · Tesseract OCR · FAISS · scikit-learn · pytest

## 快速开始

```powershell
git clone https://github.com/pcjabc/exam-pilot.git
cd exam-pilot
py -3.11 -m pip install -r requirements.txt
Copy-Item .env.example .env
.\start.ps1
# 浏览器 http://localhost:8501
```

当前验证环境为 Python 3.11。Python 3.14 下 `faiss-cpu` 可能不可用，启动前可用 `python -c "import faiss"` 检查。

## 用户配置（运行时）

**侧边栏表单** 或聊天命令：

```
/setup 操作系统 E:/复习/OS 2026-07-20 2026-07-30
```

自动完成：资料扫描 → PDF/习题解析 → 建索引 → 生成复习计划。

PDF chunk 保存 `source_path/page/document_hash/index_version`。回答引用格式为 `[课件/文件.pdf, p.12]`；本地证据不足且无网页时明确拒答。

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
- **rag/**：按科目 FAISS；层级索引（parent→child）+ 混合检索（向量+关键词+RRF）+ 重排
- **plan/**：用户自定起止日期排计划
- **export/**：Word 详细/精简总结 + Markmap 思维导图
- **tools/**：`web_search`（本地优先，不足再搜网）

两条完整业务链路和失败分支见 [docs/architecture.md](docs/architecture.md)。逐项真实状态与限制见 [docs/audit.md](docs/audit.md)。

## 项目结构

```text
src/repo_pilot/
├── ingest/       # PDF、OCR、覆盖率与习题解析
├── rag/          # FAISS、混合召回、重排、引用和评测
├── context/      # ContextBuilder 与 token 预算
├── quiz/         # 出题、判分与学习状态更新
├── plan/         # 考试日期驱动计划
├── export/       # Word 与 Markmap 导出
└── tools/        # 联网检索与可信结果入库
eval/             # 黄金集、回归测试与指标报告
docs/             # 架构、审计、Demo 和截图
```

## 学习状态

每次作答都会形成 `QuizAttempt`，随后由确定性规则更新 `KnowledgeState`：掌握度、尝试次数、置信度、连续正确、最后复习日和下次复习日。错题归因为概念缺失、计算错误、审题错误、记忆错误或资料缺失，并使用 1/3/7/14/30 天间隔安排复习。`/plan` 会优先放入薄弱知识点、到期复习和错题复盘。

## 测试

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) "src")
py -3.11 -m pytest -q
py -3.11 eval/scripts/eval_rag.py
```

评测使用 `eval/golden_qa.jsonl`，并自动生成固定两页 PDF，使页码指标经过真实的解析、分块与检索链；分别采集 Recall@3/5、MRR、确定性 top-1 引用正确率和无依据拒答准确率，逐题报告写入 `eval/results/latest.json`。当前黄金集仅 12 条演示问题，结果只可用于代码回归，不能声称代表真实课程质量；真实科目应扩展到 30–50 条人工标注问答。

最新实测（2026-09-12，Python 3.11）：43 项 pytest 全通过；12 条黄金集上 Recall@3=100%、Recall@5=100%、MRR=1.000、确定性引用基线=100%、拒答准确率=100%。逐题证据以 `eval/results/latest.json` 为准。

三分钟演示、OCR/FAISS/联网/拒答失败注入步骤见 [docs/demo.md](docs/demo.md)。

## 失败与限制

- OCR 不可用、稀疏页、失败页和索引构建错误进入 `ingest_manifest.json`，不会静默报成功。
- 联网失败不会缓存或自动入库；本地课件与网页证据分区展示。
- 当前 `/reindex` 仍为全量重建；哈希与索引版本已落地，增量更新/删除是下一步。
- 当前状态为单用户 JSON 文件，不支持并发写；多人部署前应迁移 SQLite/PostgreSQL。

## License

[MIT](LICENSE)
