"""测试本地优先 web_search。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from repo_pilot.agent.agent import ExamPilotAgent  # noqa: E402
from repo_pilot.notes.user_state import UserState  # noqa: E402
from repo_pilot.tools.web_search import (  # noqa: E402
    extract_search_query,
    local_rag_sufficient,
    wants_web_search,
    web_search,
)


def test_local_rag_sufficient_empty():
    assert not local_rag_sufficient([])
    assert not local_rag_sufficient([{"score": 0.01, "text": "短"}])
    assert local_rag_sufficient(
        [{"score": 0.5, "text": "x" * 200}, {"score": 0.2, "text": "y" * 50}]
    )


def test_wants_and_extract_query():
    assert wants_web_search("/search 进程调度")
    assert wants_web_search("搜一下 虚拟内存")
    assert not wants_web_search("什么是进程")
    assert extract_search_query("/search 进程调度") == "进程调度"
    assert "虚拟内存" in extract_search_query("搜一下 虚拟内存")


def test_web_search_mock_provider():
    hits = web_search("分页", provider="mock", subject="OS")
    assert len(hits) == 1
    assert hits[0]["doc_type"] == "web"
    assert "source_path" in hits[0]


def test_web_search_off():
    assert web_search("anything", provider="off") == []


def test_agent_auto_web_when_local_weak(monkeypatch):
    agent = ExamPilotAgent(UserState(user_id="t_web", subject="OS", corpus_path="x", exam_date="2026-07-30"))
    from repo_pilot.agent import agent as agent_mod

    monkeypatch.setattr(agent_mod, "search", lambda *a, **k: [])
    monkeypatch.setattr(agent_mod, "WEB_SEARCH_AUTO", True)
    monkeypatch.setattr(
        agent_mod,
        "web_search",
        lambda query, max_results=5, subject="": [
            {
                "title": "demo",
                "url": "https://example.com/a",
                "snippet": "about paging",
                "source_path": "https://example.com/a",
                "text": "demo\nabout paging",
                "chunk_id": "web::a",
                "doc_type": "web",
                "score": 0.5,
            }
        ],
    )
    monkeypatch.setattr(agent_mod, "chat", lambda messages, temperature=0.3: "网页补充：example.com")

    reply, sources = agent._rag_answer("什么是稀有冷门概念xyz")
    assert "网页" in reply or "example" in reply.lower()
    assert any("example.com" in (s.get("source_path") or "") for s in sources)


def test_agent_skip_web_when_local_ok(monkeypatch):
    agent = ExamPilotAgent(UserState(user_id="t_web2", subject="OS", corpus_path="x", exam_date="2026-07-30"))
    from repo_pilot.agent import agent as agent_mod

    called = {"web": 0}
    monkeypatch.setattr(
        agent_mod,
        "search",
        lambda *a, **k: [{"score": 0.8, "text": "丰富本地内容" * 20, "source_path": "课件/a.md", "chunk_id": "1"}],
    )
    monkeypatch.setattr(agent_mod, "WEB_SEARCH_AUTO", True)

    def _ws(*a, **k):
        called["web"] += 1
        return []

    monkeypatch.setattr(agent_mod, "web_search", _ws)
    monkeypatch.setattr(agent_mod, "chat", lambda messages, temperature=0.3: "本地回答")

    reply, sources = agent._rag_answer("进程是什么")
    assert called["web"] == 0
    assert reply.startswith("本地回答")
    assert "[课件/a.md]" in reply
    assert sources[0]["source_path"] == "课件/a.md"


def test_search_command(monkeypatch):
    agent = ExamPilotAgent(UserState(user_id="t_web3", subject="OS", corpus_path="x", exam_date="2026-07-30"))
    from repo_pilot.agent import agent as agent_mod

    monkeypatch.setattr(agent_mod, "search", lambda *a, **k: [])
    monkeypatch.setattr(
        agent_mod,
        "web_search",
        lambda query, max_results=5, subject="": [
            {
                "title": "forced",
                "snippet": "ok",
                "source_path": "https://example.com/f",
                "text": "forced",
                "chunk_id": "w",
            }
        ],
    )
    monkeypatch.setattr(agent_mod, "chat", lambda messages, temperature=0.3: "强制搜网结果")
    reply = agent.handle_command("/search 死锁")
    assert reply == "强制搜网结果"


def test_failed_web_search_does_not_bypass_refusal(monkeypatch):
    agent = ExamPilotAgent(UserState(user_id="t_web4", subject="OS", corpus_path="x", exam_date="2026-07-30"))
    from repo_pilot.agent import agent as agent_mod

    monkeypatch.setattr(agent_mod, "search", lambda *a, **k: [])
    monkeypatch.setattr(
        agent_mod,
        "web_search",
        lambda *a, **k: [{"title": "网络搜索失败", "source_path": "网络搜索失败", "text": "TimeoutError"}],
    )
    monkeypatch.setattr(agent_mod, "chat", lambda *a, **k: (_ for _ in ()).throw(AssertionError("不应调用 LLM")))
    reply, sources = agent._rag_answer("/search 不存在的问题")
    assert "资料未提及" in reply
    assert "联网检索也失败" in reply
