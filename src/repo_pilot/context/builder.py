"""Context Engineering：按优先级组装 LLM messages。"""

from __future__ import annotations

from typing import Any

from repo_pilot.rag.citations import citation_label

try:
    import tiktoken
except ImportError:
    tiktoken = None  # type: ignore


SYSTEM_PROMPT = """你是 ExamPilot 期末复习领航助手。
用户会在运行时提供科目、资料路径、考试日期；你优先依据本地资料检索（RAG）与用户复习状态（计划、进度、错题本）回答。
本地不足时可能附带【网络补充】：须标注来自网页的 URL，并说明与本地资料的关系；勿把网络内容冒充课件。
引用本地资料时必须使用 [source_path, p.N]；非分页资料使用 [source_path]。本地无依据且无可用网页时说「资料未提及」。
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
        web_chunks: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, str]]:
        system_msg = {"role": "system", "content": SYSTEM_PROMPT}
        notes_msg = {"role": "system", "content": f"【用户复习摘要】\n{user_state_summary}"}

        rag_lines = []
        for c in rag_chunks:
            rag_lines.append(f"- {citation_label(c)} {c['text'][:400]}")
        rag_content = "【RAG 检索】\n" + ("\n".join(rag_lines) if rag_lines else "（无检索结果）")
        rag_msg = {"role": "system", "content": rag_content}

        web_chunks = web_chunks or []
        web_lines = []
        for c in web_chunks:
            title = c.get("title") or ""
            snip = (c.get("snippet") or c.get("text") or "")[:280]
            web_lines.append(f"- [{c.get('source_path', '')}] {title}: {snip}")
        web_msg = None
        if web_lines:
            web_msg = {
                "role": "system",
                "content": "【网络补充】本地资料不足或用户要求搜网时使用：\n" + "\n".join(web_lines),
            }

        trimmed_recent: list[dict[str, str]] = list(recent_messages)

        def total_tokens(msgs: list[dict]) -> int:
            return sum(_count_tokens(m["content"]) for m in msgs)

        def assemble() -> list[dict[str, str]]:
            core = [system_msg, notes_msg, rag_msg]
            if web_msg:
                core.append(web_msg)
            return core + trimmed_recent

        messages = assemble()
        # 当前问题（最后一条）不可被历史裁剪误删。
        while total_tokens(messages) > max_tokens and len(trimmed_recent) > 1:
            trimmed_recent.pop(0)
            messages = assemble()

        if total_tokens(messages) > max_tokens:
            rag_msg["content"] = _trim_text(
                rag_msg["content"],
                max(200, max_tokens - total_tokens([system_msg, notes_msg]) - 500),
            )
            messages = assemble()

        if total_tokens(messages) > max_tokens and web_msg:
            web_msg["content"] = _trim_text(web_msg["content"], 400)
            messages = assemble()

        if total_tokens(messages) > max_tokens:
            notes_msg["content"] = _trim_text(notes_msg["content"], 300)
            messages = assemble()

        if total_tokens(messages) > max_tokens and trimmed_recent:
            fixed = total_tokens([system_msg, notes_msg, rag_msg] + ([web_msg] if web_msg else []))
            trimmed_recent[-1]["content"] = _trim_text(
                trimmed_recent[-1]["content"], max(200, max_tokens - fixed)
            )
            messages = assemble()

        return messages
