"""
My Tasks page — Full CRUD: view, add, edit, delete, mark complete.
"""

import streamlit as st
from datetime import datetime, date
from db import queries as q
from agent.tools.tracker import refresh_overdue, complete_task, reopen_task
from utils.helpers import (
    format_deadline, duration_label, priority_badge,
    status_badge, validate_task_input, PRIORITY_COLORS
)


PRIORITY_OPTIONS = ["high", "medium", "low"]
STATUS_OPTIONS   = ["pending", "completed", "overdue"]


def _add_task_form():
    """Inline form to add a task manually."""
    with st.expander("➕ Add a Task Manually", expanded=False):
        with st.form("add_task_form", clear_on_submit=True):
            title = st.text_input("Task title *", placeholder="e.g. Submit assignment")
            desc  = st.text_area("Description (optional)", height=60)

            col1, col2, col3 = st.columns(3)
            with col1:
                deadline_date = st.date_input("Deadline date", value=None)
            with col2:
                deadline_time = st.time_input("Deadline time", value=datetime.now().replace(hour=23, minute=59, second=0))
            with col3:
                duration = st.number_input("Duration (hours)", min_value=0.25, max_value=24.0, value=1.0, step=0.25)

            col4, col5 = st.columns(2)
            with col4:
                priority = st.selectbox("Priority", PRIORITY_OPTIONS, index=1)

            submitted = st.form_submit_button("Add Task", type="primary")

            if submitted:
                errors = validate_task_input(title, duration)
                if errors:
                    for e in errors:
                        st.error(e)
                else:
                    deadline_iso = None
                    if deadline_date:
                        deadline_dt = datetime.combine(deadline_date, deadline_time)
                        deadline_iso = deadline_dt.isoformat()

                    q.add_task(
                        title=title,
                        deadline=deadline_iso,
                        duration=duration,
                        priority=priority,
                        description=desc,
                    )
                    st.success(f"Task \"{title}\" added successfully.")
                    st.rerun()


def _edit_task_dialog(task: dict):
    """Edit form shown below the task row."""
    key = f"edit_{task['id']}"
    with st.form(key):
        st.markdown(f"**Editing:** {task['title']}")
        title = st.text_input("Title", value=task["title"])
        desc  = st.text_area("Description", value=task.get("description", ""), height=60)

        col1, col2, col3 = st.columns(3)
        with col1:
            existing_deadline = None
            if task.get("deadline"):
                try:
                    existing_deadline = datetime.fromisoformat(task["deadline"]).date()
                except ValueError:
                    pass
            deadline_date = st.date_input("Deadline", value=existing_deadline)
        with col2:
            existing_time = datetime.now().replace(hour=23, minute=59, second=0)
            if task.get("deadline"):
                try:
                    existing_time = datetime.fromisoformat(task["deadline"]).time()
                except ValueError:
                    pass
            deadline_time = st.time_input("Time", value=existing_time)
        with col3:
            duration = st.number_input(
                "Duration (hrs)", min_value=0.25, max_value=24.0,
                value=float(task.get("duration", 1.0)), step=0.25
            )

        col4, col5 = st.columns(2)
        with col4:
            current_priority = task.get("priority", "medium")
            priority = st.selectbox(
                "Priority", PRIORITY_OPTIONS,
                index=PRIORITY_OPTIONS.index(current_priority)
            )
        with col5:
            current_status = task.get("status", "pending")
            status = st.selectbox(
                "Status", STATUS_OPTIONS,
                index=STATUS_OPTIONS.index(current_status)
            )

        save = st.form_submit_button("Save Changes", type="primary")
        if save:
            errors = validate_task_input(title, duration)
            if errors:
                for e in errors:
                    st.error(e)
            else:
                deadline_iso = None
                if deadline_date:
                    deadline_iso = datetime.combine(deadline_date, deadline_time).isoformat()
                q.update_task(
                    task["id"],
                    title=title,
                    description=desc,
                    deadline=deadline_iso,
                    duration=duration,
                    priority=priority,
                    status=status,
                )
                st.session_state.pop(f"editing_{task['id']}", None)
                st.success("Task updated.")
                st.rerun()


def render():
    st.markdown("## 📋 My Tasks")
    st.markdown("View, edit, and manage all your tasks.")

    refresh_overdue()
    _add_task_form()
    st.markdown("---")

    # ── Filters ───────────────────────────────────────────────────────────────
    col1, col2, col3 = st.columns([2, 2, 3])
    with col1:
        filter_status = st.selectbox("Filter by status", ["All", "pending", "completed", "overdue"])
    with col2:
        filter_priority = st.selectbox("Filter by priority", ["All", "high", "medium", "low"])
    with col3:
        search = st.text_input("Search tasks", placeholder="Type to filter by title…")

    # Fetch tasks
    all_tasks = q.get_all_tasks()

    if filter_status != "All":
        all_tasks = [t for t in all_tasks if t["status"] == filter_status]
    if filter_priority != "All":
        all_tasks = [t for t in all_tasks if t["priority"] == filter_priority]
    if search.strip():
        lower = search.lower()
        all_tasks = [t for t in all_tasks if lower in t["title"].lower()]

    if not all_tasks:
        st.markdown(
            '<div class="empty-state">'
            '<div class="empty-icon">📭</div>'
            '<div class="empty-text">No tasks found</div>'
            '<div class="empty-hint">Add tasks manually above or use the AI Planner.</div>'
            '</div>',
            unsafe_allow_html=True,
        )
        return

    st.markdown(f"**{len(all_tasks)} task(s) found**")

    # ── Task list ─────────────────────────────────────────────────────────────
    for task in all_tasks:
        tid = task["id"]
        priority = task.get("priority", "medium")
        status = task.get("status", "pending")

        # Task card (flush-left HTML — Markdown-safe)
        card = ""
        card += f'<div class="task-card priority-{priority} status-{status}">'
        card += '<div style="display:flex; justify-content:space-between; align-items:center;">'
        card += f'<div class="task-title">{task["title"]}</div>'
        card += '<div style="display:flex; gap:0.4rem;">'
        card += f'<span class="badge badge-{priority}">{priority.upper()}</span>'
        card += f'<span class="badge badge-{status}">{status.upper()}</span>'
        card += '</div>'
        card += '</div>'
        card += '<div class="task-meta" style="margin-top:0.35rem;">'
        card += f'<span>&#128197; {format_deadline(task.get("deadline"))}</span>'
        card += f'<span>&#9201; {duration_label(task["duration"])}</span>'
        card += '</div>'
        card += '</div>'
        st.markdown(card, unsafe_allow_html=True)

        # Action buttons
        btn1, btn2, btn3, btn4 = st.columns([2, 2, 2, 1])

        with btn1:
            if status != "completed":
                if st.button("✅ Mark Complete", key=f"complete_{tid}"):
                    complete_task(tid)
                    st.rerun()
            else:
                if st.button("↩ Reopen", key=f"reopen_{tid}"):
                    reopen_task(tid)
                    st.rerun()

        with btn2:
            editing = st.session_state.get(f"editing_{tid}", False)
            label = "🔼 Close Edit" if editing else "✏️ Edit"
            if st.button(label, key=f"edit_btn_{tid}"):
                st.session_state[f"editing_{tid}"] = not editing
                st.rerun()

        with btn3:
            if st.button("🗑 Delete", key=f"delete_{tid}"):
                st.session_state[f"confirm_delete_{tid}"] = True
                st.rerun()

        # Delete confirmation
        if st.session_state.get(f"confirm_delete_{tid}"):
            st.warning(f"Delete **{task['title']}**? This cannot be undone.")
            yes, no = st.columns(2)
            with yes:
                if st.button("Yes, delete", key=f"confirm_yes_{tid}", type="primary"):
                    q.delete_task(tid)
                    st.session_state.pop(f"confirm_delete_{tid}", None)
                    st.rerun()
            with no:
                if st.button("Cancel", key=f"confirm_no_{tid}"):
                    st.session_state.pop(f"confirm_delete_{tid}", None)
                    st.rerun()

        # Inline edit form
        if st.session_state.get(f"editing_{tid}"):
            _edit_task_dialog(task)

        st.markdown("")  # spacing
