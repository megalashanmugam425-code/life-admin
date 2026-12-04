"""
Deadline Analysis Tool (T2)

Converts human-readable deadline strings into absolute datetimes.
Also calculates hours remaining and flags urgency levels.

Supported formats (in priority order):
  - Relative:  "tomorrow", "today", "in 3 days", "next Monday"
  - Day names: "Friday", "this Friday", "next Friday"
  - Explicit:  "December 25", "Dec 25", "2024-12-25"
"""

import re
from datetime import datetime, timedelta, date
from typing import Optional
from dateutil import parser as dateutil_parser

# Map day-name strings to Python weekday numbers (Mon=0 … Sun=6)
WEEKDAY_MAP = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
    "mon": 0, "tue": 1, "wed": 2, "thu": 3,
    "fri": 4, "sat": 5, "sun": 6,
}


def _next_weekday(weekday: int, after: date) -> date:
    """Return the next occurrence of `weekday` strictly after `after`."""
    days_ahead = weekday - after.weekday()
    if days_ahead <= 0:
        days_ahead += 7
    return after + timedelta(days=days_ahead)


def _strip_non_deadline_text(text: str) -> str:
    """
    Remove availability phrases before deadline parsing so that
    "I have 3 hours available today from 6 PM to 9 PM" never produces
    a bogus 'today' deadline or a '6 PM' time.
    """
    cleaned = AVAILABILITY_RE.sub(" ", text)
    cleaned = SCHEDULE_WINDOW_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\bi\s+have\s+\d+(?:\.\d+)?\s+hours?\b", " ", cleaned, flags=re.IGNORECASE)
    return cleaned


# Availability / schedule-window phrases that must never yield a deadline
AVAILABILITY_RE = re.compile(
    r"\b\d+\s+hours?\s+(available|free|today|spare)\b"
    r"|\bhours?\s+(available|free)\b"
    r"|\bi\s+have\s+\d+\s+hours?\s+available\b",
    re.IGNORECASE,
)
SCHEDULE_WINDOW_RE = re.compile(
    r"\bfrom\s+\d{1,2}\s*(?::\d{2})?\s*(am|pm)\s+to\s+\d{1,2}\s*(?::\d{2})?\s*(am|pm)\b",
    re.IGNORECASE,
)


def parse_deadline(text: str, reference: Optional[datetime] = None) -> Optional[datetime]:
    """
    Given a raw text string that may contain a deadline, return a datetime.
    Returns None if no deadline can be found.

    NOTE: 'today' is only treated as a deadline when the segment actually
    describes a task with a deadline ("due today", "by today"). The
    availability filter must run first so "3 hours available today"
    does not produce a fake deadline.
    """
    if not text:
        return None

    now = reference or datetime.now()
    today = now.date()

    # Scrub availability / schedule-window phrases first
    text = _strip_non_deadline_text(text)
    lower = text.lower()

    if not lower.strip():
        return None

    # ── Relative keywords (must be anchored to a due/by phrase) ────────────
    # "due today", "by today", "today" only when directly tied to a deadline
    if re.search(r"\b(due|by|before|until|till)\s+today\b", lower):
        return datetime.combine(today, datetime.min.time().replace(hour=23, minute=59))

    if re.search(r"\b(due|by|before|until|till)\s+tomorrow\b", lower) or re.search(r"\btomorrow\b", lower):
        # bare "tomorrow" in a task segment is a deadline ("assignment due tomorrow")
        return datetime.combine(today + timedelta(days=1), datetime.min.time().replace(hour=23, minute=59))

    # "in N days / weeks"
    m = re.search(r"in\s+(\d+)\s+(day|days|week|weeks)", lower)
    if m:
        n = int(m.group(1))
        unit = m.group(2)
        delta = timedelta(days=n) if "day" in unit else timedelta(weeks=n)
        return datetime.combine(today + delta, datetime.min.time().replace(hour=23, minute=59))

    # "next Monday / this Friday / due Friday" etc.
    m = re.search(
        r"\b(next|this)?\s*(monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|wed|thu|fri|sat|sun)\b",
        lower,
    )
    if m:
        prefix = m.group(1)
        day_name = m.group(2)
        target_wd = WEEKDAY_MAP[day_name]
        if prefix == "next":
            # Always the weekday in the NEXT calendar week
            days_until_monday = (7 - today.weekday()) % 7
            next_monday = today + timedelta(days=days_until_monday if days_until_monday > 0 else 7)
            days_ahead = (target_wd - next_monday.weekday()) % 7
            target = next_monday + timedelta(days=days_ahead)
        elif prefix == "this":
            days_ahead = (target_wd - today.weekday()) % 7
            target = today + timedelta(days=days_ahead)
        else:
            # Bare day name: nearest future occurrence, including today
            days_ahead = (target_wd - today.weekday()) % 7
            target = today + timedelta(days=days_ahead)
        return datetime.combine(target, datetime.min.time().replace(hour=23, minute=59))

    # ── Explicit dates via dateutil ("December 25", "2024-12-10") ────────────
    try:
        # Pass only the cleaned text to avoid dateutil grabbing time-of-day
        # from availability windows ("6 PM to 9 PM")
        parsed = dateutil_parser.parse(text, fuzzy=True, default=now)
        if parsed.date() >= today:
            if parsed.hour == 0 and parsed.minute == 0:
                parsed = parsed.replace(hour=23, minute=59)
            return parsed
    except (ValueError, OverflowError):
        pass

    return None


def analyze_deadlines(tasks: list[dict], reference: Optional[datetime] = None) -> list[dict]:
    """
    Enrich each task dict with:
      - deadline_dt:      datetime object (or None)
      - deadline_str:     human-friendly string
      - hours_remaining:  float (or None)
      - urgency_level:    "critical" / "high" / "medium" / "low" / "none"

    Precedence for the deadline:
      1. A stored ISO `deadline` field (DB tasks) — authoritative, never
         re-derived, so replanning does not drift.
      2. Deadline phrases parsed from the raw text (fresh extractions).
    """
    now = reference or datetime.now()
    enriched = []

    for task in tasks:
        deadline_dt = None

        # ── 1. Stored ISO deadline wins (DB path / replanner) ────────────────
        stored = task.get("deadline")
        if stored:
            try:
                deadline_dt = datetime.fromisoformat(stored)
            except (ValueError, TypeError):
                deadline_dt = None

        # ── 2. Fresh extraction: parse the raw text ──────────────────────────
        if deadline_dt is None and task.get("raw_segment") is not None:
            source_text = task.get("raw_segment", "") + " " + task.get("title", "")
            # Remove duration phrases ("that will take 2 hours", "for 2 hours")
            source_text = re.sub(
                r"\b(that\s+will\s+take|which\s+takes?|for|taking)\s+"
                r"\d+(\.\d+)?\s*(hours?|hrs?|h|minutes?|mins?)\b",
                " ", source_text, flags=re.IGNORECASE,
            )
            # Remove "need N hours to prepare/study" — duration, not deadline
            source_text = re.sub(
                r"\bneed\s+\d+(\.\d+)?\s*(hours?|hrs?)\s+(to\s+)?"
                r"(prepare|study|work|practice|review|complete|finish)\b",
                " ", source_text, flags=re.IGNORECASE,
            )
            deadline_dt = parse_deadline(source_text, now)

        if deadline_dt:
            diff = deadline_dt - now
            hours_remaining = max(diff.total_seconds() / 3600, 0)

            if hours_remaining < 12:
                urgency = "critical"
            elif hours_remaining < 24:
                urgency = "high"
            elif hours_remaining < 72:
                urgency = "medium"
            else:
                urgency = "low"

            deadline_str = deadline_dt.strftime("%A, %b %d at %I:%M %p")
        else:
            hours_remaining = None
            urgency = "none"
            deadline_str = "No deadline set"

        enriched.append({
            **task,
            "deadline_dt": deadline_dt,
            "deadline_str": deadline_str,
            "hours_remaining": hours_remaining,
            "urgency_level": urgency,
        })

    return enriched
