from datetime import date, timedelta

from flask import Blueprint, current_app, render_template, request

bp = Blueprint("team", __name__)

SHIFT_COLORS = {
    "normal":        "#185FA5",
    "early-morning": "#BA7517",
    "night":         "#534AB7",
    "overnight":     "#A32D2D",
    "on-call":       "#0F6E56",
    "pto":           "#888780",
}

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _shift_hours(tmpl: dict) -> float:
    """Return paid hours for a shift template (subtracting break)."""
    try:
        def hm(t):
            h, m = map(int, t.split(":"))
            return h * 60 + m
        start = hm(tmpl.get("start_time", "08:00") or "08:00")
        end   = hm(tmpl.get("end_time",   "16:00") or "16:00")
        brk   = int(tmpl.get("break_minutes", 0) or 0)
        dur   = (end - start) if end > start else (end - start + 1440)
        return max(0.0, (dur - brk) / 60)
    except Exception:
        return 0.0


@bp.route("/")
def team_dashboard():
    svc = current_app.config["SVC"]

    week_str = request.args.get("week", "")
    try:
        week_start = _monday(date.fromisoformat(week_str))
    except Exception:
        week_start = _monday(date.today())

    week_end   = week_start + timedelta(days=6)
    week_dates = [week_start + timedelta(days=i) for i in range(7)]
    today      = date.today()

    employees = {e["id"]: e for e in svc.read_sheet("employees") if e.get("active") == "TRUE"}
    templates  = {
        t["shift_id"]: t
        for t in svc.read_sheet("shift_templates")
        if t.get("active") == "TRUE"
    }
    schedules = [
        s for s in svc.read_sheet("schedules")
        if s.get("status") in ("published", "traded")
        and week_start.isoformat() <= s.get("date", "") <= week_end.isoformat()
    ]
    pto_rows = [
        p for p in svc.read_sheet("pto_requests")
        if p.get("status") == "approved"
    ]

    backups_all = [b for b in svc.read_sheet("shift_backups") if b.get("status") == "assigned"]
    backup_by_schedule = {}
    for b in backups_all:
        backup_by_schedule.setdefault(b["schedule_id"], []).append(
            employees.get(b["employee_id"], {}).get("name", b["employee_id"])
        )

    # Build PTO set (employee_id, date_str)
    pto_emp_dates: set = set()
    for p in pto_rows:
        try:
            ps = date.fromisoformat(p["start_date"])
            pe = date.fromisoformat(p["end_date"])
            d  = ps
            while d <= pe:
                pto_emp_dates.add((p["employee_id"], d.isoformat()))
                d += timedelta(days=1)
        except Exception:
            pass

    # ── Calendar data: one row per employee ────────────────────────────
    # Build schedule lookup: (employee_id, date) → list of schedules
    sched_by_emp_day: dict = {}
    for s in schedules:
        key = (s["employee_id"], s["date"])
        sched_by_emp_day.setdefault(key, []).append(s)

    cal_rows = []
    for emp in sorted(employees.values(), key=lambda e: e.get("name", "")):
        eid   = emp["id"]
        cells = []
        for d in week_dates:
            ds       = d.isoformat()
            is_today = (d == today)
            on_pto   = (eid, ds) in pto_emp_dates
            shifts   = []
            for s in sched_by_emp_day.get((eid, ds), []):
                tmpl = templates.get(s.get("shift_id", ""), {})
                stype = tmpl.get("shift_type", "normal") or "normal"
                bk_names = backup_by_schedule.get(s["schedule_id"], [])
                brk_min  = int(tmpl.get("break_minutes", 0) or 0)
                shifts.append({
                    "name":       tmpl.get("name", s.get("shift_id", "")),
                    "start":      tmpl.get("start_time", ""),
                    "end":        tmpl.get("end_time", ""),
                    "break_min":  brk_min,
                    "shift_type": stype,
                    "color":      SHIFT_COLORS.get(stype, SHIFT_COLORS["normal"]),
                    "backups":    bk_names,
                })
            cells.append({"is_today": is_today, "on_pto": on_pto, "shifts": shifts})
        cal_rows.append({"name": emp.get("name", eid), "cells": cells})

    # ── Summary row: per-day headcount by shift ─────────────────────────
    day_summaries = []
    for d in week_dates:
        ds       = d.isoformat()
        is_today = (d == today)
        col: dict = {}
        for s in schedules:
            if s.get("date") != ds:
                continue
            tmpl  = templates.get(s.get("shift_id", ""), {})
            stype = tmpl.get("shift_type", "normal") or "normal"
            label = tmpl.get("name", s.get("shift_id", ""))
            key   = (label, stype)
            col.setdefault(key, {"label": label, "stype": stype,
                                 "color": SHIFT_COLORS.get(stype, SHIFT_COLORS["normal"]),
                                 "count": 0})
            col[key]["count"] += 1
        day_summaries.append({
            "label":    d.strftime("%-d %b"),
            "weekday":  d.strftime("%a"),
            "is_today": is_today,
            "shifts":   sorted(col.values(), key=lambda x: x["label"]),
        })

    return render_template(
        "team_dashboard.html",
        today=today.isoformat(),
        today_label=today.strftime("%A, %B %d"),
        week_start=week_start.isoformat(),
        week_label=week_start.strftime("%b %d") + " – " + week_end.strftime("%b %d, %Y"),
        week_dates=[d.strftime("%a") for d in week_dates],
        week_dates_full=[d.strftime("%a %-d") for d in week_dates],
        week_dates_iso=[d.isoformat() for d in week_dates],
        prev_week=(week_start - timedelta(weeks=1)).isoformat(),
        next_week=(week_start + timedelta(weeks=1)).isoformat(),
        cal_rows=cal_rows,
        day_summaries=day_summaries,
        has_schedule=bool(schedules),
    )
