"""测试 /setup 解析与计划生成。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from repo_pilot.notes.user_state import UserState, build_plan, parse_setup_command, setup  # noqa: E402
from repo_pilot.plan.generator import generate_review_plan  # noqa: E402


def test_parse_setup_command():
    p = parse_setup_command("/setup 操作系统 E:/复习/OS 2026-07-20 2026-07-30")
    assert p["subject"] == "操作系统"
    assert p["exam_date"] == "2026-07-30"


def test_generate_review_plan_days():
    plan = generate_review_plan("OS", "2026-07-20", "2026-07-22")
    assert len(plan) == 3
    assert plan[0]["date"] == "2026-07-20"


def test_setup_and_plan():
    state = UserState(user_id="test_setup")
    setup(state, "测试科目", "E:/tmp", "2026-07-20", "2026-07-25")
    plan = build_plan(state)
    assert len(plan) == 6


def test_invalid_exam_date_is_rejected():
    with pytest.raises(ValueError, match="考试日期"):
        generate_review_plan("OS", "2026-07-30", "2026-07-20")
