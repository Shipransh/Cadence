"""
Seed data: 24x7 Operations Centre.

Usage:
    python3.9 seed_data.py           # populate (safe to re-run)
    python3.9 seed_data.py --reset   # wipe and start fresh

Seeds:
    - 20 employees across 3 roles (Team Lead, Senior Agent, Agent)
    - 6 skills for a BPO/ops centre
    - 3 shift templates (Morning 06-14, Afternoon 14-22, Night 22-06) all 7 days
    - 20 public holidays (2026)
    - Availability restrictions for select employees
    - 5 PTO requests (3 approved, 2 pending)
    - On-call pool with 5 members
    - 2 weeks of published schedules
    - 1 pending trade, 1 historical approved trade
"""

import os
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(__file__))
os.chdir(os.path.dirname(os.path.abspath(__file__)))

from modules.excel_service import ExcelService
from utils.paths import data_path

RESET = "--reset" in sys.argv

_db_path = data_path()
if RESET and os.path.exists(_db_path):
    os.remove(_db_path)
    print(f"Wiped {_db_path}")

svc = ExcelService(_db_path)
svc.initialize_workbook()

TODAY     = date.today()
THIS_WEEK = TODAY - timedelta(days=TODAY.weekday())
LAST_WEEK = THIS_WEEK - timedelta(weeks=1)
NEXT_WEEK = THIS_WEEK + timedelta(weeks=1)
YEAR      = TODAY.year


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _exists(sheet, id_col, id_val):
    return bool(svc.find_rows(sheet, {id_col: str(id_val)}))


# ── Config ────────────────────────────────────────────────────────────────────
svc.set_config("setup_complete",         "TRUE")
svc.set_config("team_name",              "Operations Centre")
svc.set_config("manager_contact",        "ops-manager@example.com")
svc.set_config("coverage_hours_start",   "00:00")
svc.set_config("coverage_hours_end",     "23:59")
svc.set_config("ot_threshold_weekly",    "48")
svc.set_config("min_rest_hours",         "8")
svc.set_config("max_consecutive_days",   "6")
svc.set_config("equity_weight_weekend",  "1.5")
svc.set_config("equity_weight_holiday",  "2.5")
svc.set_config("equity_weight_overnight","2.0")
svc.set_config("equity_weight_night",    "1.0")
svc.set_config("clopening_warning_hours","9")
svc.set_config("max_consecutive_nights", "4")


# ── 1. Skills ─────────────────────────────────────────────────────────────────
SKILLS = [
    ("SKL-001", "Floor Supervisor Access", "Role Access",    "Authorised to supervise floor operations",   "FALSE"),
    ("SKL-002", "Quality Analyst",          "Certification",  "QA monitoring and call audit certification", "TRUE"),
    ("SKL-003", "Escalation Handler",       "Certification",  "Handles customer escalations (L2+)",         "FALSE"),
    ("SKL-004", "Night Shift Clearance",    "Certification",  "Completed night shift safety induction",     "FALSE"),
    ("SKL-005", "First Aid Level 2",        "Certification",  "First Aid and CPR certified",                "TRUE"),
    ("SKL-006", "Team Lead Authorization",  "Role Access",    "System admin and schedule override access",  "FALSE"),
]

for sid, name, cat, desc, exp in SKILLS:
    if not _exists("skills", "skill_id", sid):
        svc.append_row("skills", {
            "skill_id": sid, "skill_name": name,
            "category": cat, "description": desc, "expires": exp,
        })
print(f"Skills: {len(SKILLS)}")


# ── 2. Employees ──────────────────────────────────────────────────────────────
# 20 employees: 2 Team Leads, 4 Senior Agents, 14 Agents
EMPLOYEES = [
    #  id,     name,                   email,                              role,           type,        max_h, hire,         sen
    ("E001", "Arjun Sharma",          "arjun.sharma@ops.com",           "Team Lead",     "full-time",   48,  "2019-04-01", 5),
    ("E002", "Priya Nair",            "priya.nair@ops.com",             "Team Lead",     "full-time",   48,  "2020-01-15", 4),
    ("E003", "Karthik Rajan",         "karthik.rajan@ops.com",          "Senior Agent",  "full-time",   40,  "2020-08-01", 4),
    ("E004", "Deepika Menon",         "deepika.menon@ops.com",          "Senior Agent",  "full-time",   40,  "2021-03-10", 3),
    ("E005", "Rahul Gupta",           "rahul.gupta@ops.com",            "Senior Agent",  "full-time",   40,  "2021-06-01", 3),
    ("E006", "Sneha Iyer",            "sneha.iyer@ops.com",             "Senior Agent",  "full-time",   40,  "2021-11-01", 3),
    ("E007", "Vijay Kumar",           "vijay.kumar@ops.com",            "Agent",         "full-time",   40,  "2022-02-14", 2),
    ("E008", "Lakshmi Reddy",         "lakshmi.reddy@ops.com",          "Agent",         "full-time",   40,  "2022-04-01", 2),
    ("E009", "Suresh Pillai",         "suresh.pillai@ops.com",          "Agent",         "full-time",   40,  "2022-07-01", 2),
    ("E010", "Ananya Krishnan",       "ananya.krishnan@ops.com",        "Agent",         "full-time",   40,  "2022-09-01", 2),
    ("E011", "Mohan Das",             "mohan.das@ops.com",              "Agent",         "full-time",   40,  "2023-01-01", 2),
    ("E012", "Revathi Balaji",        "revathi.balaji@ops.com",         "Agent",         "full-time",   40,  "2023-03-15", 2),
    ("E013", "Sanjay Patel",          "sanjay.patel@ops.com",           "Agent",         "full-time",   40,  "2023-06-01", 1),
    ("E014", "Nithya Chandran",       "nithya.chandran@ops.com",        "Agent",         "full-time",   40,  "2023-08-01", 1),
    ("E015", "Arun Subramanian",      "arun.subramanian@ops.com",       "Agent",         "full-time",   40,  "2023-10-01", 1),
    ("E016", "Padma Venkatesh",       "padma.venkatesh@ops.com",        "Agent",         "part-time",   24,  "2024-01-15", 1),
    ("E017", "Rohan Joshi",           "rohan.joshi@ops.com",            "Agent",         "full-time",   40,  "2024-04-01", 1),
    ("E018", "Meena Subramaniam",     "meena.subramaniam@ops.com",      "Agent",         "full-time",   40,  "2024-08-01", 1),
    ("E019", "Ravi Shankar",          "ravi.shankar@ops.com",           "Agent",         "full-time",   40,  "2025-01-15", 1),
    ("E020", "Divya Krishnamurthy",   "divya.krishnamurthy@ops.com",    "Agent",         "full-time",   40,  "2025-06-01", 1),
]

# Skills assignments: (employee_id, skill_id, acquired, expiry)
EMP_SKILLS = [
    # Team Leads — full access
    ("E001","SKL-001","2019-04-01",""), ("E001","SKL-003","2019-04-01",""),
    ("E001","SKL-004","2019-04-01",""), ("E001","SKL-005","2020-01-01","2027-01-01"),
    ("E001","SKL-006","2019-04-01",""),
    ("E002","SKL-001","2020-01-15",""), ("E002","SKL-003","2020-01-15",""),
    ("E002","SKL-004","2020-01-15",""), ("E002","SKL-005","2021-01-01","2027-01-01"),
    ("E002","SKL-006","2020-01-15",""),
    # Senior Agents
    ("E003","SKL-002","2021-01-01","2025-01-01"),  # expired — drives skills-gap signal
    ("E003","SKL-003","2021-01-01",""), ("E003","SKL-004","2020-08-01",""),
    ("E003","SKL-005","2021-06-01","2027-06-01"),
    ("E004","SKL-002","2022-01-01","2025-06-01"),  # expiring within 90 days signal
    ("E004","SKL-003","2022-01-01",""), ("E004","SKL-004","2021-03-10",""),
    ("E004","SKL-005","2022-06-01","2026-06-01"),
    ("E005","SKL-002","2022-06-01","2027-06-01"), ("E005","SKL-004","2021-06-01",""),
    ("E006","SKL-002","2023-01-01","2027-01-01"), ("E006","SKL-004","2021-11-01",""),
    ("E006","SKL-005","2022-06-01","2028-06-01"),
    # Agents — night clearance and first aid
    ("E007","SKL-004","2022-02-14",""), ("E007","SKL-005","2023-01-01","2026-01-01"),
    ("E008","SKL-004","2022-04-01",""), ("E008","SKL-005","2023-04-01","2026-04-01"),
    ("E009","SKL-004","2022-07-01",""),
    ("E010","SKL-005","2023-09-01","2026-09-01"),
    ("E011","SKL-004","2023-01-01",""), ("E011","SKL-005","2023-06-01","2026-06-01"),
    ("E012","SKL-004","2023-03-15",""),
    ("E013","SKL-005","2023-12-01","2026-12-01"),
    ("E015","SKL-005","2024-01-01","2027-01-01"),
    ("E017","SKL-005","2024-06-01","2027-06-01"),
    ("E018","SKL-005","2024-10-01","2027-10-01"),
    # Newer agents — basic certs only
    ("E019","SKL-005","2025-03-01","2028-03-01"),
    ("E020","SKL-005","2025-08-01","2028-08-01"),
]

for eid, name, email, role, etype, max_h, hire, sen in EMPLOYEES:
    if not _exists("employees", "id", eid):
        svc.append_row("employees", {
            "id": eid, "name": name, "email": email, "role": role,
            "employment_type": etype, "max_hours_week": str(max_h),
            "min_hours_week": "0", "hire_date": hire,
            "seniority_level": str(sen), "active": "TRUE",
            "ical_stale": "FALSE", "source_row_ref": "",
        })

for eid, sid, acq, exp in EMP_SKILLS:
    if not svc.find_rows("employee_skills", {"employee_id": eid, "skill_id": sid}):
        svc.append_row("employee_skills", {
            "employee_id": eid, "skill_id": sid,
            "acquired_date": acq, "expiry_date": exp,
        })

print(f"Employees: {len(EMPLOYEES)}, Skills assigned: {len(EMP_SKILLS)}")


# ── 3. Shift Templates (24x7) ─────────────────────────────────────────────────
TEMPLATES = [
    # (id,        name,               start,  end,    brk, min_hc, max_hc, req_skills, pref_skills, stype,           days)
    ("SHT-001", "Morning Shift",    "06:00","14:00",  30,   5,      8,  "SKL-001",  "SKL-003",  "early-morning", "0,1,2,3,4,5,6"),
    ("SHT-002", "Afternoon Shift",  "14:00","22:00",  30,   5,      8,  "SKL-001",  "SKL-002",  "normal",        "0,1,2,3,4,5,6"),
    ("SHT-003", "Night Shift",      "22:00","06:00",  30,   4,      6,  "SKL-004",  "SKL-005",  "overnight",     "0,1,2,3,4,5,6"),
]

for tid, name, start, end, brk, min_hc, max_hc, req, pref, stype, days in TEMPLATES:
    if not _exists("shift_templates", "shift_id", tid):
        svc.append_row("shift_templates", {
            "shift_id": tid, "name": name,
            "start_time": start, "end_time": end,
            "break_minutes": str(brk),
            "min_headcount": str(min_hc), "max_headcount": str(max_hc),
            "required_skills": req, "preferred_skills": pref,
            "shift_type": stype, "overlap_minutes": "15",
            "days_of_week": days, "active": "TRUE",
        })

print(f"Shift templates: {len(TEMPLATES)} (24x7 coverage)")


# ── 4. Public Holidays 2026 ───────────────────────────────────────────────────
# coverage_multiplier > 1 = need MORE staff; 0.0 = facility closed
HOLIDAYS = [
    (f"{YEAR}-01-14", "Makar Sankranti / Pongal",  "public", 1.5),
    (f"{YEAR}-01-26", "Republic Day",               "public", 2.0),
    (f"{YEAR}-03-19", "Ugadi (Kannada New Year)",   "public", 2.0),
    (f"{YEAR}-03-25", "Holi",                       "public", 1.5),
    (f"{YEAR}-03-30", "Eid ul-Fitr",                "public", 1.5),
    (f"{YEAR}-04-03", "Good Friday",                "public", 1.5),
    (f"{YEAR}-04-06", "Ram Navami",                 "public", 1.5),
    (f"{YEAR}-04-07", "Mahavir Jayanti",            "public", 1.5),
    (f"{YEAR}-04-14", "Ambedkar Jayanti",           "public", 1.5),
    (f"{YEAR}-05-01", "Karnataka Rajyotsava (May)", "company",1.0),
    (f"{YEAR}-05-12", "Buddha Purnima",             "public", 1.5),
    (f"{YEAR}-06-06", "Eid ul-Adha",                "public", 1.5),
    (f"{YEAR}-08-15", "Independence Day",           "public", 2.0),
    (f"{YEAR}-08-22", "Janmashtami",                "public", 1.5),
    (f"{YEAR}-09-17", "Ganesh Chaturthi",           "public", 2.0),
    (f"{YEAR}-10-02", "Gandhi Jayanti",             "public", 2.0),
    (f"{YEAR}-10-21", "Diwali (Lakshmi Puja)",      "public", 2.5),
    (f"{YEAR}-10-22", "Diwali (Padwa)",             "public", 2.0),
    (f"{YEAR}-11-01", "Karnataka Rajyotsava",       "public", 2.0),
    (f"{YEAR}-12-25", "Christmas Day",              "public", 1.5),
]

for h_date, h_name, h_type, mult in HOLIDAYS:
    if not svc.find_rows("holidays", {"date": h_date}):
        svc.append_row("holidays", {
            "date": h_date, "name": h_name,
            "type": h_type, "coverage_multiplier": str(mult), "notes": "",
        })

print(f"Holidays: {len(HOLIDAYS)}")


# ── 5. Availability restrictions ──────────────────────────────────────────────
# E016 (Padma, part-time) — Mon–Fri only, day hours
for dow in range(5):
    if not svc.find_rows("availability", {"employee_id": "E016", "day_of_week": str(dow)}):
        svc.append_row("availability", {
            "employee_id": "E016", "day_of_week": str(dow),
            "start_time": "07:00", "end_time": "19:00",
            "type": "regular", "effective_from": f"{YEAR}-01-01", "effective_to": "",
        })

# E017, E018, E019, E020 (newer/fresh hires) — no night shifts (06:00–22:00 only)
for eid in ("E017", "E018", "E019", "E020"):
    for dow in range(7):
        if not svc.find_rows("availability", {"employee_id": eid, "day_of_week": str(dow)}):
            svc.append_row("availability", {
                "employee_id": eid, "day_of_week": str(dow),
                "start_time": "06:00", "end_time": "22:00",
                "type": "regular", "effective_from": f"{YEAR}-01-01", "effective_to": "",
            })

print("Availability: restrictions set for 5 employees")


# ── 6. PTO Requests ───────────────────────────────────────────────────────────
PTO_DATA = [
    ("E005", (THIS_WEEK + timedelta(days=7)).isoformat(),
             (THIS_WEEK + timedelta(days=9)).isoformat(),  "approved", "Diwali leave",            -14),
    ("E009", (THIS_WEEK + timedelta(days=1)).isoformat(),
             (THIS_WEEK + timedelta(days=1)).isoformat(),  "approved", "Medical appointment",       -3),
    ("E012", (THIS_WEEK - timedelta(days=3)).isoformat(),
             (THIS_WEEK - timedelta(days=1)).isoformat(),  "approved", "Personal days",             -8),
    ("E014", (THIS_WEEK + timedelta(days=14)).isoformat(),
             (THIS_WEEK + timedelta(days=16)).isoformat(), "pending",  "Pongal family visit",       -2),
    ("E017", (THIS_WEEK + timedelta(days=5)).isoformat(),
             (THIS_WEEK + timedelta(days=5)).isoformat(),  "pending",  "College reunion",           -1),
]

for eid, start, end, status, notes, offset in PTO_DATA:
    if not svc.find_rows("pto_requests", {"employee_id": eid, "start_date": start}):
        submitted  = datetime.utcnow() + timedelta(days=offset)
        reviewed_at = submitted + timedelta(days=1) if status != "pending" else None
        svc.append_row("pto_requests", {
            "employee_id": eid, "start_date": start, "end_date": end,
            "status": status, "notes": notes,
            "submitted_at": submitted.isoformat(timespec="seconds"),
            "reviewed_by":  "Manager" if status != "pending" else "",
            "reviewed_at":  reviewed_at.isoformat(timespec="seconds") if reviewed_at else "",
        })

print(f"PTO: {len(PTO_DATA)} requests")


# ── 7. On-Call Pool ───────────────────────────────────────────────────────────
ONCALL_POOL = [
    ("E001", 0, 10, (THIS_WEEK - timedelta(weeks=2)).isoformat()),
    ("E002", 1,  8, (THIS_WEEK - timedelta(weeks=4)).isoformat()),
    ("E003", 2,  6, (THIS_WEEK - timedelta(weeks=3)).isoformat()),
    ("E004", 3,  7, (THIS_WEEK - timedelta(weeks=1)).isoformat()),
    ("E006", 4,  5, (THIS_WEEK - timedelta(weeks=5)).isoformat()),
]

for eid, pos, served, last in ONCALL_POOL:
    if not _exists("oncall_pool", "employee_id", eid):
        svc.append_row("oncall_pool", {
            "employee_id": eid, "queue_position": str(pos),
            "weeks_served": str(served), "last_served_week": last,
        })

for ws, primary, secondary in [
    (LAST_WEEK, "E004", "E006"),
    (THIS_WEEK, "E001", "E003"),
    (NEXT_WEEK, "E002", "E004"),
]:
    if not svc.find_rows("oncall_schedule", {"week_start": ws.isoformat()}):
        svc.append_row("oncall_schedule", {
            "week_start": ws.isoformat(), "primary_id": primary,
            "secondary_id": secondary, "notes": "",
        })

print(f"On-call pool: {len(ONCALL_POOL)} members")


# ── 8. Published Schedules ────────────────────────────────────────────────────
def _publish_week(week_start: date, rows: list):
    now = datetime.utcnow().isoformat(timespec="seconds")
    log_id = svc.begin_transaction(
        action="schedule_published", entity_type="schedule",
        entity_id=week_start.isoformat(),
        old_value={}, new_value={"week_start": week_start.isoformat(), "count": len(rows)},
        user="Seed Script",
    )
    ids = []
    for row in rows:
        row.update({"status": "published", "week_start": week_start.isoformat(),
                    "created_at": now, "modified_at": now})
        ids.append(svc.append_row("schedules", row))
    svc.complete_transaction(log_id)
    return ids


def build_week(week_start: date) -> list:
    """24x7 schedule: 3 shifts × 7 days, using 20-employee roster."""
    rows = []

    # Morning (SHT-001): 5 per day — requires SKL-001 (Floor Supervisor)
    # Team Leads cover morning Mon–Fri; Senior Agents + experienced Agents on weekends
    morning_team = {
        0: ["E001", "E003", "E007", "E013", "E019"],   # Mon
        1: ["E002", "E004", "E008", "E014", "E020"],   # Tue
        2: ["E001", "E005", "E009", "E015", "E019"],   # Wed
        3: ["E002", "E003", "E010", "E016", "E020"],   # Thu
        4: ["E001", "E006", "E011", "E017", "E019"],   # Fri
        5: ["E002", "E004", "E007", "E013", "E020"],   # Sat
        6: ["E001", "E005", "E008", "E014", "E019"],   # Sun
    }
    for offset, team in morning_team.items():
        d = (week_start + timedelta(days=offset)).isoformat()
        is_weekend = offset >= 5
        for eid in team:
            rows.append({
                "employee_id": eid, "shift_id": "SHT-001", "date": d,
                "override_start": "", "override_end": "",
                "shift_type_tags": "weekend" if is_weekend else "",
            })

    # Afternoon (SHT-002): 5 per day — requires SKL-001
    afternoon_team = {
        0: ["E004", "E008", "E012", "E018", "E020"],
        1: ["E003", "E009", "E013", "E017", "E019"],
        2: ["E006", "E010", "E014", "E018", "E020"],
        3: ["E005", "E011", "E015", "E017", "E019"],
        4: ["E004", "E012", "E016", "E018", "E020"],
        5: ["E003", "E009", "E011", "E015", "E019"],
        6: ["E006", "E010", "E012", "E016", "E020"],
    }
    for offset, team in afternoon_team.items():
        d = (week_start + timedelta(days=offset)).isoformat()
        is_weekend = offset >= 5
        for eid in team:
            rows.append({
                "employee_id": eid, "shift_id": "SHT-002", "date": d,
                "override_start": "", "override_end": "",
                "shift_type_tags": "weekend" if is_weekend else "",
            })

    # Night (SHT-003): 4 per day — requires SKL-004 Night Shift Clearance
    night_team = {
        0: ["E003", "E007", "E011", "E012"],
        1: ["E005", "E008", "E011", "E012"],
        2: ["E004", "E007", "E011", "E009"],
        3: ["E006", "E008", "E012", "E003"],
        4: ["E003", "E009", "E011", "E007"],
        5: ["E005", "E007", "E009", "E008"],
        6: ["E006", "E008", "E012", "E011"],
    }
    for offset, team in night_team.items():
        d = (week_start + timedelta(days=offset)).isoformat()
        is_weekend = offset >= 5
        for eid in team:
            rows.append({
                "employee_id": eid, "shift_id": "SHT-003", "date": d,
                "override_start": "", "override_end": "",
                "shift_type_tags": "weekend" if is_weekend else "",
            })

    return rows


for ws in (LAST_WEEK, THIS_WEEK):
    existing = svc.find_rows("schedules", {"week_start": ws.isoformat(), "status": "published"})
    if not existing:
        rows = build_week(ws)
        _publish_week(ws, rows)
        print(f"Published: week of {ws} ({len(rows)} shifts)")
    else:
        print(f"Schedule exists for {ws}, skipping")

from modules.equity_tracker import update_ledger_for_week
for ws in (LAST_WEEK, THIS_WEEK):
    update_ledger_for_week(ws, svc)
print("Equity ledger updated")


# ── 9. Pending trade request ──────────────────────────────────────────────────
this_monday = THIS_WEEK.isoformat()
req_sch = svc.find_rows("schedules", {"employee_id": "E003", "shift_id": "SHT-001",
                                       "date": this_monday, "status": "published"})
tgt_sch = svc.find_rows("schedules", {"employee_id": "E004", "shift_id": "SHT-002",
                                       "date": this_monday, "status": "published"})
if (req_sch and tgt_sch
        and not svc.find_rows("trade_requests", {"status": "pending_acceptance"})):
    svc.append_row("trade_requests", {
        "requester_schedule_id": req_sch[0]["schedule_id"],
        "target_schedule_id":    tgt_sch[0]["schedule_id"],
        "status":                "pending_acceptance",
        "submitted_at":          (datetime.utcnow() - timedelta(hours=4)).isoformat(timespec="seconds"),
        "peer_responded_at":     "", "resolved_at":       "",
        "notes":                 "Swap morning/afternoon this Monday?",
        "manager_notes":         "",
    })
    print("Trade: E003 Morning ↔ E004 Afternoon (pending)")


# ── Summary ───────────────────────────────────────────────────────────────────
print("\n=== Seed complete — Operations Centre ===")
print(f"  Employees : {len(svc.read_sheet('employees'))}")
print(f"  Skills    : {len(svc.read_sheet('skills'))}")
print(f"  Templates : {len([t for t in svc.read_sheet('shift_templates') if t.get('active')=='TRUE'])} (24x7)")
print(f"  Holidays  : {len(svc.read_sheet('holidays'))} (2026)")
print(f"  Schedules : {len(svc.read_sheet('schedules'))} rows")
print(f"  Trades    : {len(svc.read_sheet('trade_requests'))}")
print(f"  PTO       : {len(svc.read_sheet('pto_requests'))}")
print(f"  On-call   : {len(svc.read_sheet('oncall_pool'))} in pool")
print(f"  Equity    : {len(svc.read_sheet('equity_ledger'))} ledger entries")
print(f"\nOpen http://localhost:5001 — manager pw: manager123")
