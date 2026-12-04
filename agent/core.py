"""
Agent Core (Orchestrator)

Workflow:
    input -> T1 extract -> T2 deadlines -> T3 priorities -> T4 schedule
          -> deduplicate against DB -> persist -> return PlanResult

LLM hook: replace extract_tasks() with an LLM call; everything downstream
stays the same.
"""

import re
from datetime import datetime
from typing import Optional

from agent.tools.task_extractor import extract_tasks
from agent.tools.deadline_analyzer import analyze_deadlines
from agent.tools.priority_analyzer import analyze_priorities
from agent.tools.scheduler import generate_schedule
from db import queries as q


# Matches "from 6 PM", "from 6:00 PM", "starting at 18:00" etc.
_START_TIME_RE = re.compile(
    r"\bfrom\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b"
    r"|\bstarting\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b",
    re.IGNORECASE,
)
_AVAIL_HOURS_RE = re.compile(
    r"\bi\s+have\s+(\d+(?:\.\d+)?)\s+hours?\s+available\b",
    re.IGNORECASE,
)


def _extract_start_time(text: str, today: datetime) -> Optional[datetime]:
    """
    Pull an explicit start time like '6 PM' out of the user's text.
    Returns a datetime on today's date, or None.
    """
    m = _START_TIME_RE.search(text)
    if not m:
        return None
    hour_str = m.group(1) or m.group(4)
    min_str  = m.group(2) or m.group(5)
    ampm     = (m.group(3) or m.group(6) or "").lower()
    if hour_str is None:
        return None
    hour = int(hour_str)
    minute = int(min_str) if min_str else 0
    if ampm == "pm" and hour != 12:
        hour += 12
    elif ampm == "am" and hour == 12:
        hour = 0
    try:
        return today.replace(hour=hour, minute=minute, second=0, microsecond=0)
    except ValueError:
        return None


def _extract_available_hours(text: str) -> Optional[float]:
    """Pull explicit available hours out of the text, e.g. '3 hours available'."""
    m = _AVAIL_HOURS_RE.search(text)
    if m:
        return float(m.group(1))
    return None


def _is_duplicate(title: str, existing_titles: set[str]) -> bool:
    """Case-insensitive, whitespace-normalised duplicate check."""
    norm = re.sub(r"\s+", " ", title.lower().strip())
    return norm in existing_titles


class PlanResult:
    """Structured output from the agent — the UI reads from this object."""

    def __init__(
        self,
        tasks: list[dict],
        schedule_blocks: list[dict],
        deferred: list[dict],
        unscheduled: list[dict],
        explanation: str,
        total_hours: float,
        errors: list[str],
    ):
        self.tasks = tasks
        self.schedule_blocks = schedule_blocks
        self.deferred = deferred
        self.unscheduled = unscheduled
        self.explanation = explanation
        self.total_hours = total_hours
        self.errors = errors
        self.success = len(errors) == 0

    def to_dict(self) -> dict:
        return {
            "tasks": self.tasks,
            "schedule_blocks": self.schedule_blocks,
            "deferred": self.deferred,
            "unscheduled": self.unscheduled,
            "explanation": self.explanation,
            "total_hours": self.total_hours,
            "errors": self.errors,
            "success": self.success,
        }


def run_agent(
    user_input: str,
    available_hours: float,
    start_time: Optional[datetime] = None,
) -> PlanResult:
    """
    Main entry point.  Call this from the UI with the user's message.
    Returns a PlanResult — never raises (errors go into result.errors).
    """
    errors = []
    now = datetime.now()
    today_dt = now.replace(hour=0, minute=0, second=0, microsecond=0)

    # ── Validate inputs ───────────────────────────────────────────────────────
    if not user_input or not user_input.strip():
        return PlanResult([], [], [], [], "Please describe your tasks.", 0.0, ["Empty input"])

    if available_hours <= 0 or available_hours > 24:
        errors.append("Available hours must be between 0.5 and 24. Defaulting to 1 hour.")
        available_hours = 1.0

    # ── Override available_hours if stated explicitly in text ─────────────────
    text_hours = _extract_available_hours(user_input)
    if text_hours and 0 < text_hours <= 24:
        available_hours = text_hours

    # ── Determine schedule start time ─────────────────────────────────────────
    # Priority: 1) explicit time in text ("from 6 PM")
    #           2) start_time argument from UI
    #           3) current time
    text_start = _extract_start_time(user_input, now)
    if text_start and text_start > now:
        effective_start = text_start
    elif start_time is not None:
        effective_start = start_time
    else:
        effective_start = now

    today_str = effective_start.date().isoformat()

    # ── T1: Extract tasks ─────────────────────────────────────────────────────
    try:
        raw_tasks = extract_tasks(user_input)
    except Exception as e:
        return PlanResult([], [], [], [], "", 0.0, [f"Task extraction failed: {e}"])

    if not raw_tasks:
        return PlanResult(
            [], [], [], [],
            "I couldn't identify any specific tasks in your message. "
            "Try mentioning tasks like assignments, meetings, or applications with their deadlines.",
            0.0, [],
        )

    # ── T2: Deadline analysis ─────────────────────────────────────────────────
    try:
        tasks_with_deadlines = analyze_deadlines(raw_tasks, reference=now)
    except Exception as e:
        errors.append(f"Deadline analysis error: {e}")
        tasks_with_deadlines = raw_tasks

    # ── T3: Priority analysis ─────────────────────────────────────────────────
    try:
        tasks_with_priorities = analyze_priorities(tasks_with_deadlines)
    except Exception as e:
        errors.append(f"Priority analysis error: {e}")
        tasks_with_priorities = tasks_with_deadlines

    # ── Deduplication against existing DB tasks ───────────────────────────────
    # Fetch normalised titles already in DB so we don't insert duplicates
    existing = q.get_all_tasks()
    existing_titles = {
        re.sub(r"\s+", " ", t["title"].lower().strip())
        for t in existing
    }

    new_tasks = []
    for task in tasks_with_priorities:
        norm = re.sub(r"\s+", " ", task.get("title", "").lower().strip())
        if norm in existing_titles:
            # Reuse the existing DB row: find it and attach its id
            for ex in existing:
                if re.sub(r"\s+", " ", ex["title"].lower().strip()) == norm:
                    task = dict(task, id=ex["id"])
                    break
            new_tasks.append(task)
        else:
            existing_titles.add(norm)
            new_tasks.append(task)

    tasks_with_priorities = new_tasks

    # ── Persist only NEW tasks to DB ──────────────────────────────────────────
    for task in tasks_with_priorities:
        if task.get("id"):
            # Already in DB — just update priority/deadline in case they changed
            q.update_task(
                task["id"],
                priority=task.get("priority", "medium"),
                deadline=(task["deadline_dt"].isoformat() if task.get("deadline_dt") else None),
                duration=task.get("duration") or 1.0,
            )
        else:
            deadline_iso = task["deadline_dt"].isoformat() if task.get("deadline_dt") else None
            task_id = q.add_task(
                title=task.get("title", "Unnamed task"),
                deadline=deadline_iso,
                duration=task.get("duration") or 1.0,   # unstated -> 1h, flagged
                priority=task.get("priority", "medium"),
                description=task.get("raw_segment", ""),
                status="pending",
            )
            task["id"] = task_id

    # ── T4: Generate schedule ─────────────────────────────────────────────────
    try:
        schedule_result = generate_schedule(
            tasks_with_priorities, available_hours, start_time=effective_start
        )
    except Exception as e:
        errors.append(f"Scheduling error: {e}")
        schedule_result = {
            "blocks": [], "deferred_tasks": [],
            "unscheduled": [dict(t, postpone_reason="Scheduling failed.") for t in tasks_with_priorities],
            "explanation": "Scheduling failed.", "total_scheduled_hours": 0.0,
        }

    # ── Persist schedule blocks ───────────────────────────────────────────────
    q.clear_schedule_for_date(today_str)
    blocks_to_save = []
    for block in schedule_result["blocks"]:
        task_id = block.get("task_id") or block["task"].get("id")
        if task_id:
            blocks_to_save.append({
                "task_id": task_id,
                "date": today_str,
                "start_time": block["start"].strftime("%H:%M"),
                "end_time": block["end"].strftime("%H:%M"),
            })
    if blocks_to_save:
        try:
            q.save_schedule_blocks(blocks_to_save)
        except Exception as e:
            errors.append(f"Could not save schedule: {e}")

    return PlanResult(
        tasks=tasks_with_priorities,
        schedule_blocks=schedule_result["blocks"],
        deferred=schedule_result["deferred_tasks"],
        unscheduled=schedule_result["unscheduled"],
        explanation=schedule_result["explanation"],
        total_hours=schedule_result["total_scheduled_hours"],
        errors=errors,
    )
