import sys, os
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import py_compile
for f in ["agent/tools/task_extractor.py", "agent/core.py",
          "agent/tools/scheduler.py", "agent/tools/priority_analyzer.py",
          "pages/ai_planner.py"]:
    py_compile.compile(f, doraise=True)
print("PASS: syntax (5 files)")

from agent.tools.task_extractor import extract_tasks

def titles(tasks): return [t["title"] for t in tasks]

passed = failed = 0
def check(name, cond, detail=""):
    global passed, failed
    if cond: passed += 1; print(f"PASS: {name}")
    else:    failed += 1; print(f"FAIL: {name} {detail}")

# ── Test 1: the user's exact bug input ─────────────────────────────────────
tasks = extract_tasks("I have Python assignment, test and LeetCode. How should I schedule?")
ts = titles(tasks)
print(f"  -> {ts}")
check("bug input -> 3 tasks", len(tasks) == 3, f"got {len(tasks)}: {ts}")
check("no instruction task", all("schedul" not in t.lower() for t in ts), f"{ts}")
check("expected titles", ts == ["Python assignment", "Test preparation", "LeetCode practice"], f"{ts}")
check("no duration assumed silently", all(t["duration"] is None for t in tasks))

# ── Test 2: same input as a voice transcript (no punctuation) ───────────────
tasks = extract_tasks("i have python assignment test and leetcode how should i schedule")
ts = titles(tasks)
print(f"  -> {ts}")
check("voice-style -> 3 tasks", len(tasks) == 3, f"got {len(ts)}: {ts}")
check("voice-style has no junk", all("schedul" not in t.lower() for t in ts))

# ── Test 3: list with shared deadline ────────────────────────────────────────
tasks = extract_tasks("I have a math assignment, physics lab report and history essay due Friday")
ts = titles(tasks)
print(f"  -> {ts}")
check("shared-deadline list -> 3 tasks", len(tasks) == 3, f"{ts}")
check("deadline kept in raw text", all("friday" in t["raw_segment"].lower() for t in tasks))

# ── Test 4: single task with explicit duration + deadline (regression) ─────
tasks = extract_tasks("I have a Python assignment due tomorrow that will take 2 hours")
print(f"  -> {titles(tasks)}")
check("single task -> 1 task", len(tasks) == 1, f"{titles(tasks)}")
check("explicit duration kept", tasks[0]["duration"] == 2.0, f"{tasks[0]['duration']}")
check("not flagged assumed", tasks[0]["duration_assumed"] is False)

# ── Test 5: interview + preparation merge (regression) ─────────────────────
tasks = extract_tasks("I have an interview next Monday and need 1 hour to prepare")
print(f"  -> {titles(tasks)}")
check("interview -> 1 task", len(tasks) == 1, f"{titles(tasks)}")
check("interview duration 1h", tasks[0]["duration"] == 1.0, f"{tasks[0]['duration']}")

# ── Test 6: the original 4-task input (regression) ─────────────────────────
tasks = extract_tasks(
    "I have a Python assignment due tomorrow that will take 2 hours. "
    "I have an internship application due Friday that will take 1 hour. "
    "I have an interview next Monday and need 1 hour to prepare. "
    "I also need to study for my semester exam for 2 hours. "
    "I have 3 hours available today from 6 PM to 9 PM. "
    "Please prioritize my tasks based on urgency and importance, "
    "schedule them within my available time, and explain which tasks you postpone and why.")
print(f"  -> {titles(tasks)}")
check("4-task input -> 4 tasks", len(tasks) == 4, f"{titles(tasks)}")
durs = sorted(t["duration"] for t in tasks if t["duration"])
check("durations extracted", durs == [1.0, 1.0, 2.0, 2.0], f"{durs}")

# ── Test 7: full agent run on the bug input ────────────────────────────────
from db.database import init_db
init_db()
from agent.core import run_agent
res = run_agent("I have Python assignment, test and LeetCode. How should I schedule?", 3.0)
print(f"  -> agent: {len(res.tasks)} tasks, {res.total_hours}h, errors={res.errors}")
check("agent -> 3 tasks", len(res.tasks) == 3, f"{res and titles(res.tasks)}")
check("agent within 3h", res.total_hours <= 3.01)
check("no agent errors", not res.errors, f"{res.errors}")

from db import queries as q
dups = [t for t in q.get_all_tasks() if t["title"] in ("Python assignment","Test preparation","LeetCode practice")]
print(f"  -> DB now holds {len(dups)} of the 3 new titles")
check("3 tasks persisted", len(dups) == 3)

# run again - no duplicates
res2 = run_agent("I have Python assignment, test and LeetCode. How should I schedule?", 3.0)
dups2 = [t for t in q.get_all_tasks() if t["title"] in ("Python assignment","Test preparation","LeetCode practice")]
check("no duplicates on resubmit", len(dups2) == 3, f"{len(dups2)}")

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
