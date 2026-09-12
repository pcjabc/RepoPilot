"""用户状态（期末复习 Context Engineering）。"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from repo_pilot.config import USERS_DIR
from repo_pilot.plan.generator import generate_review_plan
from repo_pilot.quiz.learning import ERROR_REASONS, attribute_error, update_knowledge_state


@dataclass
class UserState:
    user_id: str = "default"
    # 复习模式
    subject: str = ""
    corpus_path: str = ""
    review_start: str = ""
    exam_date: str = ""
    daily_hours: float = 2.0
    goal: str = ""
    plan_review: list[dict] = field(default_factory=list)
    wrong_book: list[dict] = field(default_factory=list)
    knowledge_state: dict[str, dict] = field(default_factory=dict)
    quiz_attempts: list[dict] = field(default_factory=list)
    progress: dict = field(
        default_factory=lambda: {
            "chapters_mastered": [],
            "practice_done": 0,
            "mock_scores": [],
        }
    )
    # 兼容旧字段
    target_repo: str = ""
    skill_level: str = "intermediate"
    plan_7d: list[dict] = field(default_factory=list)
    blockers: list[dict] = field(default_factory=list)
    updated_at: str = ""
    ingest_status: str = ""

    def touch(self) -> None:
        self.updated_at = datetime.now().isoformat(timespec="seconds")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "UserState":
        return cls(
            user_id=data.get("user_id", "default"),
            subject=data.get("subject", ""),
            corpus_path=data.get("corpus_path", ""),
            review_start=data.get("review_start", ""),
            exam_date=data.get("exam_date", ""),
            daily_hours=float(data.get("daily_hours", 2.0)),
            goal=data.get("goal", ""),
            plan_review=data.get("plan_review", []),
            wrong_book=data.get("wrong_book", []),
            knowledge_state=data.get("knowledge_state", {}),
            quiz_attempts=data.get("quiz_attempts", []),
            progress=data.get(
                "progress",
                {"chapters_mastered": [], "practice_done": 0, "mock_scores": []},
            ),
            target_repo=data.get("target_repo", ""),
            skill_level=data.get("skill_level", "intermediate"),
            plan_7d=data.get("plan_7d", []),
            blockers=data.get("blockers", []),
            updated_at=data.get("updated_at", ""),
            ingest_status=data.get("ingest_status", ""),
        )

    def is_configured(self) -> bool:
        return bool(self.subject and self.corpus_path and self.exam_date)

    def days_to_exam(self) -> int | None:
        if not self.exam_date:
            return None
        try:
            return (date.fromisoformat(self.exam_date) - date.today()).days
        except ValueError:
            return None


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


def setup(
    state: UserState,
    subject: str,
    corpus_path: str,
    review_start: str,
    exam_date: str,
    daily_hours: float = 2.0,
) -> None:
    start = date.fromisoformat(review_start)
    exam = date.fromisoformat(exam_date)
    if exam < start:
        raise ValueError("考试日期不能早于复习开始日期")
    if daily_hours <= 0:
        raise ValueError("每日复习时长必须大于 0")
    state.subject = subject.strip()
    state.corpus_path = corpus_path.strip().replace("\\", "/")
    state.review_start = review_start
    state.exam_date = exam_date
    state.daily_hours = daily_hours
    state.goal = f"{subject} 期末备考"
    save(state)


def apply_ingest_manifest(state: UserState, manifest: dict) -> None:
    summary = manifest.get("summary")
    if summary:
        state.ingest_status = summary
    else:
        cov = manifest.get("coverage") or {}
        ratio = cov.get("page_coverage_ratio")
        pct = f"{float(ratio) * 100:.0f}%" if ratio is not None else "?"
        state.ingest_status = (
            f"页覆盖 {pct} | chunks {manifest.get('chunks_total', cov.get('chunks_total', '?'))} | "
            f"习题 {manifest.get('questions_total', 0)} 道"
        )
    warns = manifest.get("warnings") or (manifest.get("coverage") or {}).get("warnings") or []
    if warns:
        state.ingest_status += f" | ⚠{len(warns)}"
    save(state)


def build_plan(state: UserState) -> list[dict]:
    if not state.review_start or not state.exam_date:
        return []
    completed = {
        (entry.get("date"), task)
        for entry in state.plan_review
        for task, done in zip(entry.get("tasks", []), entry.get("done", []))
        if done
    }
    new_plan = generate_review_plan(
        state.subject,
        state.review_start,
        state.exam_date,
        daily_hours=state.daily_hours,
        knowledge_state=state.knowledge_state,
        wrong_book=state.wrong_book,
    )
    for entry in new_plan:
        entry["done"] = [(entry.get("date"), task) in completed for task in entry.get("tasks", [])]
    state.plan_review = new_plan
    save(state)
    return state.plan_review


def add_wrong(state: UserState, record: dict) -> None:
    record.setdefault("date", date.today().isoformat())
    record.setdefault("wrong_count", 1)
    record.setdefault("resolved", False)
    record.setdefault("error_reason", attribute_error(record))
    record.setdefault("error_reason_label", ERROR_REASONS[record["error_reason"]])
    for w in state.wrong_book:
        if w.get("qid") == record.get("qid"):
            w["wrong_count"] = w.get("wrong_count", 0) + 1
            w["user_answer"] = record.get("user_answer", w.get("user_answer"))
            w["last_wrong_at"] = date.today().isoformat()
            w["review_due"] = (date.today() + timedelta(days=3)).isoformat()
            save(state)
            return
    record["review_due"] = (date.today() + timedelta(days=3)).isoformat()
    state.wrong_book.append(record)
    save(state)


def record_quiz_result(state: UserState, result: dict, *, reviewed_on: date | None = None) -> dict:
    """保存一次作答，并以确定性规则更新掌握度、错题与复习日。"""
    day = reviewed_on or date.today()
    result = dict(result)
    result.setdefault("date", day.isoformat())
    result["knowledge_point"] = result.get("knowledge_point") or result.get("chapter") or ""
    snapshot = update_knowledge_state(state.knowledge_state, result, reviewed_on=day)
    result["knowledge_point"] = snapshot["knowledge_point"]
    result["mastery_after"] = snapshot["mastery"]
    if not result.get("correct"):
        result["error_reason"] = attribute_error(result)
        result["error_reason_label"] = ERROR_REASONS[result["error_reason"]]
        add_wrong(state, result)
    state.quiz_attempts.append(result)
    state.quiz_attempts = state.quiz_attempts[-500:]
    state.progress["practice_done"] = state.progress.get("practice_done", 0) + 1
    save(state)
    return snapshot


def get_due_reviews(state: UserState, *, on_date: date | None = None) -> list[dict]:
    target = (on_date or date.today()).isoformat()
    due = []
    for point, item in state.knowledge_state.items():
        if item.get("next_review_due") and item["next_review_due"] <= target:
            due.append({"knowledge_point": point, **item})
    return sorted(due, key=lambda x: (x.get("next_review_due", ""), x.get("mastery", 1.0)))


def get_weak_topics(state: UserState, limit: int = 5) -> list[dict]:
    rows = [{"knowledge_point": point, **item} for point, item in state.knowledge_state.items()]
    rows.sort(key=lambda x: (x.get("mastery", 1.0), -x.get("attempts", 0)))
    return rows[:limit]


def get_open_wrongs(state: UserState) -> list[dict]:
    return [w for w in state.wrong_book if not w.get("resolved")]


def add_blocker(state: UserState, issue: str) -> None:
    state.blockers.append({"date": date.today().isoformat(), "issue": issue, "resolved": False})
    save(state)


def mark_task_done(state: UserState, plan_date: str, task_index: int) -> bool:
    for entry in state.plan_review:
        if entry.get("date") == plan_date:
            done = entry.setdefault("done", [False] * len(entry.get("tasks", [])))
            if 0 <= task_index < len(done):
                done[task_index] = True
                save(state)
                return True
    return False


def get_summary(state: UserState, max_chars: int = 240) -> str:
    wrongs = get_open_wrongs(state)
    wrong_txt = "；".join(w.get("stem", w.get("issue", ""))[:30] for w in wrongs[:2]) or "无"
    done = sum(sum(1 for d in e.get("done", []) if d) for e in state.plan_review)
    total = sum(len(e.get("tasks", [])) for e in state.plan_review)
    mastered = ",".join(state.progress.get("chapters_mastered", [])[:3]) or "无"
    weak = ",".join(x["knowledge_point"] for x in get_weak_topics(state, 2)) or "无"
    parts = [
        f"科目:{state.subject or '未设置'}",
        f"考试:{state.exam_date or '未定'}",
        f"计划:{done}/{total}",
        f"已掌握:{mastered}",
        f"薄弱:{weak}",
        f"错题:{wrong_txt}",
        f"刷题数:{state.progress.get('practice_done', 0)}",
    ]
    if state.ingest_status:
        parts.append(f"资料:{state.ingest_status}")
    return " | ".join(parts)[:max_chars]


def parse_setup_command(cmd: str) -> dict[str, str] | None:
    """
    /setup 操作系统 E:/复习/OS 2026-07-20 2026-07-30
    """
    m = re.match(
        r"^/setup\s+(\S+)\s+(\S+)\s+(\d{4}-\d{2}-\d{2})\s+(\d{4}-\d{2}-\d{2})\s*$",
        cmd.strip(),
    )
    if not m:
        return None
    return {
        "subject": m.group(1),
        "corpus_path": m.group(2),
        "review_start": m.group(3),
        "exam_date": m.group(4),
    }
