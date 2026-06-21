"""RepoPilot Streamlit 应用。"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import streamlit as st

from repo_pilot.agent.agent import RepoPilotAgent
from repo_pilot.notes import user_state as notes

st.set_page_config(page_title="RepoPilot", page_icon="🧭", layout="wide")

USER_ID = "default"


@st.cache_resource
def load_agent() -> RepoPilotAgent:
    state = notes.load(USER_ID)
    return RepoPilotAgent(state)


def refresh_state() -> notes.UserState:
    agent = load_agent()
    agent.state = notes.load(USER_ID)
    return agent.state


def sidebar_panel(state: notes.UserState) -> None:
    st.sidebar.header("🎯 用户目标")
    goal = st.sidebar.text_input("目标", value=state.goal, key="goal_input")
    if goal != state.goal:
        state.goal = goal
        notes.save(state)

    st.sidebar.subheader("📅 7 天计划")
    if not state.plan_7d:
        st.sidebar.info("输入 /plan 或聊天描述目标以生成计划")
    for entry in state.plan_7d:
        day = entry.get("day")
        st.sidebar.markdown(f"**Day {day}**")
        tasks = entry.get("tasks", [])
        done = entry.get("done", [False] * len(tasks))
        for i, task in enumerate(tasks):
            checked = st.sidebar.checkbox(
                task,
                value=done[i] if i < len(done) else False,
                key=f"day{day}_task{i}",
            )
            if i < len(done) and checked != done[i]:
                done[i] = checked
                entry["done"] = done
                notes.save(state)

    st.sidebar.subheader("🚧 阻塞项")
    open_blockers = [b for b in state.blockers if not b.get("resolved")]
    if not open_blockers:
        st.sidebar.success("无未解决阻塞")
    for b in open_blockers:
        st.sidebar.warning(f"[{b.get('date', '')}] {b.get('issue', '')}")

    st.sidebar.markdown("---")
    st.sidebar.caption("命令：/plan /progress /blocker <描述> /clear")


def main() -> None:
    st.title("RepoPilot — 开源贡献领航")
    st.caption("RAG + Context Engineering | hello-agents corpus")

    if "messages" not in st.session_state:
        st.session_state.messages = []

    agent = load_agent()
    state = refresh_state()
    sidebar_panel(state)

    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("sources"):
                with st.expander("引用来源"):
                    for s in msg["sources"]:
                        st.code(s)

    if prompt := st.chat_input("描述你的目标或提问…"):
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        cmd_reply = agent.handle_command(prompt)
        if cmd_reply is not None:
            reply, sources = cmd_reply, []
        else:
            reply, rag_chunks = agent.run(prompt)
            sources = [c["source_path"] for c in rag_chunks[:3]]

        st.session_state.messages.append(
            {"role": "assistant", "content": reply, "sources": sources}
        )
        with st.chat_message("assistant"):
            st.markdown(reply)
            if sources:
                with st.expander("引用来源"):
                    for s in sources:
                        st.code(s)
        st.rerun()


if __name__ == "__main__":
    main()
