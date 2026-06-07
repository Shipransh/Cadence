# CLAUDE.md

This file provides guidance to Claude Code when working with code in this repository.

## Project Overview

Flask-based team shift scheduling app. Multi-role: public Team Dashboard, Employee Portal, Manager View, Business Planner View.
Single-instance per user — each person runs their own `ShiftScheduler.exe` locally.
Excel workbook (`../data/scheduler.xlsx`, sibling of the app folder) is the sole datastore — no SQL, no external services.

**Run (dev):** `python3.9 run.py` → opens `http://localhost:5001`
(Port 5001 — macOS AirPlay Receiver occupies port 5000)

**Stack:** Python 3.9, Flask 3.1, openpyxl 3.x, pandas 2.x, python-pptx 1.x, icalendar 5.x, Flask-CORS 4.x, FullCalendar.js 6 (CDN), Bootstrap 5 (CDN)

**Install deps:** `python3.9 -m pip install -r requirements.txt`

**Seed demo data:** `python3.9 seed_data.py` (safe re-run) or `python3.9 seed_data.py --reset` (wipe + re-seed)

---

## Four-View Architecture

| URL | View | Role | Login |
|-----|------|------|-------|
| `/` | Team Dashboard | Public | None |
| `/portal` | Employee Portal | Employees | None (name picker) |
| `/manager` | Manager Dashboard | Manager | `manager123` (default) |
| `/planning` | Business Planning | Planner / Manager | `planner123` / `manager123` |

Setup gate: every request (except `/`, `/setup`, `/static`, `/portal`, `/login`, `/logout`) checks `setup_complete=TRUE` config; redirects to wizard if not set.

### Auth roles

| Role | Default password | Access |
|------|-----------------|--------|
| manager | `manager123` | All manager routes + planning |
| planner | `planner123` | `/planning` only |
| admin | `admin123` | `/admin` (change passwords only) |

Passwords stored as werkzeug pbkdf2 hashes in the `config` sheet. Change via `/admin`. Default plain-text passwords are set on first app start by `ensure_default_passwords()` in `modules/auth.py`.

---

## Box Drive Folder Layout

```
Team_Folder\
├── ShiftScheduler\       <- exe folder (or source)
│   ├── ShiftScheduler.exe
│   ├── app.py, run.py, ...
│   ├── modules/, routes/, templates/, utils/
│   └── build.spec, build.bat
├── data\
│   └── scheduler.xlsx    <- all app data (Box syncs)
└── exports\              <- generated PPTX + iCal files
```

All paths resolved via `utils/paths.py`:
- `data_path()` -> `../data/scheduler.xlsx`
- `exports_path()` -> `../exports/`
- `get_app_dir()` — returns exe dir when frozen, script dir otherwise

---

## Data Freshness

`ExcelService._load()` always reads from disk (no in-memory cache). `_save()` writes to disk and clears `self._wb`. This ensures Box Drive syncs are picked up between requests. Users are expected to update one at a time.

---

## Implementation Status

- **Phase 1** ✅ Foundation: `excel_service.py`, `recovery.py`, setup wizard, employee CRUD, skills, shift templates, holidays, availability, config
- **Phase 2** ✅ Scheduler: `constraint_checker.py`, `fatigue_scorer.py`, `equity_tracker.py`, `scheduler.py`, `pptx_exporter.py`, generate/preview/publish
- **Phase 3** ✅ Calendar/Trading/On-Call: FullCalendar drag-drop, `trade_manager.py`, `oncall_manager.py`, `ical_exporter.py`, employee portal
- **Phase 4** ✅ Analytics: equity/fatigue/health reports, what-if simulator, employee health card on detail page
- **Phase 5** ✅ Polish: trade history CSV export, stale iCal surfacing, `expire_stale_trades` on startup
- **Phase 6** ✅ Redesign: three-view layout, team dashboard, backup system, on-call overhaul, PPTX daily/monthly, Windows exe packaging, in-app help
- **Phase 7** ✅ UX polish: team dashboard → clean per-employee calendar grid, employee portal → FullCalendar month/week view, manager dashboard → simplified with hours RAG, schedule page → hours RAG bar, shift templates → live paid-hours calculator, PPTX weekly deck → calendar-grid slide (Slide 3)
- **Phase 8** ✅ Business Planning: `modules/planner.py`, `routes/planning_routes.py`, `templates/planning.html`; seed data with 20 employees + public holidays
- **Phase 9** ✅ Auth + Config polish: role-based login (`auth_routes.py`, `modules/auth.py`), `allow_back_to_back_shifts` config toggle, boolean config fields rendered as Yes/No selects

---

## Architecture

```
run.py              -> starts Flask (dev) or exe entry point
app.py              -> factory, registers all blueprints, auth gate, context processor
utils/paths.py      -> get_app_dir(), data_path(), exports_path()
modules/            -> all business logic (no Flask imports)
routes/             -> thin route handlers, call into modules
templates/          -> Jinja2 HTML
  base.html         -> manager sidebar layout (all manager templates extend this)
  base_public.html  -> minimal nav header (team dashboard + portal extend this)
build.spec          -> PyInstaller spec (folder bundle, no console)
build.bat           -> one-command Windows build
first_time_setup.md -> end-user setup guide with 3 worked examples
```

**All Excel I/O must go through `excel_service.py`.** No module may open the workbook directly.

---

## Crash-Safe Writes

Every multi-step write (trade approval, schedule publish) **must** use `begin_transaction` / `complete_transaction`:

```python
log_id = svc.begin_transaction(action="trade_approved", entity_type="trade",
    entity_id=trade_id, old_value={...}, new_value={...}, user="Manager")
# ... all data mutations ...
svc.complete_transaction(log_id)
```

`recovery.py` replays any `applying` rows on startup.

---

## Employee IDs Are Opaque Strings

Never generate, parse, format, or inspect employee IDs. Store and pass verbatim.

---

## First-Run Gate

Every request checks `svc.get_config("setup_complete")`. If not `"TRUE"`, redirect to `/setup`. Exempt paths: `/`, `/setup`, `/static`, `/portal`, `/login`, `/logout`.

---

## Config Over Hardcoding

All thresholds live in the `config` sheet. Never hardcode values listed in `CONFIG_DEFAULTS`.

Boolean config keys (value is `"TRUE"` or `"FALSE"`) render as Yes/No `<select>` dropdowns in `config.html`. All other editable keys render as `<input>`. Keys ending in `_hours`, `_days`, `_weeks`, `_minutes`, `_threshold` render as `type="number"`.

---

## Validate-All-Before-Write on Imports

Parse and validate every row, show full summary, write only after confirmation.

---

## Module Responsibilities

| Module | Responsibility |
|--------|---------------|
| `excel_service.py` | All CRUD, `begin_transaction`, `complete_transaction`, workbook init (16 sheets), `CONFIG_DEFAULTS` |
| `auth.py` | Role verification, password hashing, `ensure_default_passwords()`, session helpers |
| `scheduler.py` | Greedy generation — returns schedule + health report, **never writes** |
| `constraint_checker.py` | Hard-stop validation for assignments and trades |
| `equity_tracker.py` | Weighted shift burden scoring; ledger read/write |
| `fatigue_scorer.py` | MIN_REST, CLOPENING, CONSECUTIVE_DAYS, CONSECUTIVE_NIGHTS, NIGHT_TO_DAY, BACK_TO_BACK checks. `allow_back_to_back_shifts=TRUE` downgrades MIN_REST from hard error to warning. |
| `hours_tracker.py` | `week_hours_rag(week_start, svc)` — scheduled hours vs `max_hours_week` per employee; RAG: ±5%=green, ±10%=yellow, beyond=red |
| `trade_manager.py` | 6-step crash-safe trade approval; 3-stage workflow; `expire_stale_trades` |
| `oncall_manager.py` | Queue cycling; availability; 4-week projection (8 on expand); add/remove pool members |
| `pptx_exporter.py` | Daily deck, weekly deck (9 slides incl. calendar grid + appendix), monthly bundle; `_add_appendix_slide()` |
| `ical_exporter.py` | Per-person .ics; clears `ical_stale` after export |
| `recovery.py` | Startup scan for `applying` audit rows; replays or completes them |
| `planner.py` | Business planning: `headcount_plan`, `coverage_analysis`, `skills_gap`, `holiday_impact`, `generate_recommendations` — all read-only, never write |

---

## Routes Summary

| Blueprint | File | Key URLs |
|-----------|------|---------|
| auth | `auth_routes.py` | `/login` (GET/POST), `/logout`, `/admin` (password change) |
| team | `team_routes.py` | `/` — public team dashboard (per-employee calendar grid + day-summary strip) |
| backup | `backup_routes.py` | `/manager/backups`, `/backups/volunteer`, `/backups/<id>/assign`, `/backups/<id>/decline`, `/backups/assign-direct` |
| help | `help_routes.py` | `/help` |
| setup | `setup_routes.py` | `/setup`, `/setup/validate`, `/setup/preview`, `/setup/confirm` |
| schedule | `schedule_routes.py` | `/schedule`, `/schedule/generate`, `/schedule/preview`, `/schedule/publish` |
| api | `api_routes.py` | `/api/schedule/events`, `/api/schedule/move`, `/api/whatif`, `/api/trades/pending`, `/api/employee/events` (FullCalendar feed for portal) |
| trades | `trade_routes.py` | `/trades`, `/trades/<id>/approve`, `/trades/<id>/reject` |
| oncall | `oncall_routes.py` | `/oncall`, `/oncall/add`, `/oncall/remove`, `/oncall/generate`, `/oncall/availability`, `/oncall/reorder` |
| export | `export_routes.py` | `/export`, `/export/pptx`, `/export/pptx/daily`, `/export/pptx/monthly`, `/export/ical/<id>`, `/export/ical/bulk`, `/export/trades/csv` |
| reports | `report_routes.py` | `/reports/equity`, `/reports/fatigue`, `/reports/health` |
| portal | `portal_routes.py` | `/portal`, `/portal/pto`, `/portal/oncall`, `/portal/trades/initiate` |
| employees | `employee_routes.py` | `/employees`, `/employees/<id>`, `/employees/import` |
| pto | `pto_routes.py` | `/pto`, `/pto/<id>/approve`, `/pto/<id>/deny`, `/pto/<id>/delete`, `/pto/import` |
| dashboard | `dashboard_routes.py` | `/manager` |
| availability | `availability_routes.py` | `/availability` |
| config | `config_routes.py` | `/config` |
| skills | `skill_routes.py` | `/skills` |
| shifts | `shift_template_routes.py` | `/shift-templates` |
| holidays | `holiday_routes.py` | `/holidays` |
| planning | `planning_routes.py` | `/planning` (manager + planner + admin), `/planning/api/headcount` (AJAX JSON) |

---

## Excel Schema (16 sheets)

`employees`, `skills`, `employee_skills`, `shift_templates`, `availability`, `pto_requests`, `schedules`, `trade_requests`, `shift_backups`, `oncall_pool`, `oncall_schedule`, `oncall_availability`, `holidays`, `equity_ledger`, `config`, `audit_log`

### shift_backups
`backup_id` (auto BKP-), `schedule_id`, `employee_id`, `status` (volunteered/assigned/declined), `volunteered_at`, `assigned_at`, `assigned_by`, `notes`

### schedules
Extra column: `shift_type_tags` (comma-separated weekend/holiday tags). Set by `equity_tracker.update_ledger_for_week()` at publish.

### config — key categories

| Category | Key examples |
|---|---|
| scheduling | `team_name`, `coverage_hours_start/end`, `min_overlap_minutes`, `manager_contact` |
| compliance | `min_rest_hours`, `max_consecutive_days`, `ot_threshold_weekly` |
| equity | `equity_weight_weekend/holiday/night/overnight/early_morning`, `equity_rolling_weeks` |
| fatigue | `clopening_warning_hours`, `max_consecutive_nights`, **`allow_back_to_back_shifts`** |
| auth | `password_manager`, `password_planner`, `password_admin` (pbkdf2 hashes, hidden in UI) |

---

## Context Processor

`app.py` injects into every template:
- `team_name` — from config
- `current_path` — for active nav link highlighting
- `pending_trades` — count of `pending_approval` trades (badge in sidebar)
- `pending_backups` — count of `volunteered` backups (badge in sidebar)
- `current_role` — `session.get("role", "")` — used by templates to show/hide role-specific UI

---

## Auth Gate (`app.py`)

```
PUBLIC_PREFIXES   = ("/", "/portal", "/setup", "/static", "/login", "/logout", ...)
PLANNER_PREFIXES  = ("/planning",)
MANAGER_PREFIXES  = ("/manager", "/schedule", "/trades", "/oncall", "/export",
                     "/employees", "/skills", "/availability", "/pto", "/holidays",
                     "/shift-templates", "/reports", "/config", "/backups", "/help", ...)
ADMIN_PREFIXES    = ("/admin",)
```

Role hierarchy: `admin` > `manager` > `planner`. Managers can access planner routes. Admins can access all.

---

## Back-to-Back Shift Config

`allow_back_to_back_shifts` (fatigue category, default `FALSE`):

- **FALSE** — `MIN_REST` violation is a **hard error** in both `is_safe_to_assign()` and `score_employee_week()`. Scheduler will not assign; drag-drop is blocked.
- **TRUE** — `MIN_REST` is downgraded to a `BACK_TO_BACK` **warning**. Consecutive shifts with no rest gap are allowed and flagged in the health report but do not block scheduling. Use for 24×7 hand-off patterns where shift A ends exactly when shift B begins.

`CLOPENING` warning (gap < `clopening_warning_hours`) fires regardless of this setting — it is always a warning, never a hard error.

---

## On-Call Changes

- Queue reorder uses `POST /oncall/reorder` with `employee_id` + `direction` (up/down)
- Manager can toggle per-employee per-week availability directly from the oncall page
- Default projection is 4 weeks; 8-week expand via JS toggle

---

## Backup System Lifecycle

`volunteered` (employee raises hand via portal) → `assigned` (manager confirms) or `declined` (manager rejects)

Manager can also create `assigned` directly via `/backups/assign-direct`.

---

## PPTX Formats

| Function | Output file | Slides |
|----------|------------|--------|
| `generate_daily_deck(date, svc)` | `daily_YYYY-MM-DD.pptx` | Title, roster (employees + backups), appendix |
| `generate_weekly_deck(week_start, svc)` | `schedule_YYYY-MM-DD.pptx` | (1) Title, (2) Team grid, **(3) Calendar grid — time-scaled 06:00–22:00**, (4) Individual schedules, (5) PTO/on-call, (6) Health alerts, (7) Next-week preview, (8) Coverage heatmap, (9) Appendix |
| `generate_monthly_bundle(year, month, svc)` | `monthly_YYYY-MM.pptx` | Title, summary stats, per-employee stats (4/slide), weekly grids, appendix |
| `_add_appendix_slide(prs)` | — | 13 term definitions |

---

## Windows Exe Packaging

- `build.spec` — PyInstaller folder bundle, `console=False`, bundles templates/static/modules/routes/utils
- `build.bat` — one-command build: `pyinstaller build.spec`
- `run.py` — detects `sys.frozen`, sets cwd to exe dir, starts Flask on daemon thread, opens browser at 1.5s
- Output: `dist/ShiftScheduler/ShiftScheduler.exe`

---

## Design Decisions

| Decision | Rule |
|---|---|
| Equity score when `team_avg == 0` | Return `1.0` (neutral) |
| Skill expiry comparison | Use shift date; expiry is exclusive |
| Fatigue rule severities | `MIN_REST` is hard error by default; downgraded to warning when `allow_back_to_back_shifts=TRUE`. All other fatigue rules are warnings. |
| PTO vs availability | PTO checked first — hard-blocks regardless of availability window |
| Slot difficulty sort | `required_skills` count; tie-broken by `min_headcount` desc |
| Equity rolling window < 13 weeks | Calculate over available weeks only, no padding |
| `ical_stale` triggers | Set `TRUE` on: schedule publish, trade approval, PTO approval/denial |
| Shift template deletion | Soft-delete: `active=FALSE` |
| On-call reorder | `up`/`down` buttons; `reorder()` swaps adjacent positions |
| Backup overlap check | Volunteer blocked if candidate shift overlaps employee's own shift that day |
| PTO delete | Only allowed for non-pending entries |
| `manager_contact` config | Shown in iCal event descriptions |
| Boolean config rendering | Config keys with value `"TRUE"` or `"FALSE"` render as `<select>` Yes/No dropdowns in `config.html` |

---

## Hours RAG

`modules/hours_tracker.py` — `week_hours_rag(week_start, svc)`:
- Paid hours per employee = shift duration − break_minutes, summed over the week
- Compared to `employees.max_hours_week`
- **GREEN** = within ±5% of target (95–105%)
- **YELLOW** = within ±10% (90–95% or 105–110%)
- **RED** = beyond ±10%
- Used on manager dashboard (coloured dot table) and schedule page (inline bar above FullCalendar)

---

## Team Dashboard Calendar Grid

`routes/team_routes.py` renders two data structures:
- `cal_rows` — list of `{name, cells[]}` where each cell has `{is_today, on_pto, shifts[]}` — drives the per-employee sticky-column calendar table
- `day_summaries` — list of `{label, weekday, is_today, shifts[{label,count,color}]}` — drives the day-summary badge strip above the grid

`templates/team_dashboard.html` uses custom CSS (`.cal-table`, `.shift-pill`, `.summary-strip`) — no Bootstrap table classes. No tabs; single unified view.

---

## Employee Portal FullCalendar

`/api/employee/events?employee_id=<id>` returns FullCalendar-compatible JSON for one employee's shifts + approved PTO. Portal template loads FullCalendar 6 CDN and renders month/week toggle calendar above the action cards.

---

## Shift Template Break Calculator

`updateHours(input)` JS function in `shift_templates.html` reacts to changes in start_time, end_time, or break_minutes and shows live "X.X paid hrs" in a readonly display field. Paid hours = (duration − break_minutes) / 60, handles overnight shifts.

---

## Business Planning

`modules/planner.py` — five pure read-only functions (never write to Excel):

| Function | Returns |
|---|---|
| `headcount_plan(svc, attrition_pct, pto_pct, coverage_ratio, work_days_per_week)` | Per-shift FTE recommendation, total recommended vs current, gap/surplus |
| `coverage_analysis(svc, weeks_ahead)` | Day × shift grid for upcoming N weeks; actual vs min_headcount per cell |
| `skills_gap(svc)` | Per-skill: valid cert count, daily demand, 90-day expiry alerts, risk level |
| `holiday_impact(svc, months_ahead)` | Upcoming holidays with coverage multiplier, scheduled count, gap, risk |
| `generate_recommendations(svc, plan, skills, holidays)` | Prioritised action list (critical → high → medium) |

`routes/planning_routes.py`:
- `GET /planning` — renders `planning.html` with all five datasets; query-string params feed the headcount sliders
- `GET /planning/api/headcount` — JSON-only for AJAX live updates from the slider panel (no page reload)

`templates/planning.html` — 5-tab layout with tab switching via vanilla JS, live slider panel with AJAX debounce (600 ms).

**Headcount formula:**
```
absence_multiplier = 1 / (1 − attrition_pct/100 − pto_pct/100)
effective_daily    = min_headcount × (coverage_ratio/100) × absence_multiplier
emps_needed        = ceil(effective_daily × days_in_schedule / work_days_per_week)
```

**Seed data:** 20 employees E001–E020 in a 24×7 operations pattern; shift min-headcount 5/5/4 (Morning/Afternoon/Night); 20 public holidays with coverage multipliers 1.5–2.5×.
Run `python3.9 seed_data.py --reset` to wipe and re-seed.
