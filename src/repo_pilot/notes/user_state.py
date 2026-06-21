"""用户状态（Context Engineering 核心）。"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from repo_pilot.config import USERS_DIR


@dataclass
class PlanDay:
    day: int
    tasks: list[str]
    done: list[bool] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.done:
            self.done = [False] * len(self.tasks)


@dataclass
class UserState:
    user_id: str = "default"
    target_repo: str = "datawhalechina/hello-agents"
    skill_level: str = "intermediate"
    goal: str = ""
    plan_7d: list[dict] = field(default_factory=list)
    progress: dict = field(default_factory=lambda: {"chapters_read": [], "experiments_done": []})
    blockers: list[dict] = field(default_factory=list)
    updated_at: str = ""

    def touch(self) -> None:
        self.updated_at = datetime.now().isoformat(timespec="seconds")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "UserState":
        return cls(
            user_id=data.get("user_id", "default"),
            target_repo=data.get("target_repo", "datawhalechina/hello-agents"),
            skill_level=data.get("skill_level", "intermediate"),
            goal=data.get("goal", ""),
            plan_7d=data.get("plan_7d", []),
            progress=data.get("progress", {"chapters_read": [], "experiments_done": []}),
            blockers=data.get("blockers", []),
            updated_at=data.get("updated_at", ""),
        )


def _user_path(user_id: str) -> Path:
    USERS_DIR.mkdir(parents=True, exist_ok=True)
    return USERS_DIR / f"{user_id}.json"


def load(user_id: str = "default") -> UserState:
    path = _user_path(user_id)
    if not path.exists():
        state = UserState(user_id=user_id)
        save(state)
        return state
    data = json.loads(path.read_text(encoding="utf-8"))
    return UserState.from_dict(data)


def save(state: UserState) -> None:
    state.touch()
    _user_path(state.user_id).write_text(
        json.dumps(state.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def add_blocker(state: UserState, issue: str) -> None:
    state.blockers.append(
        {"date": date.today().isoformat(), "issue": issue, "resolved": False}
    )
    save(state)


def resolve_blocker(state: UserState, index: int) -> None:
    if 0 <= index < len(state.blockers):
        state.blockers[index]["resolved"] = True
        save(state)


def mark_task_done(state: UserState, day: int, task_index: int) -> bool:
    for entry in state.plan_7d:
        if entry.get("day") == day:
            done = entry.setdefault("done", [False] * len(entry.get("tasks", [])))
            if 0 <= task_index < len(done):
                done[task_index] = True
                save(state)
                return True
    return False


def get_summary(state: UserState, max_chars: int = 200) -> str:
    """约 200 字摘要，供 Context 注入。"""
    open_blockers = [b for b in state.blockers if not b.get("resolved")]
    blocker_txt = "；".join(b["issue"][:40] for b in open_blockers[:2]) or "无"
    done_count = sum(
        sum(1 for d in e.get("done", []) if d)
        for e in state.plan_7d
    )
    total_tasks = sum(len(e.get("tasks", [])) for e in state.plan_7d)
    prog = state.progress or {}
    chapters = ",".join(prog.get("chapters_read", [])[:3]) or "无"
    parts = [
        f"目标:{state.goal or '未设定'}",
        f"仓库:{state.target_repo}",
        f"计划进度:{done_count}/{total_tasks}",
        f"已读章节:{chapters}",
        f"阻塞:{blocker_txt}",
    ]
    text = " | ".join(parts)
    return text[:max_chars]
