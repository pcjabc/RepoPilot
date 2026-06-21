# RepoPilot — 开源贡献领航 Agent

> RAG + Context Engineering 综合实践 | 帮助开发者 **7 天内** 学习并向 `hello-agents` 提交 PR

## 架构

```mermaid
flowchart TB
    subgraph UI["Streamlit UI"]
        SB[侧边栏: 目标/计划/阻塞]
        CHAT[聊天区 + 命令]
    end

    subgraph Agent["agent/"]
        INT[意图识别]
        TOOLS[工具: search_docs / get_progress / update_note / plan]
    end

    subgraph CE["notes/ + context/"]
        US[UserState JSON]
        CB[ContextBuilder 优先级裁剪]
    end

    subgraph RAG["rag/ + ingest/"]
        ING[ingest.py 分块索引]
        SR[search + build_prompt]
        FAISS[(FAISS 本地索引)]
    end

    subgraph LLM["llm/"]
        API[OpenAI 兼容 API]
    end

    CHAT --> INT
    INT --> TOOLS
    TOOLS --> SR
    TOOLS --> US
    SR --> FAISS
    ING --> FAISS
    INT --> CB
    CB --> US
    CB --> SR
    CB --> API
    SB --> US
```

## 目录树

```
repo_pilot/
├── README.md
├── requirements.txt
├── .env.example
├── start.ps1                 # PowerShell 一键启动
├── data/
│   ├── chunks.jsonl          # ingest 输出
│   ├── demo_corpus/          # hello-agents 未就绪时的演示 corpus
│   ├── index/                # FAISS + embedder
│   └── users/                # 用户状态 JSON
├── eval/
│   ├── qa.json               # 10 条评估问答
│   ├── scripts/eval_rag.py
│   └── tests/test_rag.py
└── src/repo_pilot/
    ├── app.py                # Streamlit 入口
    ├── config.py
    ├── ingest/
    │   ├── scanner.py        # 扫描 .md/.py + 分块
    │   └── ingest.py         # 建索引 CLI
    ├── rag/
    │   ├── embedder.py       # TF-IDF / sentence-transformers
    │   ├── index.py          # FAISS
    │   └── retriever.py        # search + build_prompt
    ├── notes/
    │   └── user_state.py     # CE 用户状态
    ├── context/
    │   └── builder.py        # ContextBuilder
    ├── agent/
    │   └── agent.py          # 工具 + 主 Agent
    └── llm/
        └── client.py         # OpenAI 兼容客户端
```

## 安装（Windows PowerShell）

### 0. Clone corpus（国内镜像，推荐）

GitHub 网络不通时，用 Gitee 镜像：

```powershell
cd E:\tools\skills\repo_pilot
.\scripts\clone_corpus.ps1
# 等价于：
# git clone --depth 1 https://gitee.com/yinlingchaoliu/hello-agents.git E:\projects\hello-agents
```

### 1. 环境与索引

```powershell
cd E:\tools\skills\repo_pilot
Copy-Item .env.example .env
# 编辑 .env：填写 LLM_API_KEY、LLM_BASE_URL；CORPUS_PATH 默认 E:/projects/hello-agents

python -m pip install -r requirements.txt
$env:PYTHONPATH = "E:\tools\skills\repo_pilot\src"
$env:CORPUS_PATH = "E:\projects\hello-agents"
python -m repo_pilot.ingest.ingest
```

若 corpus 仍未就绪，可临时用内置 demo：

```powershell
$env:CORPUS_PATH = "E:\tools\skills\repo_pilot\data\demo_corpus"
python -m repo_pilot.ingest.ingest
```

## 一键启动

```powershell
.\start.ps1
# 等价于：streamlit run src/repo_pilot/app.py
```

## Demo 用户故事

| 天 | 用户输入 | 系统行为 |
|----|----------|----------|
| Day1 | 「我想 7 天内给 hello-agents 提 Co-creation PR」 | `/plan` → 写入 `plan_7d`，侧边栏显示任务 |
| Day3 | 「RAG 和 CE 区别？上次 embedding 失败了」 | 读 `blockers` + RAG 检索 Ch8/Ch9 → 连续上下文 |
| Day5 | 「我今天该做什么？」 | 只读 CE 进度/计划，必要时 RAG 补链接 |

### 聊天命令

- `/plan [目标]` — 生成 7 天计划
- `/progress` — 查看进度与阻塞
- `/blocker <描述>` — 记录阻塞项
- `/clear` — 清空对话历史（笔记保留）

## 评估

```powershell
$env:PYTHONPATH = "E:\tools\skills\repo_pilot\src"
python -m pytest eval/tests/test_rag.py -v
python eval/scripts/eval_rag.py
```

## 验收 Checklist

- [ ] 首次运行 ingest 可索引本地 corpus
- [ ] 问答带至少 1 条文件路径引用
- [ ] 说「我上次卡在哪」能读出 blockers
- [ ] `/plan` 后侧边栏显示 7 天任务
- [ ] 长对话不爆 token（ContextBuilder 裁剪生效）
- [ ] PowerShell 一键启动命令可跑通

## 环境变量

| 变量 | 说明 |
|------|------|
| `LLM_MODEL_ID` | 模型 ID |
| `LLM_API_KEY` | API Key |
| `LLM_BASE_URL` | OpenAI 兼容端点（ModelScope/DeepSeek 等） |
| `EMBED_MODEL` | `tfidf`（默认）或 `sentence-transformers` |
| `CORPUS_PATH` | hello-agents 本地路径 |

## 简历 Bullet（示例）

- 自研 **RepoPilot** 开源贡献 Agent，整合 RAG（FAISS + 混合检索）与 Context Engineering（7 天计划/阻塞项 JSON 持久化），评估 **top3 命中率 xx%**
- 设计 **ContextBuilder** 四级优先级裁剪（system > notes > RAG > history），长对话 token 控制在 **6000** 以内，内存占用降低 **xx%**
- 实现 Streamlit 多轮对话 UI + 4 工具 Agent，支持 `/plan` `/blocker` 等命令，帮助用户 **7 天**内完成 hello-agents **Co-creation PR** 闭环

## License

MIT
