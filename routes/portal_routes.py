from datetime import date, timedelta

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

bp = Blueprint("portal", __name__)


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


@bp.route("/portal")
def portal_home():
    svc = current_app.config["SVC"]
    emp_id = request.args.get("employee_id", "")
    week_str = request.args.get("week", "")

    try:
        week_start = _monday(date.fromisoformat(week_str))
    except Exception:
        week_start = _monday(date.today())

    active_emps = [e for e in svc.read_sheet("employees") if e.get("active") == "TRUE"]
    employee = None
    if emp_id:
        rows = svc.find_rows("employees", {"id": emp_id})
        employee = rows[0] if rows else None

    if not employee:
        return render_template("portal_select.html", employees=active_emps)

    week_end = week_start + timedelta(days=7)
    templates = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}

    my_schedules = [
        s for s in svc.find_rows("schedules", {"employee_id": emp_id})
        if s.get("status") in ("published", "traded")
    ]

    # Incoming trades (target)
    incoming_trades = []
    schedules_map = {s["schedule_id"]: s for s in svc.read_sheet("schedules")}
    employees_map = {e["id"]: e for e in svc.read_sheet("employees")}
    for t in svc.read_sheet("trade_requests"):
        if t.get("status") != "pending_acceptance":
            continue
        tgt_sch = schedules_map.get(t.get("target_schedule_id", ""), {})
        if tgt_sch.get("employee_id") == emp_id:
            req_sch = schedules_map.get(t.get("requester_schedule_id", ""), {})
            incoming_trades.append({
                **t,
                "req_emp_name": employees_map.get(req_sch.get("employee_id", ""), {}).get("name", "?"),
                "req_date":     req_sch.get("date", ""),
                "req_shift":    templates.get(req_sch.get("shift_id", ""), {}).get("name", "?"),
                "my_date":      tgt_sch.get("date", ""),
                "my_shift":     templates.get(tgt_sch.get("shift_id", ""), {}).get("name", "?"),
            })

    # PTO requests
    my_pto = svc.find_rows("pto_requests", {"employee_id": emp_id})
    my_pto.sort(key=lambda p: p.get("submitted_at", ""), reverse=True)

    # On-call availability for next 4 weeks
    oncall_avail = []
    for i in range(4):
        ws = week_start + timedelta(weeks=i)
        rows_oc = svc.find_rows("oncall_availability", {"employee_id": emp_id, "week_start": ws.isoformat()})
        avail = rows_oc[0].get("available", "Y") if rows_oc else "Y"
        oncall_avail.append({"week_start": ws.isoformat(), "week_label": ws.strftime("%b %d"), "available": avail})

    # Upcoming schedules (next 4 weeks)
    upcoming = []
    for i in range(4):
        ws = week_start + timedelta(weeks=i)
        we = ws + timedelta(days=7)
        week_scheds = [
            {**s, "shift_name": templates.get(s["shift_id"], {}).get("name", s["shift_id"]),
             "start_time": templates.get(s["shift_id"], {}).get("start_time", ""),
             "end_time":   templates.get(s["shift_id"], {}).get("end_time", "")}
            for s in my_schedules
            if ws.isoformat() <= s.get("date", "") < we.isoformat()
        ]
        upcoming.append({
            "week_start": ws.isoformat(),
            "week_label": ws.strftime("%b %d"),
            "shifts": sorted(week_scheds, key=lambda x: x["date"]),
        })

    # Backup volunteering: upcoming published shifts not assigned to this employee
    today = date.today()
    all_schedules = svc.read_sheet("schedules")
    my_schedule_ids = {s["schedule_id"] for s in my_schedules}
    my_dates = {s["date"] for s in my_schedules}

    backup_candidates = []
    existing_backups = {b["schedule_id"] for b in svc.find_rows("shift_backups", {"employee_id": emp_id})
                        if b.get("status") in ("volunteered", "assigned")}
    for s in all_schedules:
        if s.get("status") not in ("published", "traded"):
            continue
        try:
            sdate = date.fromisoformat(s["date"])
        except Exception:
            continue
        if sdate < today or sdate > today + timedelta(days=14):
            continue
        if s["employee_id"] == emp_id:
            continue
        if s["schedule_id"] in existing_backups:
            continue
        tmpl = templates.get(s.get("shift_id", ""), {})
        my_tmpl = next(
            (templates.get(ms.get("shift_id", ""), {}) for ms in my_schedules if ms["date"] == s["date"]),
            None,
        )
        if my_tmpl:
            try:
                my_start = my_tmpl.get("start_time", "00:00")
                my_end = my_tmpl.get("end_time", "23:59")
                cand_start = tmpl.get("start_time", "00:00")
                cand_end = tmpl.get("end_time", "23:59")
                if not (cand_end <= my_start or cand_start >= my_end):
                    continue  # overlaps with own shift
            except Exception:
                pass
        backup_candidates.append({
            "schedule_id": s["schedule_id"],
            "date": s["date"],
            "shift_name": tmpl.get("name", s.get("shift_id", "")),
            "start_time": tmpl.get("start_time", ""),
            "end_time": tmpl.get("end_time", ""),
            "shift_type": tmpl.get("shift_type", "normal"),
        })

    my_backups = [
        {**b,
         "shift_name": templates.get(
             next((s.get("shift_id") for s in all_schedules if s["schedule_id"] == b["schedule_id"]), ""),
             {}).get("name", ""),
         "date": next((s.get("date") for s in all_schedules if s["schedule_id"] == b["schedule_id"]), ""),
         }
        for b in svc.find_rows("shift_backups", {"employee_id": emp_id})
    ]
    my_backups.sort(key=lambda x: x.get("date", ""))

    return render_template("portal.html",
                           employee=employee,
                           upcoming=upcoming,
                           incoming_trades=incoming_trades,
                           my_pto=my_pto[:10],
                           oncall_avail=oncall_avail,
                           week_start=week_start.isoformat(),
                           backup_candidates=backup_candidates[:20],
                           my_backups=my_backups,
                           all_published_schedules=my_schedules,
                           employees_map=employees_map,
                           schedules_map=schedules_map,
                           templates=templates)


@bp.route("/portal/pto", methods=["POST"])
def submit_pto():
    svc = current_app.config["SVC"]
    emp_id = request.form.get("employee_id", "")
    start_date = request.form.get("start_date", "")
    end_date = request.form.get("end_date", "")
    notes = request.form.get("notes", "")

    if not emp_id or not start_date or not end_date:
        flash("All fields required.", "error")
        return redirect(url_for("portal.portal_home", employee_id=emp_id))

    from datetime import datetime
    svc.append_row("pto_requests", {
        "employee_id":  emp_id,
        "start_date":   start_date,
        "end_date":     end_date,
        "status":       "pending",
        "notes":        notes,
        "submitted_at": datetime.utcnow().isoformat(timespec="seconds"),
        "reviewed_by":  "",
        "reviewed_at":  "",
    })
    flash("PTO request submitted.", "success")
    return redirect(url_for("portal.portal_home", employee_id=emp_id))


@bp.route("/portal/oncall", methods=["POST"])
def set_oncall_avail():
    svc = current_app.config["SVC"]
    emp_id = request.form.get("employee_id", "")
    week_str = request.form.get("week_start", "")
    available = request.form.get("available", "Y") == "Y"
    try:
        week_start = date.fromisoformat(week_str)
    except Exception:
        flash("Invalid week.", "error")
        return redirect(url_for("portal.portal_home", employee_id=emp_id))

    from modules.oncall_manager import mark_availability
    mark_availability(emp_id, week_start, available, svc)
    flash("On-call availability updated.", "success")
    return redirect(url_for("portal.portal_home", employee_id=emp_id))


@bp.route("/portal/trades/initiate", methods=["POST"])
def initiate_trade():
    svc = current_app.config["SVC"]
    emp_id = request.form.get("employee_id", "")
    req_sch_id = request.form.get("requester_schedule_id", "")
    tgt_sch_id = request.form.get("target_schedule_id", "")

    from modules.trade_manager import initiate_trade as do_initiate
    result = do_initiate(req_sch_id, tgt_sch_id, svc)
    if result["ok"]:
        flash("Trade request sent.", "success")
    else:
        flash(f"Trade failed: {result.get('error', '')}", "error")
    return redirect(url_for("portal.portal_home", employee_id=emp_id))
