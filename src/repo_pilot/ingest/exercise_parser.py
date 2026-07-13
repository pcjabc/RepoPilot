"""习题结构化抽取（md/txt/docx 规则 + 启发式）。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

CHOICE_RE = re.compile(r"^[【\[]?([1-9]\d*)[\.、\)]\s*(.+)", re.M)
OPTION_RE = re.compile(r"^([A-Da-d])[\.、\)]\s*(.+)", re.M)
ANSWER_RE = re.compile(r"^(?:答案|参考答案|Answer)\s*[:：]\s*(.+)", re.I | re.M)


def _read_text_file(path: Path) -> str:
    if path.suffix.lower() == ".docx":
        try:
            from docx import Document

            doc = Document(str(path))
            return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        except Exception:
            return ""
    return path.read_text(encoding="utf-8", errors="ignore")


def _guess_type(stem: str, options: list[str]) -> str:
    if options:
        return "choice"
    if "____" in stem or "（  ）" in stem or "填空" in stem:
        return "blank"
    if len(stem) > 120 or "论述" in stem or "简答" in stem:
        return "essay"
    return "short"


def _guess_origin(path: Path) -> str:
    p = str(path).lower()
    if any(k in p for k in ("真题", "往年", "试卷", "exam")):
        return "past_exam"
    if any(k in p for k in ("习题", "作业", "课后", "homework", "练习")):
        return "homework"
    return "homework"


def parse_exercises(path: Path) -> list[dict[str, Any]]:
    """从单个文件抽取题目列表。"""
    raw = _read_text_file(path)
    if not raw.strip():
        return []

    origin = _guess_origin(path)
    rel = path.name
    blocks = re.split(r"\n(?=【?\d+[\.、\)]|\d+\.\s)", raw)
    questions: list[dict[str, Any]] = []
    qidx = 0

    for block in blocks:
        block = block.strip()
        if len(block) < 8:
            continue
        m = CHOICE_RE.search(block)
        if not m:
            continue
        stem = m.group(2).strip()
        options = []
        for om in OPTION_RE.finditer(block):
            options.append(f"{om.group(1).upper()}. {om.group(2).strip()}")
        answer = ""
        am = ANSWER_RE.search(block)
        if am:
            answer = am.group(1).strip()
        qtype = _guess_type(stem, options)
        qidx += 1
        questions.append(
            {
                "id": f"{rel}#q{qidx}",
                "source_path": rel,
                "chapter": "",
                "type": qtype,
                "stem": stem,
                "options": options,
                "answer": answer,
                "explanation": "",
                "priority": 100 if origin == "past_exam" else 80,
                "origin": origin,
                "raw_block": block[:2000],
            }
        )
    return questions
