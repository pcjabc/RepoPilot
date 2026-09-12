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
    knowledge_state: dict[str, dict[str, Any]] | None = None,
    wrong_book: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    start = _parse_date(review_start)
    end = _parse_date(exam_date)
    if end < start:
        raise ValueError("考试日期不能早于复习开始日期")
    days = (end - start).days + 1
    knowledge_state = knowledge_state or {}
    wrong_book = wrong_book or []
    weak_topics = [
        name
        for name, _ in sorted(
            knowledge_state.items(), key=lambda pair: (float(pair[1].get("mastery", 1.0)), pair[0])
        )
    ]
    chapters = chapters or weak_topics or [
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
        reasons = ["章节轮换", "练习巩固"]
        if ch in knowledge_state:
            mastery = float(knowledge_state[ch].get("mastery", 0.5))
            reasons[0] = f"薄弱知识点（掌握度 {mastery:.0%}）"
        due_points = [
            name
            for name, item in knowledge_state.items()
            if item.get("next_review_due") == d.isoformat()
        ]
        due_wrongs = [
            w for w in wrong_book if not w.get("resolved") and w.get("review_due") == d.isoformat()
        ]
        if due_points:
            tasks.insert(0, "间隔复习：" + "、".join(due_points[:3]))
            reasons.insert(0, "到期复习")
        if due_wrongs:
            tasks.append(f"错题复盘 {len(due_wrongs)} 道")
            reasons.append("错题到期")
        if is_last:
            tasks = ["考前速记 + 错题过一遍", "模拟自测 1 套"]
            reasons = ["考试日前总复盘", "考试日前模拟"]
        plan.append(
            {
                "date": d.isoformat(),
                "day": i + 1,
                "chapters": [ch],
                "tasks": tasks,
                "quiz_count": 10 if not is_last else 20,
                "done": [False] * len(tasks),
                "priority_reasons": reasons,
                "estimated_minutes": max(30, int(daily_hours * 60)),
                "subject": subject,
            }
        )
    return plan
