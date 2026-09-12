"""ExamPilot Streamlit 应用。"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import streamlit as st

from repo_pilot.agent.agent import ExamPilotAgent
from repo_pilot.notes import user_state as notes
from repo_pilot.rag.citations import citation_label

st.set_page_config(page_title="ExamPilot", page_icon="📚", layout="wide")
USER_ID = "default"


@st.cache_resource
def load_agent() -> ExamPilotAgent:
    return ExamPilotAgent(notes.load(USER_ID))


def refresh_agent() -> ExamPilotAgent:
    agent = load_agent()
    agent.state = notes.load(USER_ID)
    return agent


def sidebar_setup(state: notes.UserState) -> None:
    st.sidebar.header("📋 科目设置")
    if state.is_configured():
        st.sidebar.success(f"**{state.subject}**")
        dte = state.days_to_exam()
        if dte is not None:
            st.sidebar.metric("距考试", f"{dte} 天")
        st.sidebar.caption(f"资料：{state.corpus_path}")
        st.sidebar.caption(f"{state.review_start} → {state.exam_date}")
        if state.ingest_status:
            st.sidebar.info(state.ingest_status)
    else:
        st.sidebar.warning("尚未配置，请填写或聊天输入 /setup")

    with st.sidebar.expander("新建/更新配置"):
        sub = st.text_input("科目", value=state.subject)
        path = st.text_input("资料路径", value=state.corpus_path or "E:/复习/科目名")
        c1, c2 = st.columns(2)
        with c1:
            rs = st.date_input("复习开始", value=date.today())
        with c2:
            ex = st.date_input("考试日期", value=date.today())
        if st.button("应用并索引", type="primary"):
            cmd = f"/setup {sub} {path} {rs.isoformat()} {ex.isoformat()}"
            agent = refresh_agent()
            reply = agent.handle_command(cmd)
            if reply:
                st.sidebar.success(reply[:300])
            st.rerun()

    st.sidebar.markdown("---")
    st.sidebar.caption(
        "命令：/setup /plan /quiz /progress /wrong /search /export /mindmap /coverage /ocr /reindex /clear"
    )
    if state.is_configured():
        c1, c2 = st.sidebar.columns(2)
        with c1:
            if st.button("导出 Word"):
                agent = refresh_agent()
                st.sidebar.info(agent.handle_command("/export") or "")
        with c2:
            if st.button("思维导图"):
                agent = refresh_agent()
                st.sidebar.info(agent.handle_command("/mindmap") or "")


def sidebar_plan(state: notes.UserState) -> None:
    st.sidebar.subheader("📅 复习计划")
    if not state.plan_review:
        st.sidebar.info("配置后自动生成，或输入 /plan")
        return
    for entry in state.plan_review[:14]:
        d = entry.get("date", "")
        st.sidebar.markdown(f"**{d}**")
        tasks = entry.get("tasks", [])
        done = entry.get("done", [False] * len(tasks))
        for i, task in enumerate(tasks):
            checked = st.sidebar.checkbox(task, value=done[i] if i < len(done) else False, key=f"p{d}_{i}")
            if i < len(done) and checked != done[i]:
                done[i] = checked
                entry["done"] = done
                notes.save(state)


def sidebar_wrongs(state: notes.UserState) -> None:
    st.sidebar.subheader("📕 错题本")
    wrongs = notes.get_open_wrongs(state)
    if not wrongs:
        st.sidebar.success("暂无错题")
        return
    for w in wrongs[:8]:
            st.sidebar.warning(w.get("stem", w.get("issue", ""))[:50])


def sidebar_learning(state: notes.UserState) -> None:
    weak = notes.get_weak_topics(state, 3)
    due = notes.get_due_reviews(state)
    if not weak and not due:
        return
    st.sidebar.subheader("学习状态")
    for item in weak:
        st.sidebar.progress(
            float(item.get("mastery", 0)),
            text=f"{item['knowledge_point']} · {float(item.get('mastery', 0)):.0%}",
        )
    if due:
        st.sidebar.warning("今日到期复习：" + "、".join(x["knowledge_point"] for x in due[:3]))


def tab_chat(agent: ExamPilotAgent) -> None:
    if "messages" not in st.session_state:
        st.session_state.messages = []

    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("sources"):
                with st.expander("引用来源"):
                    for s in msg["sources"]:
                        st.code(s)

    if prompt := st.chat_input("提问、/setup、/quiz 第三章…"):
        st.session_state.messages.append({"role": "user", "content": prompt})
        agent = refresh_agent()

        if agent.quiz_session and not prompt.strip().startswith("/"):
            reply = agent.submit_quiz_answer(prompt)
            sources = []
        else:
            cmd_reply = agent.handle_command(prompt)
            if cmd_reply is not None:
                reply, sources = cmd_reply, []
            else:
                reply, rag_chunks = agent.run(prompt)
                sources = [citation_label(c) for c in rag_chunks[:3]]

        st.session_state.messages.append({"role": "assistant", "content": reply, "sources": sources})
        st.rerun()


def tab_quiz(agent: ExamPilotAgent) -> None:
    st.subheader("快速答题")
    st.caption("优先使用真题/课后题；无题时 AI 生成")
    chapter = st.text_input("章节/关键词（可空）", key="quiz_chapter")
    if st.button("开始 5 题", type="primary"):
        agent = refresh_agent()
        reply = agent.handle_command(f"/quiz {chapter}".strip())
        st.session_state.messages = st.session_state.get("messages", [])
        st.session_state.messages.append({"role": "assistant", "content": reply})
        st.info("请到「聊天」页作答，直接在输入框提交答案。")

    if agent.quiz_session and agent.quiz_session.current:
        q = agent.quiz_session.current
        st.markdown(f"**当前题** [{q.get('type')}]")
        st.write(q.get("stem"))
        for opt in q.get("options", []):
            st.write(opt)


def tab_wrong(state: notes.UserState) -> None:
    st.subheader("错题本")
    wrongs = notes.get_open_wrongs(state)
    if not wrongs:
        st.info("刷题答错后会自动收录。也可 /wrong 查看。")
        return
    for i, w in enumerate(wrongs):
        with st.expander(f"{w.get('stem', '')[:40]}…"):
            st.write(f"你的答案：{w.get('user_answer', '')}")
            st.write(f"正确答案：{w.get('correct_answer', '')}")
            st.caption(f"错误次数：{w.get('wrong_count', 1)} | 复习日：{w.get('review_due', '')}")


def main() -> None:
    st.title("ExamPilot — 期末复习领航")
    st.caption("用户输入科目·资料·日期 | RAG + 错题本 + 快速答题")

    agent = refresh_agent()
    state = agent.state
    sidebar_setup(state)
    sidebar_plan(state)
    sidebar_learning(state)
    sidebar_wrongs(state)

    t1, t2, t3 = st.tabs(["💬 聊天", "⚡ 答题", "📕 错题本"])
    with t1:
        tab_chat(agent)
    with t2:
        tab_quiz(agent)
    with t3:
        tab_wrong(state)


if __name__ == "__main__":
    main()
