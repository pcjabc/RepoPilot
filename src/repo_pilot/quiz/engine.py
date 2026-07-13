"""快速答题：题库优先，无题则 LLM 生成。"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from repo_pilot.config import ORIGIN_PRIORITY
from repo_pilot.llm.client import chat
from repo_pilot.subject_paths import subject_questions


def load_questions(subject: str) -> list[dict[str, Any]]:
    path = subject_questions(subject)
    if not path.exists():
        return []
    items = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            items.append(json.loads(line))
    return items


def pick_questions(
    subject: str,
    chapter: str = "",
    n: int = 10,
    types: list[str] | None = None,
) -> list[dict[str, Any]]:
    pool = load_questions(subject)
    if chapter:
        pool = [q for q in pool if chapter in q.get("chapter", "") or chapter in q.get("stem", "")]
    if types:
        pool = [q for q in pool if q.get("type") in types]

    picked: list[dict] = []
    for origin in sorted(ORIGIN_PRIORITY, key=lambda k: ORIGIN_PRIORITY[k], reverse=True):
        sub = [q for q in pool if q.get("origin") == origin]
        random.shuffle(sub)
        for q in sub:
            if q not in picked:
                picked.append(q)
            if len(picked) >= n:
                return picked[:n]

    if len(picked) < n:
        picked.extend(_llm_generate(subject, chapter, n - len(picked)))
    return picked[:n]


def _llm_generate(subject: str, chapter: str, n: int) -> list[dict[str, Any]]:
    prompt = (
        f"为科目「{subject}」章节「{chapter or '综合'}」生成 {n} 道复习题。\n"
        "以 JSON 数组返回，每项含 type(stem/options/answer)，type 为 choice|blank|short。"
    )
    raw = chat([{"role": "user", "content": prompt}])
    try:
        start, end = raw.find("["), raw.rfind("]") + 1
        data = json.loads(raw[start:end])
    except Exception:
        return [
            {
                "id": f"gen_{i}",
                "type": "short",
                "stem": f"请简述 {subject} 中 {chapter or '核心'} 的一个要点（自动生成）",
                "options": [],
                "answer": "",
                "origin": "generated",
                "priority": 20,
                "source_path": "generated",
            }
            for i in range(n)
        ]
    out = []
    for i, q in enumerate(data):
        out.append(
            {
                "id": f"gen_{i}",
                "type": q.get("type", "short"),
                "stem": q.get("stem", ""),
                "options": q.get("options", []),
                "answer": q.get("answer", ""),
                "origin": "generated",
                "priority": 20,
                "source_path": "generated",
            }
        )
    return out


class QuizSession:
    def __init__(self, subject: str, questions: list[dict]) -> None:
        self.subject = subject
        self.questions = questions
        self.index = 0
        self.results: list[dict] = []

    @property
    def current(self) -> dict | None:
        if self.index < len(self.questions):
            return self.questions[self.index]
        return None

    def submit(self, user_answer: str, grader) -> dict:
        q = self.current
        if not q:
            return {"done": True}
        result = grader.grade(q, user_answer)
        self.results.append(result)
        self.index += 1
        return result

    @property
    def finished(self) -> bool:
        return self.index >= len(self.questions)
