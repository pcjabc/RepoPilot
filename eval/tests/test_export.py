"""测试 Word 导出与超简思维导图。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from repo_pilot.agent.agent import ExamPilotAgent  # noqa: E402
from repo_pilot.export.mindmap import export_mindmap, outline_to_markmap_md  # noqa: E402
from repo_pilot.export.outline import build_outline_heuristic  # noqa: E402
from repo_pilot.export.word_export import export_word  # noqa: E402
from repo_pilot.notes.user_state import UserState  # noqa: E402
from repo_pilot.subject_paths import ensure_subject_dirs, subject_chunks  # noqa: E402


SUBJECT = "_pytest_export"


def _seed_chunks() -> None:
    ensure_subject_dirs(SUBJECT)
    rows = [
        {
            "chunk_id": "ch1#0",
            "source_path": "课件/第一章进程.md",
            "text": "# 第一章 进程\n\n进程是程序的一次执行过程。\n\n## 进程状态\n\n就绪、运行、阻塞是三种基本状态。\n上下文切换会保存寄存器。",
        },
        {
            "chunk_id": "ch1#1",
            "source_path": "课件/第一章进程.md",
            "text": "进程调度算法包括 FCFS、短作业优先、时间片轮转。\n优先级调度可抢占或非抢占。",
        },
        {
            "chunk_id": "ch2#0",
            "source_path": "课件/第二章内存.md",
            "text": "# 第二章 内存管理\n\n分页把地址空间分成固定大小页。\n页表完成逻辑地址到物理地址的映射。\n缺页中断会触发页面置换。",
        },
    ]
    with subject_chunks(SUBJECT).open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def test_outline_heuristic_sections():
    _seed_chunks()
    outline = build_outline_heuristic(SUBJECT)
    assert outline["subject"] == SUBJECT
    assert len(outline["sections"]) >= 2
    first = outline["sections"][0]
    assert first["bullets_concise"]
    assert len(first["bullets_mindmap"]) <= 3


def test_export_word_two_files(tmp_path, monkeypatch):
    _seed_chunks()
    from repo_pilot import config
    from repo_pilot import subject_paths

    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(subject_paths, "OUTPUT_DIR", tmp_path)

    result = export_word(SUBJECT, state_meta={"exam_date": "2026-07-30"}, use_llm=False)
    assert result["detailed"].exists()
    assert result["concise"].exists()
    assert result["detailed"].stat().st_size > 1000
    assert result["concise"].stat().st_size > 800
    assert result["section_count"] >= 2


def test_export_mindmap_md_html(tmp_path, monkeypatch):
    _seed_chunks()
    from repo_pilot import config
    from repo_pilot import subject_paths

    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(subject_paths, "OUTPUT_DIR", tmp_path)

    result = export_mindmap(SUBJECT, use_llm=False)
    md_path = Path(result["markdown"])
    html_path = Path(result["html"])
    assert md_path.exists()
    assert html_path.exists()
    md = md_path.read_text(encoding="utf-8")
    assert md.startswith(f"# {SUBJECT}")
    assert "## " in md
    html = html_path.read_text(encoding="utf-8")
    assert "markmap" in html
    assert SUBJECT in html


def test_markmap_md_is_shallow():
    outline = {
        "subject": "OS",
        "sections": [
            {"title": "进程", "bullets_mindmap": ["状态", "调度", "切换", "多余应被截断在导出侧"]},
            {"title": "内存", "bullets_mindmap": ["分页", "页表"]},
        ],
    }
    # outline_to_markmap_md 使用 bullets_mindmap 原样；超简约束在 build 阶段
    md = outline_to_markmap_md(outline)
    assert md.count("## ") == 2


def test_agent_export_commands(tmp_path, monkeypatch):
    _seed_chunks()
    from repo_pilot import config
    from repo_pilot import subject_paths

    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(subject_paths, "OUTPUT_DIR", tmp_path)

    agent = ExamPilotAgent(UserState(user_id="test_export", subject=SUBJECT, corpus_path="x", exam_date="2026-07-30"))
    # 跳过 LLM 精炼：monkeypatch build_outline 入口较重，直接测 handle 返回含路径
    from repo_pilot.agent import agent as agent_mod

    monkeypatch.setattr(
        agent_mod,
        "export_word",
        lambda subject, state_meta=None, use_llm=True: {
            "detailed": tmp_path / "d.docx",
            "concise": tmp_path / "c.docx",
            "outline_source": "heuristic",
            "section_count": 2,
        },
    )
    (tmp_path / "d.docx").write_bytes(b"x")
    (tmp_path / "c.docx").write_bytes(b"x")
    reply = agent.handle_command("/export")
    assert "详细" in reply and "精简" in reply

    monkeypatch.setattr(
        agent_mod,
        "export_mindmap",
        lambda subject, use_llm=True, state_meta=None: {
            "markdown": tmp_path / "m.md",
            "html": tmp_path / "m.html",
            "section_count": 2,
        },
    )
    reply2 = agent.handle_command("/mindmap")
    assert "思维导图" in reply2
