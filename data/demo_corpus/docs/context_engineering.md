# Chapter 9 — Context Engineering

Context Engineering（上下文工程）关注如何在多轮、跨天对话中**结构化注入**用户状态，
而非仅依赖 RAG 检索文档。

## 与 RAG 的区别

| 维度 | RAG | Context Engineering |
|------|-----|---------------------|
| 数据来源 | 外部文档 corpus | 用户笔记、计划、阻塞项 |
| 时效 | 静态文档 | 动态进度，跨会话延续 |
| 用途 | 事实问答 | 目标追踪、计划执行 |

## Agent 工具

- `search_docs`：RAG 检索
- `get_user_progress`：读取笔记摘要
- `update_note`：更新目标/进度
- `generate_7day_plan`：生成 7 天计划

## ReAct

ReAct 循环：Reason → Act（调用工具）→ Observe → 再 Reason。
