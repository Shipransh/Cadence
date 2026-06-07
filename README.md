# Shift Scheduler

A locally-run Flask web application for team leaders to generate, manage, and export employee shift schedules. Fully offline — no external services, no database server, no login required.

## Quick Start

```bash
# Install dependencies (one-time)
python3.9 -m pip install -r requirements.txt

# Seed demo data (Bangalore 24x7 ops centre — wipes existing data)
python3.9 seed_data.py --reset

# Run the app
python3.9 run.py
```

The browser opens automatically at `http://localhost:5001`.

## First Run

On first launch the Setup Wizard runs automatically:

1. Enter your **team name**
2. Upload your **roster** (`.xlsx` or `.csv` from HR) — or skip to add employees manually
3. Map column headers to app fields (ID, Name, Role, etc.)
4. Review validation, then confirm import
5. You're done — the wizard never appears again

## Core Workflow

```
Add employees → Add shift templates → Generate schedule → Review → Publish → Export PPTX
```

1. **People** — Set up employees, skills, availability windows, and holidays
2. **Shift Templates** — Define your shifts (Morning, Afternoon, Night) with headcounts and required skills
3. **Generate** — The scheduler fills the week using equity scores, fatigue rules, and availability
4. **Review & Publish** — Preview the draft, fix gaps, then publish (crash-safe write)
5. **Export** — Download the 7-slide PPTX deck or iCal files for employees

## Features

| Feature | Location |
|---|---|
| Greedy schedule generation with equity scoring | `/schedule` → Generate |
| FullCalendar drag-drop editor | `/schedule` |
| What-If simulator (mark absences, see gaps) | `/schedule` → What-If |
| Trade requests (3-stage workflow) | `/trades` |
| On-call queue cycling | `/oncall` |
| PTO request management | `/pto` |
| Fatigue & labor compliance checks | `/reports/fatigue` |
| Pre-approval health checklist | `/reports/health` |
| Equity distribution report | `/reports/equity` |
| **Business Planning — headcount, skills, holidays** | `/planning` |
| 7-slide PPTX weekly deck | `/export` |
| Per-employee iCal export | `/export` |
| Employee self-service portal | `/portal` |

## Business Planning (`/planning`)

The planning dashboard is available to managers and admins. It has five tabs:

| Tab | What it shows |
|---|---|
| **Headcount Planner** | Interactive sliders (attrition %, PTO %, coverage target, work days/week) → recommended FTE per shift and gap vs current headcount. Updates live via AJAX. |
| **Coverage Matrix** | Day × shift grid across 2–8 weeks. Green = OK, amber = understaffed, red = empty. |
| **Skills Risk** | Per-skill: certified count, daily demand, 90-day expiry alerts, buffer. Risk rated critical/high/medium/low. |
| **Holiday Impact** | Upcoming Indian holidays with coverage multiplier, scheduled headcount, and gap. |
| **Recommendations** | Auto-generated prioritised action list from all four analyses. |

### Headcount formula

```
absence_multiplier = 1 / (1 − attrition% − PTO%)
effective_daily    = min_headcount × coverage_ratio × absence_multiplier
emps_needed        = ceil(effective_daily × days_per_week / work_days_per_employee)
```

## Seed Data (Bangalore 24x7)

`seed_data.py` populates a realistic 24x7 Bangalore operations centre:

- **20 employees** — 2 Team Leads, 4 Senior Agents, 14 Agents (E001–E020)
- **6 skills** — Floor Supervisor, QA Analyst, Escalation Handler, Night Clearance, First Aid, TL Auth
- **3 shift templates** — Morning 06–14, Afternoon 14–22, Night 22–06 (all 7 days)
- **20 Indian public holidays** — Makar Sankranti, Republic Day, Ugadi, Holi, Eid, Good Friday, Ram Navami, Buddha Purnima, Independence Day, Ganesh Chaturthi, Diwali, Karnataka Rajyotsava, Christmas, and more
- Realistic availability restrictions (part-time, new-hire night exclusions)

## Data Storage

All data lives in `data/scheduler.xlsx` — a single Excel workbook with 16 sheets. Back it up by copying the file. To move to a new machine, copy the entire app folder.

## Tech Stack

- Python 3.9, Flask 3.x
- openpyxl (Excel I/O), pandas (data), python-pptx (PPTX), icalendar (iCal)
- FullCalendar.js 6, Bootstrap 5 (both CDN — no npm needed)

## Packaging as Executable (Windows)

```bash
pyinstaller build.spec
# output: dist/ShiftScheduler/ShiftScheduler.exe
```

Each team lead gets their own copy with their own `data/` folder. No Python required on the target machine.

## Configuration

All thresholds live in `data/scheduler.xlsx → config` sheet and are editable at `/config`:

- Compliance: `min_rest_hours`, `max_consecutive_days`, `ot_threshold_weekly`
- Equity weights: `equity_weight_weekend`, `equity_weight_holiday`, `equity_weight_overnight`
- Fatigue: `clopening_warning_hours`, `max_consecutive_nights`
- Scheduling: `team_name`, `coverage_hours_start/end`, `default_seed`

## Crash Safety

Every multi-step write (schedule publish, trade approval) uses an audit log transaction pattern. If the app crashes mid-write, `recovery.py` replays the incomplete operation on next startup. No data is ever partially written.
