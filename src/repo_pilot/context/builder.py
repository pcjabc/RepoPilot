"""Context Engineering：按优先级组装 LLM messages。"""

from __future__ import annotations

from typing import Any

try:
    import tiktoken
except ImportError:
    tiktoken = None  # type: ignore


SYSTEM_PROMPT = """你是 ExamPilot 期末复习领航助手。
用户会在运行时提供科目、资料路径、考试日期；你结合本地资料检索（RAG）与用户复习状态（计划、进度、错题本）回答。
引用资料时必须写出 source_path。无依据时说「资料未提及」。
答题时优先使用题库中的真题和课后习题。"""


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
        system_msg = {"role": "system", "content": SYSTEM_PROMPT}
        notes_msg = {"role": "system", "content": f"【用户复习摘要】\n{user_state_summary}"}

        rag_lines = []
        for c in rag_chunks:
            rag_lines.append(f"- [{c['source_path']}] {c['text'][:400]}")
        rag_content = "【RAG 检索】\n" + ("\n".join(rag_lines) if rag_lines else "（无检索结果）")
        rag_msg = {"role": "system", "content": rag_content}

        trimmed_recent: list[dict[str, str]] = list(recent_messages)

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
