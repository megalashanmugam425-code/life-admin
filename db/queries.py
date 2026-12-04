"""
queries.py — All database operations in one place.

Every function takes plain Python values and returns plain Python dicts.
The UI and agent tools never touch SQL directly — they go through here.
"""

import sqlite3
from datetime import datetime
from typing import Optional
from db.database import get_connection


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _row_to_dict(row: sqlite3.Row) -> dict:
    return dict(row)


# ─── Task CRUD ────────────────────────────────────────────────────────────────

def add_task(
    title: str,
    deadline: Optional[str] = None,
    duration: float = 1.0,
    priority: str = "medium",
    description: str = "",
    status: str = "pending",
) -> int:
    """Insert a new task. Returns the new task's id."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO tasks (title, description, deadline, duration, priority, status)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (title.strip(), description.strip(), deadline, duration, priority, status))
    task_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return task_id


def get_all_tasks() -> list[dict]:
    """Return all tasks ordered by deadline, then priority."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM tasks
        ORDER BY
            CASE priority WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END,
            deadline ASC NULLS LAST
    """)
    rows = cursor.fetchall()
    conn.close()
    return [_row_to_dict(r) for r in rows]


def get_task_by_id(task_id: int) -> Optional[dict]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
    row = cursor.fetchone()
    conn.close()
    return _row_to_dict(row) if row else None


def update_task(task_id: int, **fields) -> bool:
    """
    Update any combination of task fields.
    Example: update_task(3, status='completed', priority='high')
    """
    if not fields:
        return False
    allowed = {"title", "description", "deadline", "duration", "priority", "status"}
    safe_fields = {k: v for k, v in fields.items() if k in allowed}
    if not safe_fields:
        return False

    set_clause = ", ".join(f"{k} = ?" for k in safe_fields)
    values = list(safe_fields.values()) + [datetime.now().isoformat(), task_id]

    conn = get_connection()
    conn.execute(
        f"UPDATE tasks SET {set_clause}, updated_at = ? WHERE id = ?",
        values,
    )
    conn.commit()
    conn.close()
    return True


def delete_task(task_id: int) -> bool:
    conn = get_connection()
    conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    conn.execute("DELETE FROM schedule WHERE task_id = ?", (task_id,))
    conn.commit()
    conn.close()
    return True


def mark_task_complete(task_id: int) -> bool:
    return update_task(task_id, status="completed")


def mark_task_overdue(task_id: int) -> bool:
    return update_task(task_id, status="overdue")


# ─── Filtered queries ─────────────────────────────────────────────────────────

def get_tasks_by_status(status: str) -> list[dict]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tasks WHERE status = ? ORDER BY deadline ASC", (status,))
    rows = cursor.fetchall()
    conn.close()
    return [_row_to_dict(r) for r in rows]


def get_pending_tasks() -> list[dict]:
    return get_tasks_by_status("pending")


def get_overdue_tasks() -> list[dict]:
    return get_tasks_by_status("overdue")


def get_completed_tasks() -> list[dict]:
    return get_tasks_by_status("completed")


def get_task_counts() -> dict:
    """Return a summary dict used by the dashboard."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed,
            SUM(CASE WHEN status = 'pending'   THEN 1 ELSE 0 END) AS pending,
            SUM(CASE WHEN status = 'overdue'   THEN 1 ELSE 0 END) AS overdue
        FROM tasks
    """)
    row = cursor.fetchone()
    conn.close()
    return _row_to_dict(row)


# ─── Schedule ─────────────────────────────────────────────────────────────────

def clear_schedule_for_date(date_str: str) -> None:
    """Remove all schedule blocks for a given date before writing new ones."""
    conn = get_connection()
    conn.execute("DELETE FROM schedule WHERE date = ?", (date_str,))
    conn.commit()
    conn.close()


def save_schedule_blocks(blocks: list[dict]) -> None:
    """
    Save a list of schedule blocks.
    Each block: {task_id, date, start_time, end_time}
    """
    conn = get_connection()
    conn.executemany("""
        INSERT INTO schedule (task_id, date, start_time, end_time)
        VALUES (:task_id, :date, :start_time, :end_time)
    """, blocks)
    conn.commit()
    conn.close()


def get_schedule_for_date(date_str: str) -> list[dict]:
    """Return schedule blocks with task details joined in."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT
            s.id        AS schedule_id,
            s.date,
            s.start_time,
            s.end_time,
            t.id        AS task_id,
            t.title,
            t.priority,
            t.status,
            t.duration,
            t.deadline
        FROM schedule s
        JOIN tasks t ON s.task_id = t.id
        WHERE s.date = ?
        ORDER BY s.start_time
    """, (date_str,))
    rows = cursor.fetchall()
    conn.close()
    return [_row_to_dict(r) for r in rows]


def get_todays_schedule() -> list[dict]:
    from datetime import date
    return get_schedule_for_date(date.today().isoformat())
