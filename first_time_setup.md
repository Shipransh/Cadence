# First-Time Setup Guide

This guide walks you through configuring Shift Scheduler from scratch. By the end you will have employees, shift templates, and a published schedule ready to go. Three worked examples are included at the bottom.

---

## Prerequisites

- App is running (`python3.9 run.py` → opens at `http://localhost:5001`)
- Excel data file does not exist yet (or you ran `python3.9 seed_data.py --reset` to start clean)

---

## Step-by-step Setup

### 1 — Run the Setup Wizard

On first launch the app redirects automatically to `/setup`. The wizard collects:

| Field | What to enter |
|---|---|
| Team name | Display name shown on dashboards and PPTX exports |
| Manager contact | Email address included in iCal event descriptions |
| Coverage hours | Earliest start and latest end across all shifts |
| Min rest hours | Mandatory gap between shifts for the same employee |
| OT threshold | Weekly hours before overtime is flagged |
| Max consecutive days | Days in a row before a day-off is required |

Click **Save & Continue** when done. Setup complete is locked to TRUE and cannot be changed without a data reset.

---

### 2 — Add Skills (optional)

Go to **Skills** (`/skills`). Skills gate which employees can work which shifts.

Examples:
- `Night Shift Clearance` — required for overnight shifts
- `Team Lead Authorization` — required for supervisory shifts
- `First Aid` — required for compliance

If your team has no special skill requirements, skip this step.

---

### 3 — Add Employees

Go to **Employees** (`/employees`) → **Add Employee** or **Import Roster** (CSV/Excel).

Required fields per employee:

| Field | Example |
|---|---|
| ID | E001 (opaque — pick a scheme and stick to it) |
| Name | Jane Smith |
| Role | Team Lead / Senior Agent / Agent |
| Employment type | full-time / part-time |
| Max hours/week | 40 (full-time), 24 (part-time) |
| Hire date | 2024-01-15 |

After adding employees, assign skills from the employee detail page if needed.

---

### 4 — Configure Shift Templates

Go to **Shift Templates** (`/shift-templates`) → **Add Template**.

A shift template defines a repeating shift slot. The scheduler fills these slots with employees.

| Field | Description |
|---|---|
| Name | Human label — shown on all views |
| Start / End time | 24-hour format. Overnight shifts cross midnight (e.g. 22:00 → 06:00) |
| Break minutes | Unpaid break deducted from paid hours |
| Min / Max headcount | Minimum staff needed; maximum allowed |
| Required skills | Comma-separated skill IDs. Employee must hold all of these. |
| Preferred skills | Nice-to-have; scheduler tries to satisfy but won't block |
| Shift type | `normal`, `early-morning`, `overnight`, `night` — drives equity weighting |
| Days of week | 0=Mon … 6=Sun. Select every day the shift runs. |

---

### 5 — Set Availability Constraints (optional)

Go to **Availability** (`/availability`). Mark employees who cannot work certain hours or days — e.g. a part-time employee available only Monday–Friday 07:00–19:00, or a new hire cleared only for day shifts.

The scheduler respects availability windows as hard constraints.

---

### 6 — Add Public Holidays

Go to **Holidays** (`/holidays`). Enter the public holidays relevant to your location. Set the **coverage multiplier** — how many more staff you need relative to a normal day:

- `1.0` = same as normal
- `1.5` = 50% more staff (e.g. reduced team expected)
- `2.0` = double (major holiday, high absenteeism expected)
- `2.5` = peak demand holiday (e.g. Diwali, Christmas)

---

### 7 — Generate and Publish a Schedule

Go to **Schedule** (`/schedule`).

1. Select the week starting date.
2. Click **Generate** — the scheduler assigns employees respecting skills, availability, rest rules, and equity.
3. Review the FullCalendar timeline. Drag shifts to adjust.
4. Check the **Hours RAG bar** above the calendar — green = within ±5% of each employee's weekly limit.
5. Click **Publish** to lock the schedule and make it visible to employees.

---

### 8 — Review Key Configuration Options

Go to **Config** (`/config`) to tune defaults after setup:

| Setting | Where to find it | Note |
|---|---|---|
| Min rest hours | Compliance | Hard gap between consecutive shifts for one employee |
| Allow back-to-back shifts | Fatigue | When **Yes**, consecutive shifts with no rest gap are permitted (still logged as a warning). Use for 24×7 hand-off patterns. |
| Clopening warning hours | Fatigue | Gap below which a warning fires even when back-to-back is allowed |
| Equity weights | Equity | Multipliers for weekend, holiday, night, overnight — tune to match your pay premiums |
| OT threshold weekly | Compliance | Hours/week before overtime is flagged |

---

## Worked Examples

---

### Example A — 24×7 Three-Shift Operation

A contact centre or operations team that must be staffed around the clock, seven days a week.

**Coverage:** 00:00 – 23:59 (full 24 hours), all 7 days

#### Shift Templates

| Name | Start | End | Break | Min HC | Shift type | Days |
|---|---|---|---|---|---|---|
| Morning Shift | 06:00 | 14:00 | 30 min | 5 | normal | Mon–Sun |
| Afternoon Shift | 14:00 | 22:00 | 30 min | 5 | normal | Mon–Sun |
| Night Shift | 22:00 | 06:00 | 30 min | 4 | overnight | Mon–Sun |

**Paid hours per shift:** 7.5h (8h duration − 30 min break)

#### Recommended Config

| Key | Value | Reason |
|---|---|---|
| Coverage hours start | `00:00` | Shifts span midnight |
| Coverage hours end | `23:59` | |
| Min rest hours | `8` | Prevents double-booking across shift boundaries |
| Allow back-to-back shifts | `No — disabled` | Enforce proper rest between rotations |
| Max consecutive nights | `4` | Protect employee welfare |
| Clopening warning hours | `10` | Warn if gap < 10h (e.g. night → morning next day) |

#### Headcount sizing

With 20 employees and three shifts (5 / 5 / 4 minimum headcount = 14 slots/day):
- Each employee averages 4–5 shifts/week
- Weekly hours: 4 × 7.5h = 30h (part-time) or 5 × 7.5h = 37.5h (near full-time)
- Night shift clearance skill recommended to gate overnight assignments

#### Rotation notes

Typical rotation: 4 nights → days off → mornings → days off → afternoons. Configure **Max consecutive nights = 4** and let the equity scorer balance overnight burden over the 13-week rolling window.

---

### Example B — 12-Hour Day Shifts, 7 Days a Week

A manufacturing line, hospital ward, or facility that uses 12-hour shifts with no night coverage.

**Coverage:** 06:00 – 18:00, all 7 days

#### Shift Templates

| Name | Start | End | Break | Min HC | Shift type | Days |
|---|---|---|---|---|---|---|
| Day Shift | 06:00 | 18:00 | 60 min | 6 | early-morning | Mon–Sun |

**Paid hours per shift:** 11h (12h duration − 60 min break)

#### Recommended Config

| Key | Value | Reason |
|---|---|---|
| Coverage hours start | `06:00` | |
| Coverage hours end | `18:00` | |
| Min rest hours | `12` | After a 12h shift, ensure at least 12h off |
| Allow back-to-back shifts | `No — disabled` | 12h back-to-back is unsafe |
| Max consecutive days | `4` | Standard practice for 12h shift workers |
| OT threshold weekly | `44` | 4 × 11h = 44h paid; flag anything beyond |
| Clopening warning hours | `14` | Warn if gap between consecutive shifts < 14h |

#### Headcount sizing

With 10 employees on a 6-minimum headcount:
- 6 employees work any given day; 4 are off
- To cover 7 days you need at least ⌈6 × 7 / 4⌉ = 11 employees (accounting for days off)
- Add buffer for PTO and sick leave: 13–14 employees recommended

#### Roster pattern example (10 employees, 3 teams of ~3–4)

```
         Mon  Tue  Wed  Thu  Fri  Sat  Sun
Team A:   W    W    W    W    -    -    -
Team B:   -    -    W    W    W    W    -
Team C:   W    -    -    W    W    W    W
```

Use **Availability** to restrict each team member to their days, then let the scheduler assign within those windows.

---

### Example C — Standard Office Hours, Monday–Friday

A back-office or knowledge-work team with a standard 8 AM–5 PM weekday schedule.

**Coverage:** 08:00 – 17:00, Monday–Friday

#### Shift Templates

| Name | Start | End | Break | Min HC | Shift type | Days |
|---|---|---|---|---|---|---|
| Office Hours | 08:00 | 17:00 | 60 min | 3 | normal | Mon–Fri (0,1,2,3,4) |

**Paid hours per shift:** 8h (9h duration − 60 min lunch break)

#### Recommended Config

| Key | Value | Reason |
|---|---|---|
| Coverage hours start | `08:00` | |
| Coverage hours end | `17:00` | |
| Min rest hours | `15` | After 5 PM finish, protect 7 AM next morning arrival |
| Allow back-to-back shifts | `No — disabled` | No use-case for back-to-back in M–F schedule |
| Max consecutive days | `5` | Standard M–F; employees should not work weekends by default |
| OT threshold weekly | `40` | 5 × 8h = 40h |
| Equity weight weekend | `1.5` | If weekend work ever occurs, it counts more |

#### Availability constraints

Mark all employees as available only Mon–Fri 07:30–17:30. This prevents the scheduler from suggesting weekend assignments.

In **Availability** → Add record per employee:
- Day of week: 0, 1, 2, 3, 4 (Monday through Friday)
- Start time: `07:30`, End time: `17:30`

Saturday (5) and Sunday (6) are left blank — no record = not available.

#### Handling flex / remote days

If some employees work from home on certain days but still need to be on shift:
- Add their availability normally (same times)
- Use shift **notes** or a custom tag in the schedule to indicate remote status
- The scheduler treats all days within availability equally; remote vs. in-office is a people-management decision outside the tool

---

## Common Mistakes to Avoid

| Mistake | Fix |
|---|---|
| Night shift end time set to `06:00` but coverage end is `23:59` | Set **coverage hours start = 00:00** and **end = 23:59** for 24×7 ops |
| Back-to-back enabled but min_rest_hours still at 8 | When enabling back-to-back, also lower **Clopening warning hours** to a value that makes sense for hand-off (e.g. 0 if true hand-off, or 1 if there is a brief overlap) |
| Equity weights all set to 1.0 | Set **overnight = 1.5** and **weekend = 1.5** to reward employees who carry harder rotations |
| Part-time employee receiving full-time shifts | Set their **max_hours_week** correctly (e.g. 24) — the Hours RAG will flag overscheduling in red |
| Forgot to add availability restrictions for new hires | New employees without clearance for overnight should have a Mon–Sun availability of 06:00–22:00 (excludes the 22:00–06:00 Night Shift window) |
