"""
Business planning calculations: headcount optimisation, coverage analysis,
skills-gap detection, and holiday-impact forecasting.
"""

import math
from datetime import date, timedelta


# ── helpers ───────────────────────────────────────────────────────────────────

def _to_h(t):
    try:
        h, m = t.split(":")
        return int(h) + int(m) / 60
    except Exception:
        return 0.0


def _shift_duration_h(tmpl):
    s   = _to_h(tmpl.get("start_time", "08:00"))
    e   = _to_h(tmpl.get("end_time",   "16:00"))
    brk = int(tmpl.get("break_minutes", 0) or 0) / 60
    dur = (e - s) if e >= s else (24 + e - s)
    return max(0.0, dur - brk)


def _parse_days(days_str):
    try:
        return [int(d.strip()) for d in days_str.split(",") if d.strip()]
    except Exception:
        return list(range(7))


def _emp_skill_set(emp_id, svc, as_of=None):
    check_date = as_of or date.today()
    result = set()
    for es in svc.find_rows("employee_skills", {"employee_id": emp_id}):
        exp = es.get("expiry_date", "")
        if exp:
            try:
                if date.fromisoformat(exp) < check_date:
                    continue
            except Exception:
                pass
        result.add(es["skill_id"])
    return result


def _required_skills(tmpl):
    s = tmpl.get("required_skills", "") or ""
    return [x.strip() for x in s.split(",") if x.strip()]


# ── 1. Headcount planner ──────────────────────────────────────────────────────

def headcount_plan(svc, attrition_pct=15.0, pto_pct=10.0,
                   coverage_ratio=100.0, work_days_per_week=5.0):
    """
    Return recommended headcount per shift and overall.

    For a 24x7 operation each shift must be covered every single day.
    effective_coverage_daily = ceil(min_hc × cov_ratio × absence_multiplier)
    absence_multiplier        = 1 / (1 – absent_fraction)
    employees_per_shift       = ceil(effective_daily × days_in_schedule / work_days_per_employee)
    """
    templates   = [t for t in svc.read_sheet("shift_templates") if t.get("active") == "TRUE"]
    active_emps = [e for e in svc.read_sheet("employees")       if e.get("active") == "TRUE"]
    ot_limit    = float(svc.get_config("ot_threshold_weekly", "40") or 40)

    absence_rate = min(0.99, (attrition_pct + pto_pct) / 100)
    abs_mult     = 1.0 / max(0.01, 1.0 - absence_rate)
    cov_factor   = coverage_ratio / 100.0
    work_days    = max(1.0, work_days_per_week)

    template_rows = []
    for tmpl in templates:
        min_hc     = int(tmpl.get("min_headcount", 1) or 1)
        max_hc     = int(tmpl.get("max_headcount", min_hc) or min_hc)
        days       = _parse_days(tmpl.get("days_of_week", "0,1,2,3,4,5,6") or "0,1,2,3,4,5,6")
        n_days     = len(days)
        dur_h      = _shift_duration_h(tmpl)
        shift_type = tmpl.get("shift_type", "normal")

        effective_daily = min_hc * cov_factor * abs_mult
        emps_needed     = math.ceil(effective_daily * n_days / work_days)

        weekly_hours_demand = effective_daily * n_days * dur_h
        fte_needed          = round(weekly_hours_demand / ot_limit, 1) if ot_limit else 0

        req_skills = _required_skills(tmpl)
        qualified  = sum(
            1 for e in active_emps
            if all(sk in _emp_skill_set(e["id"], svc) for sk in req_skills)
        )

        if qualified < math.ceil(effective_daily):
            risk = "critical"
        elif qualified < emps_needed:
            risk = "high"
        elif qualified < emps_needed * 1.5:
            risk = "medium"
        else:
            risk = "low"

        template_rows.append({
            "shift_id":          tmpl["shift_id"],
            "name":              tmpl.get("name", tmpl["shift_id"]),
            "shift_type":        shift_type,
            "min_headcount":     min_hc,
            "max_headcount":     max_hc,
            "days_per_week":     n_days,
            "effective_daily":   round(effective_daily, 1),
            "emps_needed":       emps_needed,
            "fte_needed":        fte_needed,
            "qualified_current": qualified,
            "coverage_gap":      max(0, emps_needed - qualified),
            "hours_per_shift":   round(dur_h, 1),
            "risk":              risk,
            "required_skills":   req_skills,
        })

    total_recommended = sum(r["emps_needed"] for r in template_rows)
    current_hc = len(active_emps)
    versatile  = sum(1 for e in active_emps if len(_emp_skill_set(e["id"], svc)) >= 3)
    deduction  = math.floor(versatile * 0.15)
    adjusted   = max(total_recommended - deduction, current_hc)

    return {
        "templates":          template_rows,
        "total_recommended":  total_recommended,
        "adjusted_total":     adjusted,
        "current_headcount":  current_hc,
        "gap":                max(0, total_recommended - current_hc),
        "surplus":            max(0, current_hc - total_recommended),
        "versatile_staff":    versatile,
        "absence_multiplier": round(abs_mult, 2),
        "attrition_pct":      attrition_pct,
        "pto_pct":            pto_pct,
        "coverage_ratio":     coverage_ratio,
        "work_days_per_week": work_days,
    }


# ── 2. Coverage analysis ──────────────────────────────────────────────────────

def coverage_analysis(svc, weeks_ahead=4):
    """
    For each shift template × day across upcoming weeks, compare scheduled
    headcount to min_headcount.  Returns per-week rows for a grid display.
    """
    today      = date.today()
    week_start = today - timedelta(days=today.weekday())
    templates  = {
        t["shift_id"]: t
        for t in svc.read_sheet("shift_templates") if t.get("active") == "TRUE"
    }
    schedules = svc.read_sheet("schedules")

    weeks = []
    for wi in range(weeks_ahead):
        ws = week_start + timedelta(weeks=wi)
        we = ws + timedelta(days=6)

        week_scheds = [
            s for s in schedules
            if s.get("status") in ("published", "draft", "traded")
            and ws.isoformat() <= s.get("date", "") <= we.isoformat()
        ]

        day_shift = {}
        for s in week_scheds:
            key = (s.get("date", ""), s.get("shift_id", ""))
            day_shift[key] = day_shift.get(key, 0) + 1

        days_data = []
        for di in range(7):
            d = ws + timedelta(days=di)
            shifts_for_day = []
            for sid, tmpl in templates.items():
                tmpl_days = _parse_days(tmpl.get("days_of_week", "0,1,2,3,4,5,6") or "0,1,2,3,4,5,6")
                if di not in tmpl_days:
                    continue
                min_hc = int(tmpl.get("min_headcount", 1) or 1)
                actual = day_shift.get((d.isoformat(), sid), 0)
                pct    = round(actual / min_hc * 100) if min_hc else 100
                if actual >= min_hc:
                    status = "ok"
                elif actual > 0:
                    status = "low"
                else:
                    status = "empty"
                shifts_for_day.append({
                    "shift_id":   sid,
                    "shift_name": tmpl.get("name", sid),
                    "shift_type": tmpl.get("shift_type", "normal"),
                    "min_hc":     min_hc,
                    "actual":     actual,
                    "pct":        pct,
                    "status":     status,
                })
            days_data.append({
                "date":     d.isoformat(),
                "label":    d.strftime("%a %d"),
                "is_today": d == today,
                "shifts":   shifts_for_day,
            })

        total_slots   = sum(len(day["shifts"]) for day in days_data)
        covered       = sum(1 for day in days_data for s in day["shifts"] if s["status"] == "ok")
        uncovered     = total_slots - covered

        weeks.append({
            "week_start":    ws.isoformat(),
            "week_label":    "Week of " + ws.strftime("%b %d"),
            "is_current":    wi == 0,
            "days":          days_data,
            "total_slots":   total_slots,
            "covered_slots": covered,
            "uncovered_slots": uncovered,
            "coverage_pct":  round(covered / total_slots * 100) if total_slots else 0,
        })

    return {"weeks": weeks, "templates": list(templates.values())}


# ── 3. Skills gap analysis ────────────────────────────────────────────────────

def skills_gap(svc):
    """
    For each skill: valid holders, expiry alerts, daily demand across shifts,
    and a risk level.
    """
    today       = date.today()
    soon        = today + timedelta(days=90)
    skills_list = svc.read_sheet("skills")
    active_emps = [e for e in svc.read_sheet("employees") if e.get("active") == "TRUE"]
    emp_skills  = svc.read_sheet("employee_skills")
    templates   = [t for t in svc.read_sheet("shift_templates") if t.get("active") == "TRUE"]

    skill_daily_need = {}
    for tmpl in templates:
        min_hc = int(tmpl.get("min_headcount", 1) or 1)
        for sk in _required_skills(tmpl):
            skill_daily_need[sk] = skill_daily_need.get(sk, 0) + min_hc

    emp_map = {e["id"]: e.get("name", e["id"]) for e in active_emps}
    active_ids = set(emp_map.keys())

    rows = []
    for skill in skills_list:
        sid     = skill["skill_id"]
        holders = [es for es in emp_skills if es.get("skill_id") == sid]

        valid_ids  = []
        expiring   = []
        expired    = []
        for es in holders:
            eid = es.get("employee_id", "")
            if eid not in active_ids:
                continue
            exp = es.get("expiry_date", "")
            if not exp:
                valid_ids.append(eid)
            else:
                try:
                    exp_d = date.fromisoformat(exp)
                    if exp_d < today:
                        expired.append({"name": emp_map.get(eid, eid), "expired": exp})
                    elif exp_d <= soon:
                        expiring.append({"name": emp_map.get(eid, eid), "expires": exp})
                        valid_ids.append(eid)
                    else:
                        valid_ids.append(eid)
                except Exception:
                    valid_ids.append(eid)

        valid_names = [emp_map.get(e, e) for e in valid_ids]
        daily_need  = skill_daily_need.get(sid, 0)
        valid_count = len(valid_ids)

        if daily_need == 0:
            risk = "na"
        elif valid_count < daily_need:
            risk = "critical"
        elif valid_count < daily_need * 1.5:
            risk = "high"
        elif valid_count < daily_need * 2:
            risk = "medium"
        else:
            risk = "low"

        rows.append({
            "skill_id":     sid,
            "skill_name":   skill.get("skill_name", sid),
            "category":     skill.get("category", ""),
            "expires":      skill.get("expires", "FALSE") == "TRUE",
            "valid_count":  valid_count,
            "daily_need":   daily_need,
            "expiring_soon": expiring,
            "expired":      expired,
            "holders":      valid_names,
            "risk":         risk,
            "buffer":       valid_count - daily_need if daily_need > 0 else valid_count,
        })

    critical = sum(1 for r in rows if r["risk"] == "critical")
    high     = sum(1 for r in rows if r["risk"] == "high")

    return {
        "rows":         rows,
        "critical":     critical,
        "high":         high,
        "overall_risk": "critical" if critical else ("high" if high else "low"),
    }


# ── 4. Holiday impact forecast ────────────────────────────────────────────────

def holiday_impact(svc, months_ahead=6):
    """
    For each upcoming holiday estimate coverage impact based on the
    coverage_multiplier and currently scheduled staff.
    """
    today   = date.today()
    cutoff  = today + timedelta(days=months_ahead * 30)
    holidays_all = svc.read_sheet("holidays")

    active_count = len([e for e in svc.read_sheet("employees") if e.get("active") == "TRUE"])
    templates    = [t for t in svc.read_sheet("shift_templates") if t.get("active") == "TRUE"]
    schedules    = svc.read_sheet("schedules")
    pto_rows     = [p for p in svc.read_sheet("pto_requests") if p.get("status") == "approved"]

    base_daily_need = sum(int(t.get("min_headcount", 0) or 0) for t in templates)

    rows = []
    for h in holidays_all:
        if h.get("type") not in ("public", "company"):
            continue
        try:
            hdate = date.fromisoformat(h["date"])
        except Exception:
            continue
        if hdate < today or hdate > cutoff:
            continue

        mult      = float(h.get("coverage_multiplier", 1.0) or 1.0)
        needed    = math.ceil(base_daily_need * mult)
        pto_count = sum(
            1 for p in pto_rows
            if p.get("start_date", "") <= h["date"] <= p.get("end_date", "")
        )
        scheduled = sum(
            1 for s in schedules
            if s.get("date") == h["date"]
            and s.get("status") in ("published", "draft", "traded")
        )
        gap = max(0, needed - scheduled)

        if mult >= 2.0 or gap >= max(1, needed * 0.3):
            risk = "high"
        elif mult >= 1.5 or gap > 0:
            risk = "medium"
        else:
            risk = "low"

        rows.append({
            "date":       h["date"],
            "label":      hdate.strftime("%a %d %b %Y"),
            "name":       h.get("name", ""),
            "type":       h.get("type", ""),
            "multiplier": mult,
            "base_need":  base_daily_need,
            "needed":     needed,
            "scheduled":  scheduled,
            "pto_count":  pto_count,
            "gap":        gap,
            "risk":       risk,
            "days_away":  (hdate - today).days,
        })

    rows.sort(key=lambda r: r["date"])
    return {
        "rows":        rows,
        "total":       len(rows),
        "high_risk":   sum(1 for r in rows if r["risk"] == "high"),
        "medium_risk": sum(1 for r in rows if r["risk"] == "medium"),
    }


# ── 5. Roster recommendations ────────────────────────────────────────────────

def generate_recommendations(svc, plan, skills, holidays):
    """
    Return a prioritised list of actionable recommendations.
    Each item: {priority, icon, title, detail, action_label, action_href}
    """
    recs = []

    # Headcount gap
    gap = plan.get("gap", 0)
    if gap > 0:
        recs.append({
            "priority":     "critical",
            "icon":         "bi-person-plus-fill",
            "title":        f"Hire {gap} more employee(s)",
            "detail":       (f"Current team of {plan['current_headcount']} is {gap} short of the "
                             f"recommended {plan['total_recommended']} for {plan['attrition_pct']}% "
                             f"attrition + {plan['pto_pct']}% PTO buffer."),
            "action_label": "Add Employees",
            "action_href":  "/employees",
        })

    # Shift-level staffing risks
    for t in plan.get("templates", []):
        if t["risk"] in ("critical", "high"):
            recs.append({
                "priority":     t["risk"],
                "icon":         "bi-exclamation-triangle-fill",
                "title":        f"Understaffed shift: {t['name']}",
                "detail":       (f"Need {t['emps_needed']} qualified staff, "
                                 f"only {t['qualified_current']} available (gap: {t['coverage_gap']})."),
                "action_label": "View Schedule",
                "action_href":  "/schedule",
            })

    # Skills critical/high
    for sk in skills.get("rows", []):
        if sk["risk"] == "critical":
            recs.append({
                "priority":     "critical",
                "icon":         "bi-award-fill",
                "title":        f"Critical skill shortage: {sk['skill_name']}",
                "detail":       (f"Only {sk['valid_count']} certified; "
                                 f"{sk['daily_need']} needed daily across all shifts."),
                "action_label": "Manage Skills",
                "action_href":  "/skills",
            })
        elif sk["risk"] == "high":
            recs.append({
                "priority":     "high",
                "icon":         "bi-award",
                "title":        f"Skill risk: {sk['skill_name']}",
                "detail":       f"{sk['valid_count']} certified vs {sk['daily_need']} needed. Train more staff.",
                "action_label": "Manage Skills",
                "action_href":  "/skills",
            })

    # Expiring certs
    for sk in skills.get("rows", []):
        if sk.get("expiring_soon"):
            names = ", ".join(x["name"] for x in sk["expiring_soon"][:3])
            recs.append({
                "priority":     "medium",
                "icon":         "bi-clock-history",
                "title":        f"Certifications expiring: {sk['skill_name']}",
                "detail":       f"{len(sk['expiring_soon'])} employee(s) expire within 90 days: {names}.",
                "action_label": "View Employees",
                "action_href":  "/employees",
            })

    # High-risk holidays coming up
    for h in holidays.get("rows", []):
        if h["risk"] == "high" and h["days_away"] <= 60:
            recs.append({
                "priority":     "high",
                "icon":         "bi-calendar-event-fill",
                "title":        f"Holiday coverage risk: {h['name']}",
                "detail":       (f"{h['label']}: {h['multiplier']}× multiplier needs {h['needed']} staff; "
                                 f"{h['scheduled']} scheduled so far (gap: {h['gap']})."),
                "action_label": "View Holidays",
                "action_href":  "/holidays",
            })

    # Small on-call pool
    oncall_pool = svc.read_sheet("oncall_pool")
    if len(oncall_pool) < 4:
        recs.append({
            "priority":     "medium",
            "icon":         "bi-telephone-fill",
            "title":        "Expand on-call pool",
            "detail":       f"Only {len(oncall_pool)} in the on-call pool. Recommend at least 4–5 for rotation.",
            "action_label": "Manage On-Call",
            "action_href":  "/oncall",
        })

    order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "na": 4}
    recs.sort(key=lambda r: order.get(r.get("priority", "na"), 9))
    return recs
