"""OpenAI 兼容 LLM 客户端。"""

from __future__ import annotations

from typing import Any

from openai import OpenAI

from repo_pilot.config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL_ID


def get_client() -> OpenAI:
    return OpenAI(api_key=LLM_API_KEY, base_url=LLM_BASE_URL)


def chat(messages: list[dict[str, str]], temperature: float = 0.3) -> str:
    if not LLM_API_KEY or LLM_API_KEY == "your_api_key_here":
        return _mock_reply(messages)
    client = get_client()
    resp = client.chat.completions.create(
        model=LLM_MODEL_ID,
        messages=messages,
        temperature=temperature,
    )
    return resp.choices[0].message.content or ""


def _mock_reply(messages: list[dict[str, str]]) -> str:
    """无 API Key 时的离线演示回复。"""
    last = messages[-1]["content"] if messages else ""
    rag_hint = ""
    for m in messages:
        if "【RAG 检索】" in m.get("content", ""):
            for line in m["content"].splitlines():
                if line.startswith("- ["):
                    rag_hint = line.split("]")[0].strip("- [")
                    break
    if "今天该做什么" in last or "进度" in last:
        return "根据你的 7 天计划，建议今天完成未勾选的任务。查看左侧计划面板勾选已完成项。"
    if rag_hint:
        return f"（演示模式，请配置 LLM_API_KEY）依据 {rag_hint}：文档中有相关内容，请配置 API 后获取完整回答。"
    return "（演示模式）请先在 .env 配置 LLM_API_KEY 与 LLM_BASE_URL 后重试。"
