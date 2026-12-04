"""
Progress & Replanning page — Track completion, handle delays, replan.

NOTE ON HTML RENDERING:
Streamlit's st.markdown runs content through a Markdown parser before
honoring unsafe_allow_html=True. Any line with 4+ leading spaces is
treated as an indented code block and displayed as literal text.
All HTML in this file is therefore built flush-left (zero indentation)
using string concatenation, not triple-quoted f-strings.
"""

import streamlit as st
from datetime import datetime
from db import queries as q
from agent.tools.tracker import refresh_overdue, get_progress_stats, complete_task
from agent.tools.replanner import replan
from utils.helpers import format_deadline, duration_label, priority_badge, PRIORITY_COLORS


# ── HTML builder helpers (all flush-left) ─────────────────────────────────────

def _progress_bar_html(rate: float, label: str = "") -> str:
    """Single flush-left progress bar string safe for st.markdown."""
    pct = max(0, min(100, rate))
    color = "#22c55e" if pct >= 80 else "#6366f1" if pct >= 40 else "#f59e0b"
    html = ""
    html += '<div style="margin:0.5rem 0;">'
    if label:
        html += f'<div style="font-size:0.82rem; color:#475569; margin-bottom:4px;">{label}</div>'
    html += '<div class="progress-wrapper">'
    html += f'<div class="progress-fill" style="width:{pct:.1f}%; background:{color};"></div>'
    html += '</div>'
    html += f'<div style="font-size:0.78rem; color:#64748b; text-align:right;">{pct:.0f}%</div>'
    html += '</div>'
    return html


def _priority_row_html(pri: str, total: int, rate: float) -> str:
    """One priority-level progress row, flush-left."""
    color = PRIORITY_COLORS.get(pri, "#64748b")
    bar = _progress_bar_html(rate)   # already flush-left
    html = ""
    html += '<div style="display:flex; align-items:center; gap:1rem; margin-bottom:0.4rem;">'
    html += f'<div style="width:90px; font-size:0.85rem; font-weight:600; color:{color};">{pri.capitalize()} ({total})</div>'
    html += f'<div style="flex:1;">{bar}</div>'
    html += '</div>'
    return html


def _overdue_card_html(task: dict) -> str:
    """Overdue task card, flush-left."""
    title = task.get("title", "Task")
    deadline_text = format_deadline(task.get("deadline"))
    dur = duration_label(task.get("duration", 1.0))
    html = ""
    html += '<div class="task-card status-overdue">'
    html += f'<div class="task-title">&#128308; {title}</div>'
    html += '<div class="task-meta">'
    html += f'<span>Deadline was: {deadline_text}</span>'
    html += f'<span>&#9201; {dur}</span>'
    html += '</div>'
    html += '</div>'
    return html


def _schedule_block_html(block: dict) -> str:
    """Replan result schedule block, flush-left."""
    task = block.get("task", {})
    priority = block.get("priority", "medium")
    start_str = block["start"].strftime("%I:%M %p")
    end_str = block["end"].strftime("%I:%M %p")
    title = task.get("title", "Task")
    pri_label = priority_badge(priority)
    dur = duration_label(block.get("duration", 1.0))
    html = ""
    html += f'<div class="schedule-block priority-{priority}">'
    html += f'<div class="schedule-time">{start_str} &#8594; {end_str}</div>'
    html += f'<div class="schedule-title">{title}</div>'
    html += '<div class="task-meta">'
    html += f'<span>{pri_label}</span>'
    html += f'<span>&#9201; {dur}</span>'
    html += '</div>'
    html += '</div>'
    return html


def _explanation_box_html(icon: str, heading: str, body: str, extra_style: str = "") -> str:
    """Agent explanation box, flush-left."""
    style = f'class="explanation-box" style="margin-top:1rem; {extra_style}"' if extra_style else 'class="explanation-box"'
    html = ""
    html += f'<div {style}>'
    html += f'<div class="label">{icon} {heading}</div>'
    html += body
    html += '</div>'
    return html


# ── Page render ───────────────────────────────────────────────────────────────

def render():
    st.markdown("## 📈 Progress & Replanning")
    st.markdown("Track your completion, review delays, and replan when things change.")

    refresh_overdue()
    stats = get_progress_stats()

    # ── Overview metrics ──────────────────────────────────────────────────────
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("📋 Total", stats["total"])
    with c2:
        st.metric("✅ Done", stats["completed"])
    with c3:
        st.metric("⏳ Pending", stats["pending"])
    with c4:
        st.metric("🔴 Overdue", stats["overdue"])

    st.markdown(
        _progress_bar_html(stats["completion_rate"], "Overall Completion Rate"),
        unsafe_allow_html=True,
    )
    st.caption(stats["progress_message"])

    st.markdown("---")

    # ── Per-priority breakdown ─────────────────────────────────────────────────
    all_tasks = q.get_all_tasks()

    for pri in ["high", "medium", "low"]:
        group = [t for t in all_tasks if t["priority"] == pri]
        if not group:
            continue
        done  = sum(1 for t in group if t["status"] == "completed")
        total = len(group)
        rate  = done / total * 100 if total else 0
        st.markdown(_priority_row_html(pri, total, rate), unsafe_allow_html=True)

    st.markdown("---")

    # ── Overdue tasks ─────────────────────────────────────────────────────────
    overdue_tasks = q.get_overdue_tasks()

    if overdue_tasks:
        st.markdown("#### 🔴 Overdue Tasks")
        st.caption("These tasks missed their deadline. You can mark them complete or replan.")

        for task in overdue_tasks:
            st.markdown(_overdue_card_html(task), unsafe_allow_html=True)
            c1, c2 = st.columns(2)
            with c1:
                if st.button("✅ Mark Complete", key=f"prog_complete_{task['id']}"):
                    complete_task(task["id"])
                    st.rerun()
            with c2:
                if st.button("🔃 Move Back to Pending", key=f"prog_pending_{task['id']}"):
                    q.update_task(task["id"], status="pending")
                    st.rerun()
            st.markdown("")

    # ── Replanning section ────────────────────────────────────────────────────
    st.markdown("---")
    st.markdown("#### 🔄 Replan Schedule")
    st.markdown(
        "If your situation has changed — tasks delayed, new tasks added, or you have more/less time — "
        "replan below. The agent will recalculate priorities based on current deadlines."
    )

    pending_tasks = q.get_pending_tasks()

    if not pending_tasks:
        st.info("No pending tasks to replan.")
        return

    with st.form("replan_form"):
        col1, col2 = st.columns(2)
        with col1:
            new_hours = st.number_input(
                "How many hours are available now?",
                min_value=0.5, max_value=16.0, value=2.0, step=0.5
            )
        with col2:
            st.markdown("")
            st.markdown("")
            start_now = st.checkbox("Start from right now", value=True)

        st.markdown("**Which tasks are delayed? (Optional)**")
        delayed_ids = []
        for task in pending_tasks:
            checked = st.checkbox(
                f"{task['title']} (due: {format_deadline(task.get('deadline'))})",
                key=f"delay_check_{task['id']}"
            )
            if checked:
                delayed_ids.append(task["id"])

        replan_btn = st.form_submit_button("🔄 Generate New Plan", type="primary", use_container_width=True)

    if replan_btn:
        with st.spinner("Recalculating your schedule..."):
            start_time = datetime.now() if start_now else None
            result = replan(
                available_hours=new_hours,
                start_time=start_time,
                delayed_task_ids=delayed_ids if delayed_ids else None,
            )

        st.success("Schedule updated!")

        st.markdown(
            _explanation_box_html("🔄", "What Changed", result.get("changes", "")),
            unsafe_allow_html=True,
        )
        st.markdown("")

        if result["blocks"]:
            st.markdown("#### New Schedule")
            for block in result["blocks"]:
                st.markdown(_schedule_block_html(block), unsafe_allow_html=True)

        if result["unscheduled"]:
            st.markdown("#### Couldn't Fit")
            for t in result["unscheduled"]:
                st.markdown(f"- 📌 **{t['title']}** — {duration_label(t.get('duration', 1))} needed")

        st.markdown(
            _explanation_box_html("🧠", "Agent Reasoning", result["explanation"]),
            unsafe_allow_html=True,
        )
