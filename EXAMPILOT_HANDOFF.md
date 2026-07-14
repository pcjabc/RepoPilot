# ExamPilot 交接上下文（期末复习 Agent）

> 用途：在**新对话**中 `@EXAMPILOT_HANDOFF.md` 继续开发。  
> 原对话（RepoPilot · 开源贡献原版）保留 hello-agents / 开源贡献场景相关内容。

## 定位

**ExamPilot** = 在 RepoPilot 骨架上演进的期末复习领航 Agent。

- **用户运行时提供**：科目名、资料路径、复习起止/考试日期（不绑死某门课）
- **本地资料优先**：课件 PDF、习题（选择/填空/简答/大题）、真题
- **网络搜索**：本地 RAG 不足时自动 `web_search`（DuckDuckGo/`ddgs`）；`/search` 强制搜网
- **产出物（部分未做）**：详细/精简 Word、超简思维导图、快速答题、错题本、用户日期计划

## 代码位置与 Git

| 项 | 值 |
|----|-----|
| 根目录 | `E:\tools\skills\repo_pilot` |
| 功能分支 | `feature/exam-review` |
| 原版备份标签 | `v0.1-original`（改造前快照） |
| GitHub | https://github.com/pcjabc/RepoPilot （原版 main 曾推送；标签/新分支可能因网络未 push） |
| 最新 commit（本机） | `feat: ExamPilot exam-review mode...`（`75b4850` 左右） |

工作区干净时确认：

```powershell
cd E:\tools\skills\repo_pilot
git checkout feature/exam-review
git status
```

## 需求共识（用户已确认）

1. **科目 / 资料 / 日期**：由最终用户交给 Agent（`/setup` 或侧边栏），不是写死在 `.env`
2. **资料格式**：全套 PPT 课件（PDF，需精准解析）、课上课后习题（多题型）
3. **网络**：本地优先；不足或用户要求时搜网补充（已实现）
4. **解析**：力求全量入库；工程上用页级覆盖率 + 题量校验，而非口头 100%
5. **产出**：详细总结 Word + 精简总结 Word（用户自选）；超简思维导图（待实现）
6. **答题**：课后题/往年题最高优先级，没有才 AI 出题；错题本
7. **计划**：用户自定时间范围，按天数排计划

## 已实现（P0，在 feature/exam-review）

- `/setup 科目 路径 开始日期 考试日期` → 校验路径 → ingest → 写 UserState → 生成计划
- 多科目隔离：`data/subjects/{科目}/`（chunks、questions、FAISS）
- PDF：`ingest/pdf_parser.py`（PyMuPDF）
- 习题：`ingest/exercise_parser.py`（md/txt/docx 规则抽取）
- 统一 ingest：`ingest/corpus_ingest.py`
- 题库优先出题：`quiz/engine.py`（past_exam > homework > generated）
- 判分 + 错题收录：`quiz/grader.py` + `notes.user_state.add_wrong`
- 用户日期计划：`plan/generator.py`
- Streamlit：聊天 / 答题 / 错题本 Tab + 侧边栏配置
- 测试：`eval/tests/` 共 8 条曾全绿（含 `test_exam.py`）

### 命令一览

| 命令 | 作用 |
|------|------|
| `/setup 科目 路径 YYYY-MM-DD YYYY-MM-DD` | 配置并索引 |
| `/plan` | 按已存日期重生成计划 |
| `/quiz [章节]` | 刷题 |
| `/progress` | 今日任务 + 进度 |
| `/wrong` | 错题本 |
| `/reindex` | 资料更新后重解析 |
| `/clear` | 清空对话（保留笔记） |
| `/export` | 详细 + 精简两份 Word → `outputs/{科目}/` |
| `/mindmap` | 超简 markmap（`.md` + `.html`） |
| `/search 关键词` | 强制搜网（也可说「搜一下…」） |

### 启动

```powershell
cd E:\tools\skills\repo_pilot
.\start.ps1
# http://localhost:8501
```

LLM：DeepSeek，配置在本地 `.env`（勿提交；`.gitignore` 已忽略）。

## 已实现（导出 / 搜网）

- `/export`：`export/word_export.py` + `export/outline.py`
- `/mindmap`：`export/mindmap.py`
- `tools/web_search.py`：本地优先；`WEB_SEARCH_AUTO`；provider=`duckduckgo|brave|mock|off`
- 测试：`eval/tests/test_export.py`、`eval/tests/test_web_search.py`

## 未实现（下一阶段建议顺序）

1. PDF OCR 复检 + `ingest_manifest` 覆盖率报告细化
2. 习题从 PDF 更准的结构化（现主要靠 docx/md）
3. 搜网结果缓存 / 引文可信度过滤（可选）

## 关键文件

```
src/repo_pilot/
  app.py                 # Streamlit ExamPilot UI
  agent/agent.py         # ExamPilotAgent
  notes/user_state.py    # subject/corpus/dates/wrong_book/plan_review
  subject_paths.py       # 多科目路径
  ingest/corpus_ingest.py
  ingest/pdf_parser.py
  ingest/exercise_parser.py
  quiz/engine.py
  quiz/grader.py
  plan/generator.py
  export/outline.py      # 按资料分节抽要点
  export/word_export.py  # 详细/精简 Word
  export/mindmap.py      # markmap md/html
  tools/web_search.py    # 本地优先搜网
  rag/retriever.py       # search(..., subject=)
  rag/index.py           # build_subject_index
  config.py
README.md                # 已改写为 ExamPilot 说明
.env.example
```

## 给新对话的第一条消息（可复制）

```
继续开发 ExamPilot（期末复习 Agent）。
工作目录：E:\tools\skills\repo_pilot
分支：feature/exam-review
请先 Read @EXAMPILOT_HANDOFF.md，确认当前进度后：
实现 PDF OCR 复检与 ingest 覆盖率报告细化。
不要回退到 hello-agents 开源贡献产品叙事；原版用标签 v0.1-original。
```

## 与本对话的边界

| 本对话（已改名） | 新对话 |
|------------------|--------|
| RepoPilot 从 0 搭建、hello-agents corpus、RAG+CE 原版模块 | ExamPilot 复习版改造与后续功能 |
| 介绍指令、演示教程（开源贡献 UX） | `/setup`、答题、错题本、导出 |
| GitHub 备份原版 main | 继续在 `feature/exam-review` 开发 |
