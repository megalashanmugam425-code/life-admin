"""
Schedule Replanning Tool (T6)

Called when any of these events occur:
  - A task is marked delayed or cannot be finished on time.
  - New tasks are added after the initial plan was made.
  - The user clicks "Replan" after their situation changes.

The replanner:
1. Fetches all pending (non-completed, non-overdue) tasks from the DB.
2. Re-runs priority analysis on current state (deadlines are now closer).
3. Regenerates the schedule with updated available hours.
4. Saves the new schedule blocks to the DB (replacing the old ones).
5. Returns the new plan + an explanation of what changed.
"""

from datetime import datetime
from typing import Optional

from db import queries as q
from agent.tools.deadline_analyzer import analyze_deadlines
from agent.tools.priority_analyzer import analyze_priorities
from agent.tools.scheduler import generate_schedule


def replan(
    available_hours: float,
    start_time: Optional[datetime] = None,
    delayed_task_ids: Optional[list[int]] = None,
) -> dict:
    """
    Returns the same structure as scheduler.generate_schedule(), plus:
      - 'changes': a plain-English description of what changed.
    """
    now = start_time or datetime.now()
    today = now.date().isoformat()

    # Mark any user-flagged tasks as still pending (not failed — just delayed)
    # They'll get re-prioritized with the new time remaining.
    if delayed_task_ids:
        for tid in delayed_task_ids:
            q.update_task(tid, status="pending")

    # Pull all pending tasks
    raw_tasks = q.get_pending_tasks()

    if not raw_tasks:
        return {
            "blocks": [],
            "deferred_tasks": [],
            "unscheduled": [],
            "explanation": "All tasks are done or overdue — nothing to replan.",
            "total_scheduled_hours": 0.0,
            "changes": "No pending tasks found.",
        }

    # Annotate with deadline / urgency / priority (recalculated from NOW)
    tasks_with_deadlines = analyze_deadlines(raw_tasks, reference=now)
    tasks_with_priorities = analyze_priorities(tasks_with_deadlines)

    # Clear today's old schedule before writing the new one
    q.clear_schedule_for_date(today)

    # Generate new schedule
    result = generate_schedule(tasks_with_priorities, available_hours, start_time=now)

    # Persist the new blocks
    blocks_to_save = []
    for block in result["blocks"]:
        task_id = block.get("task_id") or block["task"].get("id")
        if task_id:
            blocks_to_save.append({
                "task_id": task_id,
                "date": today,
                "start_time": block["start"].strftime("%H:%M"),
                "end_time": block["end"].strftime("%H:%M"),
            })

    if blocks_to_save:
        q.save_schedule_blocks(blocks_to_save)

    # Build a change summary
    if delayed_task_ids:
        delayed_titles = []
        for tid in delayed_task_ids:
            task = q.get_task_by_id(tid)
            if task:
                delayed_titles.append(task["title"])
        changes = (
            f"Replanned because these tasks were delayed: "
            + ", ".join(f'"{t}"' for t in delayed_titles)
            + f". Deadlines are now closer — priorities have been recalculated."
        )
    else:
        changes = (
            f"Schedule rebuilt at {now.strftime('%H:%M')} with {len(raw_tasks)} pending task(s). "
            "Priorities reflect current deadlines."
        )

    return {**result, "changes": changes}
