# ExamPilot 业务链路

ExamPilot 使用确定性 Workflow 处理摄取、检索、计划和学习状态；LLM 只承担回答生成、简答题辅助评分与可选大纲润色。

## 文件摄取到回答引用

```mermaid
flowchart LR
    A[资料目录] --> B[扫描扩展名]
    B --> C{文件类型}
    C -->|PDF| D[PyMuPDF 逐页解析]
    D --> E{文本稀疏}
    E -->|是且启用| F[Tesseract OCR]
    E -->|否| G[页级文本]
    F --> G
    C -->|md txt docx py| H[文本或习题解析]
    G --> I[分块并保留 page]
    H --> I
    I --> J[document_hash + index_version]
    J --> K[FAISS child/parent 索引]
    K --> L[向量 + 关键词 + RRF + 重排]
    L --> M{证据充分}
    M -->|否| N[明确拒答或显式联网]
    M -->|是| O[ContextBuilder 分区装配]
    O --> P[LLM 回答]
    P --> Q[引用补全与校验]
    Q --> R[[source_path, p.N]]
```

关键失败路径：单页解析异常记入 `failed_page_nums`；OCR 不可用进入 manifest 警告；FAISS 构建失败仍保留 chunks 并标记 `index_ok=false`；无可靠证据时不调用 LLM 猜测。

## 测验到学习状态更新

```mermaid
flowchart LR
    A[/quiz 选题] --> B[题库优先级]
    B --> C[用户作答]
    C --> D[确定性/辅助判分]
    D --> E[QuizAttempt]
    E --> F[知识点映射]
    F --> G[掌握度有界更新]
    D -->|错误| H[错误归因]
    H --> I[错题本]
    G --> J[1/3/7/14/30 天间隔]
    I --> K[review_due]
    J --> L[KnowledgeState.next_review_due]
    K --> M[考试日期驱动计划]
    L --> M
    M --> N[今日任务/薄弱点/导出]
```

掌握度、错误归因、复习间隔和排程全部由代码规则更新，并保存更新依据；模型不能直接改写学习状态。
