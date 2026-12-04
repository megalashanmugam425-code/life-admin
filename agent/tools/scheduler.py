"""
Schedule Planning Tool (T4)

Builds a realistic time-blocked schedule from a prioritized task list
and a number of available hours.

Algorithm (greedy by priority):
1. Sort tasks by priority_score descending.
2. Walk through the list, assigning each task the next free block.
3. A 10-minute break is added after tasks >= 1 hour, counted against
   the wall-clock budget so total work never exceeds available_hours.
4. If a task does not fully fit, it is split: partial block today,
   remainder recorded in deferred_tasks with a reason.
5. Tasks that cannot fit at all go to unscheduled with a reason.
"""

from datetime import datetime, timedelta
from typing import Optional

BREAK_MINUTES = 10


def _round_up_to_half_hour(dt: datetime) -> datetime:
    """Round a datetime up to the next half-hour boundary."""
    minute = dt.minute
    if minute == 0:
        return dt.replace(second=0, microsecond=0)
    elif minute <= 30:
        return dt.replace(minute=30, second=0, microsecond=0)
    else:
        return (dt.replace(minute=0, second=0, microsecond=0)) + timedelta(hours=1)


def generate_schedule(
    tasks: list[dict],
    available_hours: float,
    start_time: Optional[datetime] = None,
    include_breaks: bool = True,
) -> dict:
    """
    Returns:
    {
        "blocks":               [{task_id, task, start, end, duration, priority, status}],
        "deferred_tasks":       [task dicts with postpone_reason + remaining duration],
        "unscheduled":          [task dicts with postpone_reason],
        "explanation":          str,
        "total_scheduled_hours": float  — pure task time, not counting breaks
    }
    """
    now = start_time or datetime.now()
    cursor = _round_up_to_half_hour(now)

    # Defensive sort; T3 already sorted but guard against callers passing unsorted lists
    ordered = sorted(tasks, key=lambda t: -t.get("priority_score", 0.0))
    # Never schedule already-completed tasks
    ordered = [t for t in ordered if t.get("status", "pending") != "completed"]

    blocks = []
    deferred = []
    unscheduled = []
    task_hours_used = 0.0        # pure task time (no breaks) → reported to user
    wall_remaining = float(available_hours)   # wall-clock budget (task + breaks)

    for task in ordered:
        if wall_remaining <= 0.05:
            task = dict(task, postpone_reason="No time remaining in the available window.")
            unscheduled.append(task)
            continue

        need = float(task.get("duration") or 1.0)   # unstated -> 1h assumed
        assumed = task.get("duration") is None

        # Break is added AFTER a task block of >= 1 h, only if there is still
        # time after it — it must come out of the wall budget.
        will_break = include_breaks and need >= 1.0
        break_cost = (BREAK_MINUTES / 60.0) if will_break else 0.0

        if need + break_cost <= wall_remaining + 1e-9:
            # ── Full task fits (with optional break) ─────────────────────
            start = cursor
            end = start + timedelta(hours=need)
            # Only actually insert break time when budget allows it
            actual_break_cost = break_cost if (wall_remaining - need) >= break_cost else 0.0
            will_actually_break = actual_break_cost > 0
            blocks.append({
                "task_id": task.get("id"),
                "task": task,
                "start": start,
                "end": end,
                "duration": need,
                "priority": task.get("priority", "medium"),
                "status": "scheduled",
            })
            task_hours_used += need
            wall_remaining -= need + actual_break_cost
            cursor = end + timedelta(minutes=BREAK_MINUTES if will_actually_break else 0)

        elif need <= wall_remaining:
            # Task fits but break doesn't — schedule task without break
            start = cursor
            end = start + timedelta(hours=need)
            blocks.append({
                "task_id": task.get("id"),
                "task": task,
                "start": start,
                "end": end,
                "duration": need,
                "priority": task.get("priority", "medium"),
                "status": "scheduled",
            })
            task_hours_used += need
            wall_remaining -= need
            cursor = end

        elif wall_remaining >= 0.25:
            # ── Partial fit ───────────────────────────────────────────────
            schedulable = round(wall_remaining, 2)
            start = cursor
            end = start + timedelta(hours=schedulable)
            blocks.append({
                "task_id": task.get("id"),
                "task": task,
                "start": start,
                "end": end,
                "duration": schedulable,
                "priority": task.get("priority", "medium"),
                "status": "partial",
            })
            task_hours_used += schedulable
            remaining_work = round(need - schedulable, 2)
            deferred.append(dict(
                task,
                duration=remaining_work,
                postpone_reason=(
                    f"Only {schedulable:.2g}h of the required {need:.1f}h "
                    f"fit in today's window. {remaining_work:.2g}h deferred to a future session."
                ),
            ))
            wall_remaining = 0.0
            cursor = end

        else:
            # ── Too little time left for even a partial block ─────────────
            mins_left = wall_remaining * 60
            task = dict(
                task,
                postpone_reason=(
                    f"Only {mins_left:.0f} minutes remained — not enough to start "
                    f"this {need:.1f}h task. Postponed to the next available session."
                ),
            )
            unscheduled.append(task)

    explanation = _build_explanation(blocks, deferred, unscheduled, task_hours_used, available_hours)

    return {
        "blocks": blocks,
        "deferred_tasks": deferred,
        "unscheduled": unscheduled,
        "explanation": explanation,
        "total_scheduled_hours": round(task_hours_used, 2),
    }


def _build_explanation(blocks, deferred, unscheduled, used, available) -> str:
    if not blocks:
        return (
            "No tasks could be scheduled — either no pending tasks exist "
            "or available time is too short."
        )

    lines = []

    top_title = blocks[0]["task"].get("title", "your first task")
    top_priority = blocks[0]["priority"]

    lines.append(
        f"Scheduled {len(blocks)} task block(s) using {used:.1f}h "
        f"of your {available:.1f} available hours."
    )
    lines.append(
        f'Started with "{top_title}" ({top_priority} priority) — '
        "tasks with the closest deadlines and highest impact go first."
    )

    if len(blocks) > 1:
        rest = [b["task"].get("title", "task") for b in blocks[1:]]
        lines.append("Also scheduled: " + ", ".join(f'"{s}"' for s in rest) + ".")

    if deferred:
        lines.append("")
        lines.append("Partially scheduled (remainder deferred):")
        for t in deferred:
            lines.append(f'  - "{t.get("title", "task")}": {t.get("postpone_reason", "")}')

    if unscheduled:
        lines.append("")
        lines.append("Postponed — did not fit today:")
        for t in unscheduled:
            lines.append(f'  - "{t.get("title", "task")}": {t.get("postpone_reason", "")}')

    return "\n".join(lines)
