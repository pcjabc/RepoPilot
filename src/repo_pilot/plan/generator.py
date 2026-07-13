"""复习计划生成（用户自定起止日期）。"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any


def _parse_date(s: str) -> date:
    return date.fromisoformat(s)


def generate_review_plan(
    subject: str,
    review_start: str,
    exam_date: str,
    chapters: list[str] | None = None,
    daily_hours: float = 2.0,
) -> list[dict[str, Any]]:
    start = _parse_date(review_start)
    end = _parse_date(exam_date)
    if end < start:
        start, end = end, start
    days = (end - start).days + 1
    chapters = chapters or [
        "基础概念梳理",
        "核心章节精读",
        "习题刷题",
        "错题回顾",
        "综合模拟",
        "考前速记",
    ]
    plan: list[dict[str, Any]] = []
    for i in range(days):
        d = start + timedelta(days=i)
        ch = chapters[i % len(chapters)]
        is_last = i == days - 1
        tasks = [
            f"复习：{ch}",
            f"刷题 5～10 道（优先真题/课后题）",
        ]
        if is_last:
            tasks = ["考前速记 + 错题过一遍", "模拟自测 1 套"]
        plan.append(
            {
                "date": d.isoformat(),
                "day": i + 1,
                "chapters": [ch],
                "tasks": tasks,
                "quiz_count": 10 if not is_last else 20,
                "done": [False, False],
                "subject": subject,
            }
        )
    return plan
