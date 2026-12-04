"""
Task Progress Tracking Tool (T5)

Watches task states over time:
- Detects tasks whose deadline has passed while still pending → marks overdue.
- Computes progress stats.
- Handles marking tasks complete (and cascading schedule cleanup).

This is a tool *plus* a small service the UI calls directly.
"""

from datetime import datetime
from typing import Optional
from db import queries as q


def refresh_overdue() -> int:
    """
    Keep overdue statuses in sync with deadlines:
    - pending task with a passed deadline  -> overdue
    - overdue task whose deadline was edited into the future -> pending
    Returns the number of status changes made.
    """
    now = datetime.now()
    changed = 0

    for task in q.get_pending_tasks():
        deadline = task.get("deadline")
        if not deadline:
            continue
        try:
            deadline_dt = datetime.fromisoformat(deadline)
        except ValueError:
            continue
        if deadline_dt < now:
            q.mark_task_overdue(task["id"])
            changed += 1

    for task in q.get_overdue_tasks():
        deadline = task.get("deadline")
        if not deadline:
            continue
        try:
            deadline_dt = datetime.fromisoformat(deadline)
        except ValueError:
            continue
        if deadline_dt >= now:
            q.update_task(task["id"], status="pending")
            changed += 1

    return changed


def complete_task(task_id: int) -> bool:
    """Mark a task completed and remove its schedule blocks."""
    ok = q.mark_task_complete(task_id)
    if ok:
        from db.database import get_connection
        conn = get_connection()
        conn.execute("DELETE FROM schedule WHERE task_id = ?", (task_id,))
        conn.commit()
        conn.close()
    return ok


def reopen_task(task_id: int) -> bool:
    """Move a task back to pending (e.g. user marked complete by accident)."""
    return q.update_task(task_id, status="pending")


def get_progress_stats() -> dict:
    """
    Returns:
    {
        total, completed, pending, overdue,
        completion_rate (0–100), progress_message
    }
    """
    counts = q.get_task_counts()
    total = counts.get("total") or 0
    completed = counts.get("completed") or 0
    pending = counts.get("pending") or 0
    overdue = counts.get("overdue") or 0

    rate = (completed / total * 100) if total else 0.0

    if total == 0:
        message = "No tasks yet — add some on the AI Planner or My Tasks page."
    elif overdue > 0:
        message = f"You have {overdue} overdue task(s). Consider replanning to recover."
    elif rate >= 80:
        message = "Excellent — you're almost through everything."
    elif pending > 0:
        message = f"{pending} task(s) remaining. Keep going."
    else:
        message = "All tasks are done. 🎉"

    return {
        "total": total,
        "completed": completed,
        "pending": pending,
        "overdue": overdue,
        "completion_rate": round(rate, 1),
        "progress_message": message,
    }
