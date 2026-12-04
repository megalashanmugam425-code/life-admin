"""
Smart Schedule page — Visual daily timeline with task blocks.

NOTE ON HTML RENDERING:
Streamlit's st.markdown runs content through a Markdown parser BEFORE
honoring unsafe_allow_html. Any HTML line indented by 4+ spaces is
treated as an indented code block and displayed as literal text.
All HTML in this file is therefore flush-left (zero indentation).
"""

import streamlit as st
from datetime import date, datetime, timedelta
from db import queries as q
from utils.helpers import duration_label, priority_badge, format_deadline, PRIORITY_COLORS


def _time_to_minutes(time_str: str) -> int:
    """Convert 'HH:MM' to minutes from midnight."""
    h, m = map(int, time_str.split(":"))
    return h * 60 + m


def _build_timeline_html(blocks: list[dict]) -> str:
    """Render a horizontal visual timeline as HTML (flush-left)."""
    if not blocks:
        return ""

    # Determine time window
    all_starts = [_time_to_minutes(b["start_time"]) for b in blocks]
    all_ends   = [_time_to_minutes(b["end_time"])   for b in blocks]
    t_min = max(min(all_starts) - 30, 0)
    t_max = min(max(all_ends)   + 30, 24 * 60)
    span  = t_max - t_min

    color_map = {"high": "#ef4444", "medium": "#f59e0b", "low": "#22c55e"}

    rows = []
    for b in blocks:
        s = _time_to_minutes(b["start_time"])
        e = _time_to_minutes(b["end_time"])
        left  = (s - t_min) / span * 100
        width = (e - s)     / span * 100
        color = color_map.get(b.get("priority", "medium"), "#6366f1")
        title = (b.get("title", "Task") or "Task")[:28]
        tooltip = f"{b.get('title', '')} ({b['start_time']}\u2013{b['end_time']})"
        rows.append(
            f'<div style="position:absolute; left:{left:.1f}%; width:{width:.1f}%; '
            f'background:{color}; border-radius:6px; height:36px; '
            f'display:flex; align-items:center; padding:0 8px; '
            f'font-size:0.75rem; font-weight:600; color:#fff; '
            f'white-space:nowrap; overflow:hidden; text-overflow:ellipsis;" '
            f'title="{tooltip}">'
            f'{title}'
            f'</div>'
        )

    # Hour markers
    markers = []
    for hour in range(int(t_min // 60), int(t_max // 60) + 1):
        pos = (hour * 60 - t_min) / span * 100
        if 0 <= pos <= 100:
            label = f"{hour:02d}:00"
            markers.append(
                f'<div style="position:absolute; left:{pos:.1f}%; top:0; '
                f'font-size:0.65rem; color:#94a3b8; transform:translateX(-50%);">{label}</div>'
            )

    # Flush-left assembly (no leading indentation anywhere)
    html = ""
    html += '<div style="margin:1rem 0;">'
    html += '<div style="position:relative; height:18px; margin-bottom:4px;">'
    html += "".join(markers)
    html += '</div>'
    html += '<div style="position:relative; height:44px; background:#f1f5f9; border-radius:8px; overflow:visible;">'
    html += "".join(rows)
    html += '</div>'
    html += '</div>'
    return html


def _schedule_block_html(i: int, block: dict) -> str:
    """
    Build one schedule-block card as a single flush-left HTML string.

    Markdown-safe: zero leading whitespace on every line, no blank lines,
    so st.markdown(unsafe_allow_html=True) parses it as an HTML block
    instead of an indented code block.
    """
    priority = block.get("priority", "medium")
    status = block.get("status", "pending")

    duration_mins = _time_to_minutes(block["end_time"]) - _time_to_minutes(block["start_time"])
    dur_label = duration_label(max(duration_mins / 60, 0))

    title = block.get("title", "Task") or "Task"
    deadline_text = format_deadline(block.get("deadline"))
    pri_label = priority_badge(priority)

    done_style = "text-decoration:line-through; opacity:0.6;" if status == "completed" else ""
    status_badge_html = (
        '<span style="font-size:0.72rem; background:#dcfce7; color:#15803d; '
        'padding:2px 8px; border-radius:999px; font-weight:600;">&#10033; DONE</span>'
        if status == "completed"
        else ""
    )

    html = ""
    html += f'<div class="schedule-block priority-{priority}">'
    html += '<div style="display:flex; justify-content:space-between; align-items:center;">'
    html += '<div>'
    html += f'<div class="schedule-time">{i}. &nbsp; {block["start_time"]} \u2013 {block["end_time"]}</div>'
    html += f'<div class="schedule-title" style="{done_style}">{title}</div>'
    html += '</div>'
    html += '<div style="text-align:right;">'
    html += status_badge_html
    html += '<div class="task-meta" style="justify-content:flex-end; margin-top:4px;">'
    html += f'<span>{pri_label}</span>'
    html += f'<span>&#9201; {dur_label}</span>'
    html += '</div>'
    html += '</div>'
    html += '</div>'
    html += '<div class="task-meta" style="margin-top:0.3rem;">'
    html += f'<span>&#128197; {deadline_text}</span>'
    html += '</div>'
    html += '</div>'
    return html


def _legend_html() -> str:
    html = ""
    html += '<div style="display:flex; gap:1.5rem; font-size:0.8rem; color:#64748b;">'
    html += '<span>&#128308; High priority</span>'
    html += '<span>&#128992; Medium priority</span>'
    html += '<span>&#128994; Low priority</span>'
    html += '</div>'
    return html


def _empty_state_html() -> str:
    html = ""
    html += '<div class="empty-state">'
    html += '<div class="empty-icon">&#128467;</div>'
    html += '<div class="empty-text">No schedule for this day</div>'
    html += '<div class="empty-hint">Generate one using the AI Planner.</div>'
    html += '</div>'
    return html


def render():
    st.markdown("## 📅 Smart Schedule")
    st.markdown("Your time-blocked schedule for any selected day.")

    # Day selector
    selected_date = st.date_input("Select date", value=date.today())
    date_str = selected_date.isoformat()

    blocks = q.get_schedule_for_date(date_str)

    if not blocks:
        st.markdown(_empty_state_html(), unsafe_allow_html=True)
        return

    # ── Stats row ─────────────────────────────────────────────────────────────
    total_minutes = sum(
        _time_to_minutes(b["end_time"]) - _time_to_minutes(b["start_time"])
        for b in blocks
    )
    total_hours = total_minutes / 60

    c1, c2, c3 = st.columns(3)
    with c1:
        st.metric("📦 Blocks", len(blocks))
    with c2:
        st.metric("⏱ Total Time", duration_label(total_hours))
    with c3:
        high_count = sum(1 for b in blocks if b.get("priority") == "high")
        st.metric("🔴 High Priority", high_count)

    # ── Visual timeline ───────────────────────────────────────────────────────
    st.markdown("#### Visual Timeline")
    st.markdown(_build_timeline_html(blocks), unsafe_allow_html=True)

    # ── Detailed block cards ──────────────────────────────────────────────────
    st.markdown("#### Schedule Blocks")

    for i, block in enumerate(blocks, 1):
        st.markdown(_schedule_block_html(i, block), unsafe_allow_html=True)

    # ── Legend ─────────────────────────────────────────────────────────────────
    st.markdown("---")
    st.markdown(_legend_html(), unsafe_allow_html=True)
