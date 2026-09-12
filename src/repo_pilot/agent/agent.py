"""ExamPilot Agent：setup / 计划 / 答题 / 错题 / RAG 问答。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from repo_pilot.config import WEB_INGEST_MIN_TRUST, WEB_SEARCH_AUTO, WEB_SEARCH_INGEST
from repo_pilot.context.builder import ContextBuilder
from repo_pilot.export.mindmap import export_mindmap
from repo_pilot.export.word_export import export_word
from repo_pilot.ingest.corpus_ingest import ingest_subject
from repo_pilot.llm.client import chat
from repo_pilot.notes import user_state as notes
from repo_pilot.quiz.engine import QuizSession, pick_questions
from repo_pilot.quiz.grader import Grader
from repo_pilot.rag.retriever import clear_index_cache, search
from repo_pilot.rag.citations import REFUSAL_TEXT, append_citation_if_missing
from repo_pilot.tools.web_ingest import ingest_web_hits
from repo_pilot.tools.web_search import (
    extract_search_query,
    local_rag_sufficient,
    wants_web_search,
    web_search,
)


class ExamPilotAgent:
    def __init__(self, state: notes.UserState) -> None:
        self.state = state
        self.recent_messages: list[dict[str, str]] = []
        self.quiz_session: QuizSession | None = None
        self.grader = Grader()

    @property
    def subject(self) -> str:
        return self.state.subject or ""

    def run(self, user_text: str) -> tuple[str, list[dict]]:
        intent = self._detect_intent(user_text)

        if intent == "setup":
            return self._handle_setup_hint(), []

        if intent == "plan":
            if not self.state.is_configured():
                return "请先 /setup 科目 资料路径 开始日期 考试日期", []
            notes.build_plan(self.state)
            n = len(self.state.plan_review)
            return f"已生成 {n} 天复习计划（{self.state.review_start} → {self.state.exam_date}）。请查看侧边栏。", []

        if intent == "progress":
            return self._progress_reply(), []

        if intent == "quiz":
            chapter = re.sub(r"(?i)/quiz\s*", "", user_text).strip()
            return self._start_quiz(chapter), []

        if intent == "wrong":
            wrongs = notes.get_open_wrongs(self.state)
            if not wrongs:
                return "错题本为空。", []
            lines = [f"- [{w.get('date')}] {w.get('stem', w.get('issue', ''))[:60]}" for w in wrongs[:10]]
            return "【错题本】\n" + "\n".join(lines), []

        return self._rag_answer(user_text)

    def _handle_setup_hint(self) -> str:
        return (
            "请使用：/setup 科目名 资料路径 复习开始日期 考试日期\n"
            "示例：/setup 操作系统 E:/复习/OS 2026-07-20 2026-07-30"
        )

    def _progress_reply(self) -> str:
        summary = notes.get_summary(self.state)
        wrongs = notes.get_open_wrongs(self.state)
        wt = "；".join(w.get("stem", "")[:40] for w in wrongs[:3]) if wrongs else "无"
        today = self._today_tasks()
        msg = f"【进度】{summary}\n【待复习错题】{wt}"
        if today:
            msg += f"\n【今日任务】{today}"
        if self.subject:
            chunks = search("复习重点", top_k=1, subject=self.subject)
            if chunks:
                msg += f"\n参考：{chunks[0]['source_path']}"
        return msg

    def _today_tasks(self) -> str:
        from datetime import date

        today = date.today().isoformat()
        for e in self.state.plan_review:
            if e.get("date") == today:
                tasks = e.get("tasks", [])
                return "；".join(tasks)
        if self.state.plan_review:
            e = self.state.plan_review[0]
            return "；".join(e.get("tasks", []))
        return ""

    def _start_quiz(self, chapter: str) -> str:
        if not self.subject:
            return "请先 /setup 配置科目与资料。"
        qs = pick_questions(self.subject, chapter=chapter, n=5)
        self.quiz_session = QuizSession(self.subject, qs)
        q = self.quiz_session.current
        if not q:
            return "未找到题目，请先 /reindex 或确认习题文件已放入资料目录。"
        return self._format_question(q, 1, len(qs))

    def _format_question(self, q: dict, num: int, total: int) -> str:
        lines = [f"**第 {num}/{total} 题** [{q.get('type')}] ({q.get('origin', '')})", q.get("stem", "")]
        for opt in q.get("options", []):
            lines.append(opt)
        lines.append("请在答题区提交答案，或输入 /skip 跳过。")
        return "\n".join(lines)

    def submit_quiz_answer(self, answer: str) -> str:
        if not self.quiz_session or self.quiz_session.finished:
            return "当前无进行中的答题。输入 /quiz [章节] 开始。"
        result = self.quiz_session.submit(answer, self.grader)
        snapshot = notes.record_quiz_result(self.state, result)
        if self.state.review_start and self.state.exam_date:
            notes.build_plan(self.state)
        fb = "✓" if result.get("correct") else "✗"
        msg = (
            f"{fb} {result.get('feedback', '')}\n"
            f"知识点：{snapshot['knowledge_point']} | 掌握度：{snapshot['mastery']:.0%} | "
            f"下次复习：{snapshot['next_review_due']}"
        )
        if not result.get("correct"):
            from repo_pilot.quiz.learning import ERROR_REASONS, attribute_error

            reason = attribute_error(result)
            msg += f" | 归因：{ERROR_REASONS[reason]}"
        if self.quiz_session.finished:
            correct_n = sum(1 for r in self.quiz_session.results if r.get("correct"))
            total = len(self.quiz_session.results)
            msg += f"\n\n本轮结束：{correct_n}/{total} 正确。错题已收录。"
            self.quiz_session = None
            return msg
        q = self.quiz_session.current
        msg += "\n\n" + self._format_question(q, self.quiz_session.index + 1, len(self.quiz_session.questions))
        return msg

    def _rag_answer(self, user_text: str) -> tuple[str, list[dict]]:
        force_web = wants_web_search(user_text)
        query = extract_search_query(user_text) if force_web else user_text
        rag_chunks = search(query, top_k=5, subject=self.subject)
        local_ok = local_rag_sufficient(rag_chunks)
        web_chunks: list[dict] = []
        if force_web or (WEB_SEARCH_AUTO and not local_ok):
            web_chunks = web_search(query, max_results=5, subject=self.subject)
        web_errors = [w for w in web_chunks if w.get("title") == "网络搜索失败"]
        web_chunks = [
            w
            for w in web_chunks
            if w.get("title") != "网络搜索失败"
            and str(w.get("source_path") or w.get("url") or "").startswith(("http://", "https://"))
        ]
        if not local_ok and not web_chunks:
            suffix = ""
            if web_errors:
                suffix = f" 联网检索也失败：{web_errors[0].get('text', '')[:160]}"
            else:
                suffix = " 可补充资料后 /reindex，或用 /search 明确联网检索。"
            reply = f"{REFUSAL_TEXT}：当前本地资料没有足够可靠的证据。{suffix}".strip()
            self._append_history(user_text, reply)
            return reply, rag_chunks
        summary = notes.get_summary(self.state)
        wrongs = notes.get_open_wrongs(self.state)
        extra = ""
        if wrongs and any(k in user_text for k in ("上次", "错题", "失败", "卡", "不会")):
            extra = "\n【错题本】" + "；".join(w.get("stem", "")[:50] for w in wrongs[:3])
        if web_chunks and not force_web:
            extra += "\n（已自动搜网补充，因本地命中不足）"
        elif force_web and web_chunks:
            extra += "\n（按你的要求已搜网）"
        messages = ContextBuilder.build(
            user_state_summary=summary,
            rag_chunks=rag_chunks,
            web_chunks=web_chunks,
            # 证据已由 ContextBuilder 分区注入，当前消息只保留问题，避免重复占用 token。
            recent_messages=self.recent_messages + [{"role": "user", "content": query + extra}],
        )
        reply = chat(messages)
        if local_ok:
            reply = append_citation_if_missing(reply, rag_chunks)
        if web_chunks and self.subject and WEB_SEARCH_INGEST:
            saved = ingest_web_hits(
                self.subject,
                web_chunks,
                min_trust=WEB_INGEST_MIN_TRUST,
                rebuild_index=True,
            )
            if saved.get("added"):
                reply += f"\n\n（已将 {saved['added']} 条高可信网页写入本地知识库）"
        self._append_history(user_text, reply)
        # 返回给 UI 的来源：本地优先，再附网页 URL
        sources = (rag_chunks if local_ok else []) + [
            {"source_path": w.get("source_path"), "text": w.get("snippet", "")} for w in web_chunks
        ]
        return reply, sources

    def _detect_intent(self, text: str) -> str:
        t = text.strip().lower()
        if t.startswith("/setup"):
            return "setup"
        if t.startswith("/search") or wants_web_search(text):
            return "qa"
        if t.startswith("/quiz") or "刷题" in text:
            return "quiz"
        if t.startswith("/plan") or "复习计划" in text or "计划" in text:
            return "plan"
        if t.startswith("/progress") or t.startswith("/wrong") or "今天该做什么" in text or "进度" in text:
            return "progress" if not t.startswith("/wrong") else "wrong"
        return "qa"

    def _append_history(self, user_text: str, reply: str) -> None:
        self.recent_messages.append({"role": "user", "content": user_text})
        self.recent_messages.append({"role": "assistant", "content": reply})
        if len(self.recent_messages) > 20:
            self.recent_messages = self.recent_messages[-20:]

    def handle_command(self, cmd: str) -> str | None:
        cmd = cmd.strip()
        parsed = notes.parse_setup_command(cmd)
        if parsed:
            try:
                notes.setup(
                    self.state,
                    parsed["subject"],
                    parsed["corpus_path"],
                    parsed["review_start"],
                    parsed["exam_date"],
                )
            except ValueError as exc:
                return f"配置失败：{exc}"
            cp = Path(parsed["corpus_path"])
            if not cp.exists():
                return f"已保存设置，但资料路径不存在：{cp}"
            clear_index_cache()
            manifest = ingest_subject(parsed["subject"], cp)
            notes.apply_ingest_manifest(self.state, manifest)
            notes.build_plan(self.state)
            return (
                f"已配置科目【{parsed['subject']}】\n"
                f"资料：{parsed['corpus_path']}\n"
                f"复习 {parsed['review_start']} → 考试 {parsed['exam_date']}\n"
                f"{self.state.ingest_status}\n"
                f"已生成 {len(self.state.plan_review)} 天计划。输入 /quiz 开始刷题。"
            )

        if cmd.startswith("/reindex"):
            if not self.state.corpus_path:
                return "请先 /setup"
            clear_index_cache()
            manifest = ingest_subject(self.state.subject, Path(self.state.corpus_path))
            notes.apply_ingest_manifest(self.state, manifest)
            return f"重新索引完成：{self.state.ingest_status}"

        if cmd.startswith("/coverage"):
            return self._coverage_report()

        if cmd.startswith("/ocr"):
            return self._ocr_status()

        if cmd.startswith("/plan"):
            reply, _ = self.run("/plan")
            return reply

        if cmd == "/progress":
            return self._progress_reply()

        if cmd.startswith("/wrong"):
            return self.run("/wrong")[0]

        if cmd.startswith("/quiz"):
            return self.run(cmd)[0]

        if cmd.startswith("/blocker "):
            issue = cmd[9:].strip()
            if issue:
                notes.add_blocker(self.state, issue)
                return f"已记录：{issue}"
            return None

        if cmd == "/clear":
            self.recent_messages.clear()
            self.quiz_session = None
            return "对话历史已清空（笔记与错题本保留）。"

        if cmd.startswith("/export"):
            return self._export_word()

        if cmd.startswith("/mindmap"):
            return self._export_mindmap()

        if cmd.startswith("/search"):
            reply, _ = self._rag_answer(cmd)
            return reply

        return None

    def _ocr_status(self) -> str:
        from repo_pilot.config import OCR_ENABLED
        from repo_pilot.ingest.ocr_env import configure_ocr, find_tesseract

        info = configure_ocr()
        cmd = info.get("cmd") or find_tesseract()
        lines = [
            f"OCR_ENABLED={OCR_ENABLED}",
            f"Tesseract={'可用: ' + cmd if info.get('available') else '未检测到'}",
        ]
        if not info.get("available"):
            lines.append(
                "安装：https://github.com/tesseract-ocr/tesseract （勾选 chi_sim）"
                " 或设置 TESSERACT_CMD=完整路径后重开应用。"
            )
        else:
            lines.append("稀疏/扫描页在 ingest 时会自动 OCR 复检（需 OCR_ENABLED=true）。")
        return "\n".join(lines)

    def _coverage_report(self) -> str:
        if not self.subject:
            return "请先 /setup 配置科目与资料。"
        from repo_pilot.subject_paths import subject_manifest

        path = subject_manifest(self.subject)
        if not path.exists():
            return "尚无 ingest 报告，请先 /setup 或 /reindex。"
        import json

        manifest = json.loads(path.read_text(encoding="utf-8"))
        cov = manifest.get("coverage") or {}
        lines = [
            f"【覆盖率】{manifest.get('summary', self.state.ingest_status)}",
            f"物理页 {cov.get('pages_physical', 0)} / 有文本 {cov.get('pages_with_text', 0)} / "
            f"失败 {cov.get('pages_failed', 0)} / 稀疏 {cov.get('pages_sparse', 0)} / "
            f"OCR 恢复 {cov.get('pages_ocr_recovered', 0)}",
            f"chunks {cov.get('chunks_total', 0)} | 习题 {cov.get('questions_total', 0)} "
            f"| 题型 {cov.get('questions_by_type', {})}",
            f"校验 {cov.get('checks', {})}",
        ]
        for w in (cov.get("warnings") or [])[:8]:
            lines.append(f"⚠ {w}")
        return "\n".join(lines)

    def _export_word(self) -> str:
        if not self.subject:
            return "请先 /setup 配置科目与资料。"
        result = export_word(
            self.subject,
            state_meta={
                "review_start": self.state.review_start,
                "exam_date": self.state.exam_date,
                "corpus_path": self.state.corpus_path,
                "knowledge_state": self.state.knowledge_state,
                "wrong_book": self.state.wrong_book,
            },
        )
        n = result.get("section_count", 0)
        src = result.get("outline_source", "heuristic")
        return (
            f"已导出 Word（{n} 节，大纲来源：{src}）\n"
            f"- 详细：{result['detailed']}\n"
            f"- 精简：{result['concise']}"
        )

    def _export_mindmap(self) -> str:
        if not self.subject:
            return "请先 /setup 配置科目与资料。"
        result = export_mindmap(
            self.subject,
            state_meta={
                "knowledge_state": self.state.knowledge_state,
                "wrong_book": self.state.wrong_book,
            },
        )
        n = result.get("section_count", 0)
        return (
            f"已生成超简思维导图（{n} 节，每节 ≤3 要点）\n"
            f"- Markdown：{result['markdown']}\n"
            f"- HTML（浏览器打开）：{result['html']}"
        )


# 向后兼容
RepoPilotAgent = ExamPilotAgent
