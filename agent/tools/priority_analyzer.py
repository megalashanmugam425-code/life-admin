"""
Priority Analysis Tool (T3)

Scores each task using an urgency × importance matrix, then assigns
a human-readable priority label: high / medium / low.

Score formula:
    final_score = (urgency_score × 0.6) + (importance_weight × 0.4)

Urgency score is derived from hours_remaining:
    < 12h  → 1.0  (critical)
    < 24h  → 0.85
    < 48h  → 0.65
    < 72h  → 0.45
    < 168h → 0.25  (within a week)
    else   → 0.1

Importance weight comes from task_extractor.py's classification.
"""

from typing import Optional


URGENCY_SCORE_MAP = [
    (12,  1.00),
    (24,  0.85),
    (48,  0.65),
    (72,  0.45),
    (168, 0.25),
]


def _urgency_score(hours_remaining: Optional[float], status: Optional[str] = None) -> float:
    """Overdue tasks always get maximum urgency."""
    if status == "overdue":
        return 1.0
    if hours_remaining is None:
        return 0.1
    for threshold, score in URGENCY_SCORE_MAP:
        if hours_remaining < threshold:
            return score
    return 0.1


def _duration_factor(duration: Optional[float]) -> float:
    """
    Shorter tasks get a small boost: they can be finished inside one
    session, so scheduling them first clears work quickly.
    Range: 0 (very long) .. 1 (short).
    """
    if duration is None:
        return 0.5
    if duration <= 0.5:
        return 1.0
    if duration <= 1.0:
        return 0.8
    if duration <= 2.0:
        return 0.5
    return 0.2


def _priority_label(score: float) -> str:
    if score >= 0.65:
        return "high"
    if score >= 0.35:
        return "medium"
    return "low"


def _build_explanation(task: dict, urgency_score: float, final_score: float) -> str:
    """Generate a one-line natural-language explanation of the priority decision."""
    title = task.get("title", "This task")
    priority = task.get("priority", "medium")
    hours = task.get("hours_remaining")
    importance = task.get("importance_weight", 0.5)
    task_type = task.get("type", "general")

    parts = []

    if hours is not None:
        if hours < 12:
            parts.append(f"due in under 12 hours (critical urgency)")
        elif hours < 24:
            parts.append(f"due in {hours:.0f} hours (high urgency)")
        elif hours < 72:
            parts.append(f"due in {hours:.0f} hours")
        else:
            days = hours / 24
            parts.append(f"due in {days:.0f} days")
    else:
        parts.append("no deadline set")

    if task_type in ("exam", "interview"):
        parts.append(f"high-impact {task_type}")
    elif task_type == "payment":
        parts.append("financial consequence if missed")
    elif task_type == "application":
        parts.append("opportunity-sensitive")

    urgency_label = task.get("urgency_level", "low")
    reason = f"{title}: {', '.join(parts)} → {priority.upper()} priority (score {final_score:.2f})"
    return reason


def analyze_priorities(tasks: list[dict]) -> list[dict]:
    """
    Input:  tasks from deadline_analyzer (with hours_remaining, importance_weight)
    Output: same list enriched with priority, priority_score, priority_reason.
    Sorted highest priority first.

    Formula:
        score = (urgency_score * 0.55) + (importance_weight * 0.35) + (duration_factor * 0.10)
    Tasks with no deadline get a low urgency_score (0.1) so they don't
    crowd out tasks with real deadlines.
    """
    scored = []

    for task in tasks:
        hours = task.get("hours_remaining")
        importance = task.get("importance_weight", 0.5)
        status = task.get("status", "pending")
        duration = task.get("duration") or 1.0

        u_score = _urgency_score(hours, status)
        d_factor = _duration_factor(duration)
        final_score = (u_score * 0.55) + (importance * 0.35) + (d_factor * 0.10)
        final_score = round(final_score, 3)
        label = _priority_label(final_score)

        enriched = {
            **task,
            "priority": label,
            "priority_score": final_score,
        }
        enriched["priority_reason"] = _build_explanation(enriched, u_score, final_score)
        scored.append(enriched)

    # Highest score first. Ties: earlier deadline first.
    scored.sort(
        key=lambda t: (
            -t["priority_score"],
            t.get("hours_remaining") if t.get("hours_remaining") is not None else float("inf"),
        )
    )

    return scored
