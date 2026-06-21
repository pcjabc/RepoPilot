"""Context Engineering：按优先级组装 LLM messages。"""

from __future__ import annotations

from typing import Any

try:
    import tiktoken
except ImportError:
    tiktoken = None  # type: ignore


SYSTEM_PROMPT = """你是 RepoPilot，帮助开发者在 7 天内学习并向开源仓库贡献 PR。
你会结合用户笔记（目标、计划、进度、阻塞项）与 RAG 检索到的文档片段回答。
引用文档时必须写出 source_path。无依据时说「文档未提及」。
"""


def _count_tokens(text: str, enc_name: str = "cl100k_base") -> int:
    if tiktoken is None:
        return len(text) // 2
    try:
        enc = tiktoken.get_encoding(enc_name)
        return len(enc.encode(text))
    except Exception:
        return len(text) // 2


def _trim_text(text: str, budget: int) -> str:
    if _count_tokens(text) <= budget:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if _count_tokens(text[:mid]) <= budget:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo] + "…"


class ContextBuilder:
    @staticmethod
    def build(
        user_state_summary: str,
        rag_chunks: list[dict[str, Any]],
        recent_messages: list[dict[str, str]],
        max_tokens: int = 6000,
    ) -> list[dict[str, str]]:
        """
        优先级（裁剪从低到高）：recent_messages < rag_chunks < notes_summary < system
        """
        system_msg = {"role": "system", "content": SYSTEM_PROMPT}
        notes_msg = {
            "role": "system",
            "content": f"【用户笔记摘要】\n{user_state_summary}",
        }

        rag_lines = []
        for c in rag_chunks:
            rag_lines.append(f"- [{c['source_path']}] {c['text'][:400]}")
        rag_content = "【RAG 检索】\n" + ("\n".join(rag_lines) if rag_lines else "（无检索结果）")
        rag_msg = {"role": "system", "content": rag_content}

        # 从 recent 开始裁剪
        trimmed_recent: list[dict[str, str]] = []
        for m in reversed(recent_messages):
            trimmed_recent.insert(0, m)

        def total_tokens(msgs: list[dict]) -> int:
            return sum(_count_tokens(m["content"]) for m in msgs)

        messages = [system_msg, notes_msg, rag_msg] + trimmed_recent
        while total_tokens(messages) > max_tokens and len(trimmed_recent) > 0:
            trimmed_recent.pop(0)
            messages = [system_msg, notes_msg, rag_msg] + trimmed_recent

        if total_tokens(messages) > max_tokens:
            rag_msg["content"] = _trim_text(
                rag_msg["content"],
                max(200, max_tokens - total_tokens([system_msg, notes_msg]) - 500),
            )
            messages = [system_msg, notes_msg, rag_msg] + trimmed_recent

        if total_tokens(messages) > max_tokens:
            notes_msg["content"] = _trim_text(notes_msg["content"], 300)
            messages = [system_msg, notes_msg, rag_msg] + trimmed_recent

        return messages
