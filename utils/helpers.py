"""
helpers.py — Shared utilities used by both the agent and the UI.
"""

from datetime import datetime, date, timedelta
from typing import Optional


PRIORITY_COLORS = {
    "high":   "#ef4444",   # red
    "medium": "#f59e0b",   # amber
    "low":    "#22c55e",   # green
}

PRIORITY_BG = {
    "high":   "#fef2f2",
    "medium": "#fffbeb",
    "low":    "#f0fdf4",
}

STATUS_COLORS = {
    "pending":   "#3b82f6",   # blue
    "completed": "#22c55e",   # green
    "overdue":   "#ef4444",   # red
    "scheduled": "#8b5cf6",   # purple
}

STATUS_EMOJI = {
    "pending":   "⏳",
    "completed": "✅",
    "overdue":   "🔴",
    "scheduled": "📅",
}

PRIORITY_EMOJI = {
    "high":   "🔴",
    "medium": "🟡",
    "low":    "🟢",
}


def format_deadline(deadline_str: Optional[str]) -> str:
    """Convert an ISO datetime string to a friendly display string."""
    if not deadline_str:
        return "No deadline"
    try:
        dt = datetime.fromisoformat(deadline_str)
        today = date.today()
        tomorrow = today + timedelta(days=1)
        if dt.date() == today:
            return f"Today at {dt.strftime('%I:%M %p')}"
        elif dt.date() == tomorrow:
            return f"Tomorrow at {dt.strftime('%I:%M %p')}"
        return dt.strftime("%a, %b %d at %I:%M %p")
    except (ValueError, TypeError):
        return deadline_str


def hours_until(deadline_str: Optional[str]) -> Optional[float]:
    """Return hours from now until the deadline, or None."""
    if not deadline_str:
        return None
    try:
        dt = datetime.fromisoformat(deadline_str)
        diff = (dt - datetime.now()).total_seconds()
        return max(diff / 3600, 0)
    except (ValueError, TypeError):
        return None


def priority_badge(priority: str) -> str:
    emoji = PRIORITY_EMOJI.get(priority, "⚪")
    return f"{emoji} {priority.capitalize()}"


def status_badge(status: str) -> str:
    emoji = STATUS_EMOJI.get(status, "•")
    return f"{emoji} {status.capitalize()}"


def duration_label(hours: float) -> str:
    """Format a float hour value into a human string: 1.5 → '1h 30m'"""
    if hours is None:
        return "—"
    h = int(hours)
    m = int(round((hours - h) * 60))
    if h and m:
        return f"{h}h {m}m"
    if h:
        return f"{h}h"
    return f"{m}m"


def validate_task_input(title: str, duration: float) -> list[str]:
    """Return a list of validation error messages, or an empty list if valid."""
    errors = []
    if not title or not title.strip():
        errors.append("Task title cannot be empty.")
    if len(title.strip()) > 200:
        errors.append("Task title is too long (max 200 characters).")
    if duration <= 0:
        errors.append("Duration must be greater than 0.")
    if duration > 24:
        errors.append("Duration cannot exceed 24 hours.")
    return errors
