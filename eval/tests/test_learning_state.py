"""考试计划、掌握度、错题归因和间隔复习测试。"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from repo_pilot.notes.user_state import UserState, get_due_reviews, record_quiz_result  # noqa: E402
from repo_pilot.plan.generator import generate_review_plan  # noqa: E402


def test_quiz_result_updates_mastery_wrong_reason_and_interval(monkeypatch, tmp_path):
    import repo_pilot.notes.user_state as state_mod

    monkeypatch.setattr(state_mod, "USERS_DIR", tmp_path)
    state = UserState(user_id="learner")
    snapshot = record_quiz_result(
        state,
        {
            "qid": "q1",
            "stem": "进程的定义是什么？",
            "knowledge_point": "进程",
            "user_answer": "",
            "correct_answer": "程序的一次执行",
            "correct": False,
        },
        reviewed_on=date(2026, 9, 12),
    )
    assert snapshot["mastery"] == 0.32
    assert snapshot["next_review_due"] == "2026-09-13"
    assert state.wrong_book[0]["error_reason"] == "memory_error"
    assert state.progress["practice_done"] == 1
    assert get_due_reviews(state, on_date=date(2026, 9, 13))[0]["knowledge_point"] == "进程"


def test_plan_prioritizes_weak_and_due_topics():
    plan = generate_review_plan(
        "OS",
        "2026-09-12",
        "2026-09-14",
        knowledge_state={
            "内存": {"mastery": 0.2, "next_review_due": "2026-09-12"},
            "进程": {"mastery": 0.8, "next_review_due": "2026-09-14"},
        },
        wrong_book=[{"stem": "页表题", "review_due": "2026-09-12", "resolved": False}],
    )
    assert plan[0]["chapters"] == ["内存"]
    assert any("间隔复习" in task for task in plan[0]["tasks"])
    assert any("错题复盘" in task for task in plan[0]["tasks"])
    assert len(plan[0]["done"]) == len(plan[0]["tasks"])
