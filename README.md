# Personal Life Admin Agent

An AI-powered personal assistant that helps students and working professionals manage tasks, deadlines, and daily schedules — without needing a paid AI API.

---

## How to Run

**Step 1 — Install Python 3.11+**
Download from https://python.org if not already installed.

**Step 2 — Install dependencies**
```bash
pip install -r requirements.txt
```

**Step 3 — Start the app**
```bash
streamlit run app.py
```

The app opens at http://localhost:8501

---

## Project Structure

```
personal-life-admin-agent/
├── app.py                      # Streamlit entry point + navigation
├── agent/
│   ├── core.py                 # Agent orchestrator — wires all tools together
│   └── tools/
│       ├── task_extractor.py   # T1: Extract tasks from natural language
│       ├── deadline_analyzer.py # T2: Parse deadlines into datetime objects
│       ├── priority_analyzer.py # T3: Score tasks by urgency × importance
│       ├── scheduler.py        # T4: Build a time-blocked daily schedule
│       ├── tracker.py          # T5: Track completion, detect overdue
│       └── replanner.py        # T6: Rebuild schedule after changes
├── db/
│   ├── database.py             # SQLite schema + connection
│   └── queries.py              # All CRUD operations
├── pages/
│   ├── dashboard.py            # Overview metrics + today's schedule
│   ├── ai_planner.py           # Natural language input → plan
│   ├── my_tasks.py             # Full task CRUD
│   ├── smart_schedule.py       # Visual timeline
│   └── progress.py             # Completion tracking + replan
├── utils/helpers.py            # Shared formatters and validators
├── assets/style.css            # Custom UI styling
└── requirements.txt
```

---

## Agent Workflow

```
User input → T1 (extract) → T2 (deadlines) → T3 (priority) → T4 (schedule)
                                                                     ↓
                                                            Save to SQLite
                                                                     ↓
                                                            Display in UI
```

The agent uses a **rule-based urgency × importance matrix** — no LLM API required.
The architecture has clear LLM hooks: replace the extraction or scoring steps with
an API call and nothing else changes.

---

## Priority Formula

```
priority_score = (urgency_score × 0.6) + (importance_weight × 0.4)

Urgency score based on hours until deadline:
  < 12h → 1.0 (critical)
  < 24h → 0.85
  < 48h → 0.65
  < 72h → 0.45
  < 7d  → 0.25
  else  → 0.1

Importance weight based on task type:
  Exam / interview      → 0.9–0.95
  Payment / assignment  → 0.8–0.85
  Application / project → 0.7–0.75
  Errand / reading      → 0.3–0.5
```

---

## Example Input

```
I have a Python assignment due tomorrow, an internship application due Friday,
and an interview next Monday. I have 3 hours available today.
```

The agent will extract 3 tasks, calculate urgency, prioritize them, and generate
a 3-hour schedule with an explanation.

---

Built for Homingo Hackathon Edition 01 — Agents Track — Problem A3.
