"""测验结果到学习状态的确定性更新。"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

ERROR_REASONS = {
    "concept_gap": "概念缺失",
    "calculation_error": "计算错误",
    "reading_error": "审题错误",
    "memory_error": "记忆错误",
    "material_gap": "资料缺失",
}
REVIEW_INTERVALS = (1, 3, 7, 14, 30)


def knowledge_point_of(result: dict[str, Any]) -> str:
    explicit = result.get("knowledge_point") or result.get("chapter")
    if explicit:
        return str(explicit).strip()[:60]
    stem = re.sub(r"\s+", " ", str(result.get("stem") or "")).strip()
    return stem[:30] or "未分类知识点"


def attribute_error(result: dict[str, Any]) -> str:
    """使用题目显式标签优先；否则按可解释规则归因。"""
    hint = str(result.get("error_reason") or result.get("error_reason_hint") or "").strip()
    if hint in ERROR_REASONS:
        return hint
    if not str(result.get("correct_answer") or "").strip():
        return "material_gap"
    answer = str(result.get("user_answer") or "").strip()
    if not answer:
        return "memory_error"
    stem = str(result.get("stem") or "")
    if re.search(r"\d|计算|求|公式", stem) and re.search(r"\d", answer):
        return "calculation_error"
    if any(x in stem for x in ("不正确", "错误的是", "除外", "最不")):
        return "reading_error"
    return "concept_gap"


def update_knowledge_state(
    knowledge_state: dict[str, dict[str, Any]],
    result: dict[str, Any],
    *,
    reviewed_on: date | None = None,
) -> dict[str, Any]:
    """用有界步进更新掌握度，并返回本次状态快照。"""
    day = reviewed_on or date.today()
    point = knowledge_point_of(result)
    current = dict(knowledge_state.get(point) or {})
    attempts = int(current.get("attempts", 0)) + 1
    correct_count = int(current.get("correct_count", 0)) + int(bool(result.get("correct")))
    streak = int(current.get("correct_streak", 0)) + 1 if result.get("correct") else 0
    mastery = float(current.get("mastery", 0.5))
    mastery = min(1.0, mastery + 0.12) if result.get("correct") else max(0.0, mastery - 0.18)
    interval_index = min(streak, len(REVIEW_INTERVALS) - 1) if result.get("correct") else 0
    next_due = day + timedelta(days=REVIEW_INTERVALS[interval_index])
    current.update(
        {
            "knowledge_point": point,
            "mastery": round(mastery, 4),
            "attempts": attempts,
            "correct_count": correct_count,
            "correct_streak": streak,
            "confidence": round(min(1.0, attempts / 5), 4),
            "last_reviewed_at": day.isoformat(),
            "next_review_due": next_due.isoformat(),
            "last_result": "correct" if result.get("correct") else "wrong",
        }
    )
    knowledge_state[point] = current
    return current
