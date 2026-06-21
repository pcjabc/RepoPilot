"""Agent 工具与主循环。"""

from __future__ import annotations

import json
import re
from typing import Any, Callable

from repo_pilot.context.builder import ContextBuilder
from repo_pilot.llm.client import chat
from repo_pilot.notes import user_state as notes
from repo_pilot.rag.retriever import build_prompt, search

ToolFn = Callable[..., Any]


def _tool_search_docs(query: str, top_k: int = 5) -> list[dict]:
    return search(query, top_k=top_k)


def _tool_get_user_progress(state: notes.UserState) -> dict:
    return {
        "goal": state.goal,
        "plan_7d": state.plan_7d,
        "progress": state.progress,
        "blockers": [b for b in state.blockers if not b.get("resolved")],
        "summary": notes.get_summary(state),
    }


def _tool_update_note(state: notes.UserState, field: str, value: Any) -> str:
    if not hasattr(state, field):
        return f"未知字段: {field}"
    setattr(state, field, value)
    notes.save(state)
    return f"已更新 {field}"


def _default_plan(goal: str) -> list[dict]:
    templates = [
        ("Fork 仓库，阅读 README，明确 Co-creation 要求", "浏览 docs/ 目录结构"),
        ("学习 Chapter8 RAG：跑通 ingest 与检索示例", "记录 embedding 配置"),
        ("学习 Chapter9 Agent：理解工具调用与 ReAct", "对比 RAG vs Context Engineering"),
        ("选定一个小 issue 或文档改进点", "在 notes 写 PR 大纲"),
        ("本地实现改动 + 自测", "补充 blockers 到笔记"),
        ("提交 PR，写清楚动机与测试", "回复 reviewer 评论"),
        ("复盘 7 天过程，更新 progress", "可选：帮他人答疑"),
    ]
    plan = []
    for day, (t1, t2) in enumerate(templates, 1):
        plan.append({"day": day, "tasks": [t1, t2], "done": [False, False]})
    _ = goal
    return plan


def _tool_generate_7day_plan(state: notes.UserState, goal: str) -> list[dict]:
    state.goal = goal
    state.plan_7d = _default_plan(goal)
    notes.save(state)
    return state.plan_7d


TOOLS: dict[str, ToolFn] = {
    "search_docs": _tool_search_docs,
    "get_user_progress": _tool_get_user_progress,
    "update_note": _tool_update_note,
    "generate_7day_plan": _tool_generate_7day_plan,
}


def _detect_intent(user_text: str) -> str:
    t = user_text.lower()
    if any(k in user_text for k in ("7天", "7 天", "计划", "/plan")):
        return "plan"
    if any(k in user_text for k in ("进度", "今天该做什么", "/progress", "卡在哪", "阻塞")):
        return "progress"
    if "区别" in user_text or "什么是" in user_text or "如何" in user_text:
        return "rag_qa"
    return "general"


class RepoPilotAgent:
    def __init__(self, state: notes.UserState) -> None:
        self.state = state
        self.recent_messages: list[dict[str, str]] = []

    def run(self, user_text: str) -> tuple[str, list[dict]]:
        """返回 (assistant_reply, rag_chunks_used)。"""
        intent = _detect_intent(user_text)
        rag_chunks: list[dict] = []

        if intent == "plan":
            goal = re.sub(r"(?i)/plan\s*", "", user_text).strip() or self.state.goal
            if not goal:
                goal = "7 天内给 hello-agents 提交 Co-creation 毕业设计 PR"
            _tool_generate_7day_plan(self.state, goal)
            reply = f"已生成 7 天计划，目标：{goal}。请查看左侧任务列表。"
            self._append_history(user_text, reply)
            return reply, rag_chunks

        if intent == "progress":
            prog = _tool_get_user_progress(self.state)
            rag_chunks = search("hello-agents contribution guide", top_k=2)
            summary = prog["summary"]
            blockers = prog["blockers"]
            btxt = "；".join(b["issue"] for b in blockers) if blockers else "当前无未解决阻塞"
            reply = f"【进度摘要】{summary}\n【未解决阻塞】{btxt}"
            if rag_chunks:
                reply += f"\n参考：{rag_chunks[0]['source_path']}"
            self._append_history(user_text, reply)
            return reply, rag_chunks

        # RAG + CE 综合问答
        query = user_text
        if "embedding" in user_text.lower():
            query += " embedding 配置"
        rag_chunks = search(query, top_k=5)
        notes_summary = notes.get_summary(self.state)

        open_blockers = [b for b in self.state.blockers if not b.get("resolved")]
        extra = ""
        if open_blockers and any(k in user_text for k in ("上次", "失败", "卡")):
            extra = "\n【历史阻塞】" + "；".join(b["issue"] for b in open_blockers)

        rag_prompt = build_prompt(user_text, rag_chunks) + extra
        messages = ContextBuilder.build(
            user_state_summary=notes_summary,
            rag_chunks=rag_chunks,
            recent_messages=self.recent_messages + [{"role": "user", "content": rag_prompt}],
        )
        reply = chat(messages)
        self._append_history(user_text, reply)
        return reply, rag_chunks

    def _append_history(self, user_text: str, reply: str) -> None:
        self.recent_messages.append({"role": "user", "content": user_text})
        self.recent_messages.append({"role": "assistant", "content": reply})
        if len(self.recent_messages) > 20:
            self.recent_messages = self.recent_messages[-20:]

    def handle_command(self, cmd: str) -> str | None:
        cmd = cmd.strip()
        if cmd.startswith("/blocker "):
            issue = cmd[len("/blocker ") :].strip()
            if issue:
                notes.add_blocker(self.state, issue)
                return f"已记录阻塞项：{issue}"
        if cmd == "/clear":
            self.recent_messages.clear()
            return "对话历史已清空（笔记保留）。"
        if cmd.startswith("/plan"):
            goal = cmd.replace("/plan", "").strip() or self.state.goal
            if not goal:
                return "请提供目标，例如：/plan 7天内提交 Co-creation PR"
            reply, _ = self.run(f"/plan {goal}")
            return reply
        if cmd == "/progress":
            reply, _ = self.run("/progress")
            return reply
        return None
