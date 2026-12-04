"""
Dashboard page — Overview of tasks, stats, and today's schedule.

HTML builders are flush-left (zero indentation) because Streamlit's
st.markdown treats 4+ leading spaces as an indented code block.
"""

import streamlit as st
from datetime import date
from db import queries as q
from agent.tools.tracker import refresh_overdue, get_progress_stats
from utils.helpers import (
    format_deadline, duration_label, priority_badge,
    status_badge, PRIORITY_COLORS, STATUS_COLORS
)


def _schedule_block_html(block: dict) -> str:
    priority = block.get("priority", "medium")
    status = block.get("status", "pending")
    done_style = "opacity:0.5; text-decoration:line-through;" if status == "completed" else ""
    html = ""
    html += f'<div class="schedule-block priority-{priority}">'
    html += f'<div class="schedule-time">{block["start_time"]} \u2013 {block["end_time"]}</div>'
    html += f'<div class="schedule-title" style="{done_style}">{block["title"]}</div>'
    html += '<div class="task-meta">'
    html += f'<span>{priority_badge(priority)}</span>'
    html += f'<span>&#9201; {duration_label(block["duration"])}</span>'
    html += '</div>'
    html += '</div>'
    return html


def _high_priority_card(task: dict) -> str:
    status_icon = "&#128308;" if task["status"] == "overdue" else "&#128293;"
    deadline_text = format_deadline(task.get("deadline"))
    html = ""
    html += f'<div class="task-card priority-high status-{task["status"]}">'
    html += f'<div class="task-title">{status_icon} {task["title"]}</div>'
    html += '<div class="task-meta">'
    html += f'<span>&#128197; {deadline_text}</span>'
    html += f'<span>&#9201; {duration_label(task["duration"])}</span>'
    html += '</div>'
    html += '</div>'
    return html


def _recent_card(task: dict) -> str:
    priority = task.get("priority", "medium")
    status = task.get("status", "pending")
    html = ""
    html += f'<div class="task-card priority-{priority} status-{status}">'
    html += f'<div class="task-title">{task["title"]}</div>'
    html += '<div class="task-meta">'
    html += f'<span>{priority_badge(priority)}</span>'
    html += f'<span>{status_badge(status)}</span>'
    html += f'<span>&#128197; {format_deadline(task.get("deadline"))}</span>'
    html += f'<span>&#9201; {duration_label(task["duration"])}</span>'
    html += '</div>'
    html += '</div>'
    return html


def _empty_state_html() -> str:
    html = ""
    html += '<div class="empty-state">'
    html += '<div class="empty-icon">&#128465;</div>'
    html += '<div class="empty-text">No schedule for today</div>'
    html += '<div class="empty-hint">Use the AI Planner to generate one.</div>'
    html += '</div>'
    return html


def render():
    st.markdown("## 🏠 Dashboard")
    st.markdown("Your personal life admin overview — updated in real time.")

    refresh_overdue()
    stats = get_progress_stats()

    # ── Metric row ────────────────────────────────────────────────────────────
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("📋 Total Tasks", stats["total"])
    with c2:
        st.metric("✅ Completed", stats["completed"])
    with c3:
        st.metric("⏳ Pending", stats["pending"])
    with c4:
        st.metric("🔴 Overdue", stats["overdue"],
                  delta=f"-{stats['overdue']} need attention" if stats["overdue"] else None,
                  delta_color="inverse")

    # ── Progress bar ──────────────────────────────────────────────────────────
    st.markdown("---")
    rate = stats["completion_rate"]
    st.markdown(f"**Overall Progress — {rate:.0f}% complete**")
    st.progress(rate / 100)
    st.caption(stats["progress_message"])

    # ── Today's schedule + High-priority tasks ─────────────────────────────
    st.markdown("---")
    left, right = st.columns([3, 2])

    with left:
        st.markdown("#### 📅 Today's Schedule")
        today_blocks = q.get_todays_schedule()

        if not today_blocks:
            st.markdown(_empty_state_html(), unsafe_allow_html=True)
        else:
            for block in today_blocks:
                st.markdown(_schedule_block_html(block), unsafe_allow_html=True)

    with right:
        st.markdown("#### 🔴 High-Priority Tasks")
        all_tasks = q.get_all_tasks()
        high_tasks = [t for t in all_tasks if t["priority"] == "high" and t["status"] != "completed"]

        if not high_tasks:
            st.info("No high-priority pending tasks. 🎉")
        else:
            for task in high_tasks[:5]:
                st.markdown(_high_priority_card(task), unsafe_allow_html=True)

    # ── Recent activity ───────────────────────────────────────────────────────
    st.markdown("---")
    st.markdown("#### 🕐 Recent Tasks")
    all_tasks = q.get_all_tasks()
    recent = all_tasks[:6]

    if not recent:
        st.caption("No tasks yet. Head to the AI Planner to get started.")
    else:
        for task in recent:
            st.markdown(_recent_card(task), unsafe_allow_html=True)
