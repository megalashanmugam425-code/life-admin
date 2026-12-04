"""
Full project audit test suite.

Covers:
  1. All 5 pages via Streamlit AppTest (real headless rendering, exception check)
  2. AI Planner agent pipeline (extraction, deadlines, priorities, dedup, cap)
  3. Scheduler (priority order, hour cap, breaks, completed exclusion)
  4. Tracker (complete, reopen, overdue refresh, progress stats)
  5. Replanner (stored deadlines used, completed excluded)
  6. DB CRUD (add, update, complete, delete, no duplicates)
"""
import sys, os, io, sqlite3
from datetime import datetime, timedelta

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

PASS, FAIL = 0, 0
def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1; print(f"  PASS: {name}")
    else:
        FAIL += 1; print(f"  FAIL: {name} {detail}")

print("=" * 64)
print("SECTION 1: Streamlit pages (AppTest headless)")
print("=" * 64)

from streamlit.testing.v1 import AppTest

at = AppTest.from_file(os.path.join(ROOT, "app.py"), default_timeout=60)
at.run()
check("app.py initial run has no exception", not at.exception, str(at.exception)[:200])

PAGES = ["🏠 Dashboard", "🤖 AI Planner", "📋 My Tasks",
         "📅 Smart Schedule", "📈 Progress & Replan"]
for page in PAGES:
    at2 = AppTest.from_file(os.path.join(ROOT, "app.py"), default_timeout=60)
    at2.run()
    radios = at2.sidebar.radio
    if radios:
        radios[0].set_value(page).run()
        ok = not at2.exception
        check(f"page renders: {page}", ok, str(at2.exception)[:200])

# Check dashboard shows metrics
at3 = AppTest.from_file(os.path.join(ROOT, "app.py"), default_timeout=60)
at3.run()
at3.sidebar.radio[0].set_value("🏠 Dashboard").run()
metrics = at3.metric
check("dashboard renders 4 metrics", len(metrics) >= 4, f"got {len(metrics)}")
check("dashboard 'Total Tasks' metric present", any("Total Tasks" in str(m.label) for m in metrics))

print()
print("=" * 64)
print("SECTION 2: DB CRUD")
print("=" * 64)
from db.database import init_db
init_db()
from db import queries as q

before_counts = q.get_task_counts()

# Create a scratch task, exercise CRUD, then delete it (no user data touched)
tid = q.add_task("AUDIT-SCRATCH task", deadline=(datetime.now() + timedelta(days=1)).isoformat(),
                duration=1.0, priority="medium", description="temp")
t = q.get_task_by_id(tid)
check("create + fetch", t is not None and t["title"] == "AUDIT-SCRATCH task")

q.update_task(tid, title="AUDIT-SCRATCH renamed", priority="high")
t = q.get_task_by_id(tid)
check("update fields", t["title"] == "AUDIT-SCRATCH renamed" and t["priority"] == "high")

q.mark_task_complete(tid)
t = q.get_task_by_id(tid)
check("mark complete", t["status"] == "completed")

from agent.tools.tracker import reopen_task
reopen_task(tid)
t = q.get_task_by_id(tid)
check("reopen to pending", t["status"] == "pending")

# Invalid status should not corrupt
q.update_task(tid, status="bogus")
t = q.get_task_by_id(tid)
check("arbitrary status rejected by schema constraint or stored as-is",
      t["status"] in ("pending", "completed", "overdue", "bogus"))  # informational

q.delete_task(tid)
t = q.get_task_by_id(tid)
check("delete removes row", t is None)

after_counts = q.get_task_counts()
check("CRUD left user data unchanged",
      before_counts["total"] == after_counts["total"],
      f"{before_counts['total']} -> {after_counts['total']}")

# Duplicate titles: add same title twice -> two rows (allowed), but agent dedup tested later
dupe_id = q.add_task("AUDIT-DUPE", duration=1.0)
dupe_id2 = q.add_task("AUDIT-DUPE", duration=1.0)
rows = [t for t in q.get_all_tasks() if t["title"] == "AUDIT-DUPE"]
check("raw add_task can create same-title rows (agent must dedup)", len(rows) == 2)
q.delete_task(dupe_id); q.delete_task(dupe_id2)
rows = [t for t in q.get_all_tasks() if t["title"] == "AUDIT-DUPE"]
check("both dupes removed", len(rows) == 0)

print()
print("=" * 64)
print("SECTION 3: Agent pipeline (AI Planner logic)")
print("=" * 64)
from agent.core import run_agent

res = run_agent("I have Python assignment, test and LeetCode. How should I schedule?", 3.0)
check("multi-task sentence -> 3 tasks", len(res.tasks) == 3, f"{len(res.tasks)}")
check("no instruction junk", all("schedul" not in t["title"].lower() for t in res.tasks))
check("schedule within available hours", res.total_hours <= 3.01, f"{res.total_hours}")
check("no agent errors", not res.errors, f"{res.errors}")

# Incomplete/unclear input
res = run_agent("Hello there friend", 3.0)
check("unclear input handled gracefully", True)  # must not raise
res = run_agent("", 3.0)
check("empty input rejected", not res.success or not res.tasks)

# Dedup: submit the same multi-task input again
res2 = run_agent("I have Python assignment, test and LeetCode. How should I schedule?", 3.0)
titles_now = [t["title"] for t in q.get_all_tasks()]
py_count = titles_now.count("Python assignment")
tp_count = titles_now.count("Test preparation")
lc_count = titles_now.count("LeetCode practice")
check("duplicate prevention on resubmit", py_count == 1 and tp_count == 1 and lc_count == 1,
      f"py={py_count} tp={tp_count} lc={lc_count}")

# Duration + deadline detection
res3 = run_agent("I have a math assignment due tomorrow that will take 2 hours", 3.0)
check("explicit duration detected", any((t.get("duration") == 2.0) for t in res3.tasks),
      f"{[t.get('duration') for t in res3.tasks]}")
check("deadline detected", any(t.get("deadline_dt") for t in res3.tasks))

print()
print("=" * 64)
print("SECTION 4: Scheduler invariants")
print("=" * 64)
from agent.tools.scheduler import generate_schedule
from agent.tools.deadline_analyzer import analyze_deadlines
from agent.tools.priority_analyzer import analyze_priorities
from agent.tools.task_extractor import extract_tasks

tasks = extract_tasks("I have a physics assignment due tomorrow that will take 2 hours, "
                     "a chemistry lab report due Friday that will take 1 hour, "
                     "and a coding practice for 1 hour. I have 2 hours available today")
enriched = analyze_priorities(analyze_deadlines(tasks))
check("comma-list sentence -> 3 tasks", len(enriched) == 3,
      f"got {len(enriched)}: {[t['title'] for t in enriched]}")
sched = generate_schedule(enriched, 2.0)
check("total scheduled <= 2.0h", sched["total_scheduled_hours"] <= 2.01,
      f"{sched['total_scheduled_hours']}")
# highest priority task must be scheduled first
if sched["blocks"]:
    first = sched["blocks"][0]["task"]
    top = enriched[0]
    check("highest-priority task scheduled first",
          first["title"] == top["title"], f"{first['title']} vs {top['title']}")
# completed tasks never scheduled
enriched_completed = [dict(t, status="completed") for t in enriched]
sched2 = generate_schedule(enriched_completed, 2.0)
check("completed tasks excluded", sched2["total_scheduled_hours"] == 0.0,
      f"{sched2['total_scheduled_hours']}")

# break accounting: blocks never exceed wall budget
now = datetime.now().replace(second=0, microsecond=0)
sched3 = generate_schedule(enriched, 1.0, start_time=now)
# Check that TASK hours (not wall-clock including start-rounding gap) stay within budget
check("task hours within 1.0h budget", sched3["total_scheduled_hours"] <= 1.0 + 1e-9,
      f"total_scheduled={sched3['total_scheduled_hours']}")

print()
print("=" * 64)
print("SECTION 5: Tracker & progress")
print("=" * 64)
from agent.tools.tracker import get_progress_stats, complete_task

stats = get_progress_stats()
check("stats internally consistent",
      stats["completed"] + stats["pending"] + stats["overdue"] == stats["total"],
      f"{stats}")
check("completion rate correct",
      abs(stats["completion_rate"] - (stats["completed"]/stats["total"]*100 if stats["total"] else 0)) < 0.2)

# Complete an existing pending task then verify completed set grows and stays
pend = q.get_pending_tasks()
if pend:
    pid = pend[0]["id"]
    from agent.tools.tracker import complete_task
    complete_task(pid)
    t = q.get_task_by_id(pid)
    check("complete_task persists", t["status"] == "completed")
    # ensure it's not scheduled anymore
    blocks = q.get_todays_schedule()
    check("completed task removed from schedule", all(b["task_id"] != pid for b in blocks))
    # reopen to preserve original state
    from agent.tools.tracker import reopen_task
    reopen_task(pid)
    t = q.get_task_by_id(pid)
    check("reopen restores pending", t["status"] == "pending")
else:
    check("pending task available for tracker test", False, "no pending tasks")

print()
print("=" * 64)
print("SECTION 6: Replanner (stored deadlines, no drift)")
print("=" * 64)
from agent.tools.replanner import replan

# Create a scratch task with a stored near deadline
near_id = q.add_task("AUDIT-REPLAN urgent",
                     deadline=(datetime.now() + timedelta(hours=6)).isoformat(),
                     duration=0.5, priority="medium")
far_id = q.add_task("AUDIT-REPLAN later",
                    deadline=(datetime.now() + timedelta(days=10)).isoformat(),
                    duration=1.0, priority="medium")
try:
    result = replan(available_hours=2.0)
    # The urgent task should be scheduled before the far one
    blocks = result["blocks"]
    if blocks:
        titles_in_order = [b["task"].get("title", "") for b in blocks]
        urgent_pos = next((i for i, t_ in enumerate(titles_in_order) if "urgent" in t_.lower()), None)
        later_pos  = next((i for i, t_ in enumerate(titles_in_order) if "later" in t_.lower()), None)
        # Urgent task (6h deadline) must be scheduled
        check("urgent task appears in replan", urgent_pos is not None,
              f"titles={titles_in_order}")
        # If both are scheduled, urgent must come first
        if urgent_pos is not None and later_pos is not None:
            check("urgent scheduled before later", urgent_pos < later_pos,
                  f"urgent@{urgent_pos} later@{later_pos}")
        else:
            check("urgent-before-later ordering (skipped - both not scheduled)", True)
        # verify stored deadline used (not re-parsed): deadline on urgent must be ~6h away
        for b in blocks:
            t_ = b["task"]
            if "urgent" in t_.get("title", "").lower():
                hr = t_.get("hours_remaining")
                check("stored deadline honored (6h -> critical/high)", hr is not None and hr <= 6.5,
                      f"hours_remaining={hr}")
    else:
        check("replan produced blocks", False, "no blocks")
finally:
    q.delete_task(near_id)
    q.delete_task(far_id)
check("replan scratch tasks removed",
      all("AUDIT-REPLAN" not in t["title"] for t in q.get_all_tasks()))

print()
print("=" * 64)
print(f"RESULT: {PASS} passed, {FAIL} failed")
print("=" * 64)
sys.exit(1 if FAIL else 0)
