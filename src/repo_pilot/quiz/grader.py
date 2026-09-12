"""答题判分。"""

from __future__ import annotations

import re
from typing import Any

from repo_pilot.llm.client import chat


class Grader:
    def grade(self, question: dict[str, Any], user_answer: str) -> dict[str, Any]:
        qtype = question.get("type", "short")
        correct = question.get("answer", "").strip()
        stem = question.get("stem", "")
        ok = False
        feedback = ""

        if qtype == "choice":
            ua = user_answer.strip().upper()[:1]
            ca = correct.strip().upper()[:1]
            ok = ua == ca and bool(ca)
            feedback = f"正确答案：{correct}" if not ok else "回答正确"
        elif qtype == "blank":
            ok = correct.lower() in user_answer.lower() if correct else len(user_answer.strip()) > 2
            feedback = f"参考答案：{correct}"
        else:
            if correct:
                ok = correct.lower()[:20] in user_answer.lower()
            if not ok and len(user_answer.strip()) > 10:
                resp = chat(
                    [
                        {
                            "role": "user",
                            "content": (
                                f"题目：{stem}\n参考答案：{correct}\n学生答案：{user_answer}\n"
                                "只回复 JSON: {\"score\":0-100,\"correct\":true/false,\"feedback\":\"...\"}"
                            ),
                        }
                    ]
                )
                try:
                    import json

                    j = json.loads(re.search(r"\{.*\}", resp, re.S).group())
                    ok = j.get("correct", False) or j.get("score", 0) >= 60
                    feedback = j.get("feedback", resp[:200])
                except Exception:
                    ok = len(user_answer.strip()) > 20
                    feedback = "已记录，建议对照资料核对"
            else:
                feedback = "答案过短，请补充"

        return {
            "qid": question.get("id"),
            "type": qtype,
            "stem": stem,
            "user_answer": user_answer,
            "correct_answer": correct,
            "correct": ok,
            "feedback": feedback,
            "origin": question.get("origin", ""),
            "source_path": question.get("source_path", ""),
            "chapter": question.get("chapter", ""),
            "knowledge_point": question.get("knowledge_point", ""),
            "error_reason_hint": question.get("error_reason_hint", ""),
        }
