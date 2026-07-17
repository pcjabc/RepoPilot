# ExamPilot 交接上下文（期末复习 Agent）

> 用途：在**新对话**中 `@EXAMPILOT_HANDOFF.md` 继续开发。  
> 原对话（RepoPilot · 开源贡献原版）保留 hello-agents / 开源贡献场景相关内容。

## 定位

**ExamPilot** = 在 RepoPilot 骨架上演进的期末复习领航 Agent。

- **用户运行时提供**：科目名、资料路径、复习起止/考试日期（不绑死某门课）
- **本地资料优先**：课件 PDF、习题（选择/填空/简答/大题）、真题
- **网络搜索**：本地 RAG 不足时再 `web_search`（缓存 + 可信域加权）
- **产出物**：详细/精简 Word、超简思维导图、快速答题、错题本、用户日期计划、覆盖率报告

## 代码位置与 Git

| 项 | 值 |
|----|-----|
| 根目录 | `E:\tools\skills\repo_pilot` |
| 功能分支 | `feature/exam-review` |
| 原版备份标签 | `v0.1-original`（改造前快照） |
| GitHub | https://github.com/pcjabc/RepoPilot |
| 最新功能 | OCR/覆盖率、PDF 习题、搜网缓存（本文件随提交更新） |

工作区确认：

```powershell
cd E:\tools\skills\repo_pilot
git checkout feature/exam-review
git status
```

## 需求共识（用户已确认）

1. **科目 / 资料 / 日期**：由最终用户交给 Agent（`/setup` 或侧边栏）
2. **资料格式**：全套 PPT 课件（PDF）+ 多题型习题
3. **网络**：本地优先，不足或用户要求时搜网
4. **解析**：页级覆盖率 + 题量校验（非口头 100%）
5. **产出**：详细/精简 Word；超简思维导图
6. **答题**：课后题/往年题优先；错题本
7. **计划**：用户自定时间范围排计划

## 已实现（feature/exam-review）

### 核心复习流
- `/setup` → ingest → UserState → 计划
- 多科目隔离 `data/subjects/{科目}/`
- 题库优先答题 + 错题本 + 用户日期计划
- Streamlit：聊天 / 答题 / 错题本 + 侧边栏

### 导出
- `/export` 详细 + 精简 Word
- `/mindmap` 超简 markmap（md + html）

### 搜网
- 本地不足自动搜；`/search` /「搜一下」强制
- `ddgs`（DuckDuckGo）；可选 brave / mock / off
- 文件缓存 `data/cache/web_search/` + 可信域过滤

### Ingest 质量
- PDF 稀疏/空页统计；`OCR_ENABLED=true` 时 OCR 复检（需 Tesseract）
- `ingest_manifest.json` 含 `coverage`（页覆盖率、题型/来源统计、warnings、checks）
- `/coverage` 查看报告
- PDF 习题结构化（题号/选项/答案/解析；路径关键词或正文像题库均解析）

### 命令一览

| 命令 | 作用 |
|------|------|
| `/setup 科目 路径 YYYY-MM-DD YYYY-MM-DD` | 配置并索引 |
| `/plan` | 重生成计划 |
| `/quiz [章节]` | 刷题 |
| `/progress` | 今日任务 + 进度 |
| `/wrong` | 错题本 |
| `/search 关键词` | 强制搜网 |
| `/export` | 详细+精简 Word |
| `/mindmap` | 超简思维导图 |
| `/coverage` | ingest 覆盖率报告 |
| `/reindex` | 重解析 |
| `/clear` | 清空对话 |

### 启动

```powershell
cd E:\tools\skills\repo_pilot
.\start.ps1
# http://localhost:8501
```

### 测试

```powershell
$env:PYTHONPATH = "E:\tools\skills\repo_pilot\src"
python -m pytest eval/tests/ -v
```

## 已补齐（鲁棒性）

- FAISS：`rag/faiss_io.py` Windows 非 ASCII 路径临时目录桥接
- 搜网入库：`tools/web_ingest.py` + `WEB_SEARCH_INGEST`（高可信自动写入 chunks）
- OCR：`ingest/ocr_env.py` 自动探测 / `TESSERACT_CMD`；命令 `/ocr`
- RAG 进阶：层级索引（parent→child）+ 混合检索（向量+关键词+RRF）+ 特征/可选 CE 重排

## 可选后续（环境 / 发布）

1. 本机安装 [Tesseract](https://github.com/tesseract-ocr/tesseract)（勾选 `chi_sim`）后设 `OCR_ENABLED=true`
2. 推送 `feature/exam-review` 与标签 `v0.1-original` 到 GitHub
3. 可选 `RAG_RERANKER=cross-encoder`（需 `sentence-transformers`）

## 关键文件

```
src/repo_pilot/
  app.py agent/agent.py
  notes/user_state.py subject_paths.py config.py
  ingest/{corpus_ingest,pdf_parser,exercise_parser,coverage}.py
  export/{outline,word_export,mindmap}.py
  tools/web_search.py
  quiz/ plan/ rag/
```

## 与原版边界

| 原版 `v0.1-original` | 本分支 ExamPilot |
|---------------------|------------------|
| hello-agents / 开源贡献 UX | 期末复习：setup / 答题 / 导出 / 搜网 |
| GitHub main 备份 | `feature/exam-review` 继续迭代 |
