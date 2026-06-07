from datetime import date, datetime, timedelta

from flask import Blueprint, current_app, jsonify, request

bp = Blueprint("api", __name__, url_prefix="/api")

SHIFT_COLORS = {
    "normal":        "#185FA5",
    "early-morning": "#BA7517",
    "night":         "#534AB7",
    "overnight":     "#A32D2D",
    "on-call":       "#0F6E56",
    "pto":           "#888780",
}


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


@bp.route("/schedule/events")
def schedule_events():
    svc = current_app.config["SVC"]
    week_str = request.args.get("week", "")
    try:
        week_start = _monday(date.fromisoformat(week_str))
    except Exception:
        week_start = _monday(date.today())

    week_end = week_start + timedelta(days=7)

    employees = {e["id"]: e for e in svc.read_sheet("employees")}
    templates = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}

    events = []

    # Published/draft schedules
    for s in svc.read_sheet("schedules"):
        if s.get("status") not in ("published", "draft", "traded"):
            continue
        try:
            d = date.fromisoformat(s["date"])
            if not (week_start <= d < week_end):
                continue
        except Exception:
            continue

        tmpl = templates.get(s["shift_id"], {})
        stype = tmpl.get("shift_type", "normal")
        color = SHIFT_COLORS.get(stype, SHIFT_COLORS["normal"])
        if s.get("status") == "traded":
            color = "#6B7280"

        start_t = s.get("override_start") or tmpl.get("start_time", "08:00")
        end_t = s.get("override_end") or tmpl.get("end_time", "16:00")
        emp = employees.get(s["employee_id"], {})
        emp_name = emp.get("name", s["employee_id"])

        events.append({
            "id":    s["schedule_id"],
            "title": f"{tmpl.get('name', s['shift_id'])} — {emp_name}",
            "start": f"{s['date']}T{start_t}:00",
            "end":   f"{s['date']}T{end_t}:00",
            "color": color,
            "extendedProps": {
                "employee_id":  s["employee_id"],
                "employee_name": emp_name,
                "shift_id":     s["shift_id"],
                "shift_type":   stype,
                "status":       s.get("status", ""),
                "week_start":   s.get("week_start", ""),
            },
        })

    # PTO events
    for pto in svc.read_sheet("pto_requests"):
        if pto.get("status") not in ("approved", "pending"):
            continue
        try:
            ps = date.fromisoformat(pto["start_date"])
            pe = date.fromisoformat(pto["end_date"])
            if pe < week_start or ps >= week_end:
                continue
        except Exception:
            continue

        emp = employees.get(pto["employee_id"], {})
        emp_name = emp.get("name", pto["employee_id"])
        color = "#888780" if pto["status"] == "approved" else "#C4B5A5"
        events.append({
            "id":    f"pto-{pto['request_id']}",
            "title": f"PTO — {emp_name}",
            "start": pto["start_date"],
            "end":   pto["end_date"],
            "color": color,
            "allDay": True,
            "extendedProps": {
                "employee_id": pto["employee_id"],
                "type": "pto",
                "status": pto["status"],
            },
        })

    return jsonify(events)


@bp.route("/schedule/move", methods=["POST"])
def schedule_move():
    svc = current_app.config["SVC"]
    body = request.get_json(force=True) or {}
    schedule_id = body.get("schedule_id", "")
    new_employee_id = body.get("new_employee_id", "")
    new_date = body.get("new_date", "")

    rows = svc.find_rows("schedules", {"schedule_id": schedule_id})
    if not rows:
        return jsonify({"ok": False, "errors": ["Schedule not found"], "warnings": []})

    sch = rows[0]
    shift_id = sch["shift_id"]

    # Validate
    from modules.constraint_checker import check_slot_assignment
    result = check_slot_assignment(new_employee_id or sch["employee_id"], shift_id, new_date or sch["date"], svc)
    if not result["ok"]:
        return jsonify({"ok": False, "errors": result["violations"], "warnings": result["warnings"]})

    now = datetime.utcnow().isoformat(timespec="seconds")
    updates = {"modified_at": now}
    if new_employee_id and new_employee_id != sch["employee_id"]:
        updates["employee_id"] = new_employee_id
        svc.update_row("employees", "id", sch["employee_id"], {"ical_stale": "TRUE"})
        svc.update_row("employees", "id", new_employee_id, {"ical_stale": "TRUE"})
    if new_date and new_date != sch["date"]:
        updates["date"] = new_date
        try:
            d = date.fromisoformat(new_date)
            updates["week_start"] = (d - timedelta(days=d.weekday())).isoformat()
        except Exception:
            pass

    svc.update_row("schedules", "schedule_id", schedule_id, updates)
    return jsonify({"ok": True, "warnings": result["warnings"]})


@bp.route("/whatif", methods=["POST"])
def whatif():
    svc = current_app.config["SVC"]
    body = request.get_json(force=True) or {}
    week_str = body.get("week_start", "")
    absent_ids = set(body.get("absent_employee_ids", []))

    try:
        week_start = date.fromisoformat(week_str)
    except Exception:
        return jsonify({"error": "Invalid week_start"}), 400

    week_end = week_start + timedelta(days=7)
    templates = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}
    employees = {e["id"]: e for e in svc.read_sheet("employees")}

    schedules = [
        s for s in svc.read_sheet("schedules")
        if s.get("status") in ("published", "draft")
    ]

    # Remove absent employees
    remaining = [s for s in schedules if s["employee_id"] not in absent_ids]

    # Check coverage
    slot_map: dict = {}
    for s in remaining:
        try:
            d = date.fromisoformat(s["date"])
            if week_start <= d < week_end:
                slot_map.setdefault((s["date"], s["shift_id"]), []).append(s)
        except Exception:
            pass

    # Get eligible backup employees per slot
    avail_rows = svc.read_sheet("availability")
    avail_map: dict = {}
    for av in avail_rows:
        try:
            key = (av["employee_id"], int(av["day_of_week"]))
            avail_map.setdefault(key, []).append(av)
        except Exception:
            pass

    oncall_rows = svc.find_rows("oncall_schedule", {"week_start": week_start.isoformat()})
    oncall_primary = oncall_rows[0]["primary_id"] if oncall_rows else ""
    oncall_secondary = oncall_rows[0]["secondary_id"] if oncall_rows else ""

    coverage_gaps = []
    total_hours_deficit = 0.0

    for (date_str, shift_id), rows in slot_map.items():
        tmpl = templates.get(shift_id, {})
        min_hc = int(tmpl.get("min_headcount", 1) or 1)
        if len(rows) < min_hc:
            gap = min_hc - len(rows)

            # Find backup options
            backup_options = []
            try:
                d = date.fromisoformat(date_str)
                dow = d.weekday()
                for emp in employees.values():
                    if emp.get("active") != "TRUE":
                        continue
                    eid = emp["id"]
                    if eid in absent_ids:
                        continue
                    if any(s["employee_id"] == eid for s in rows):
                        continue

                    av_windows = avail_map.get((eid, dow), [])
                    if av_windows:
                        backup_options.append({
                            "employee_id": eid,
                            "name": emp.get("name", eid),
                            "type": "backup_availability",
                        })
                    elif eid == oncall_primary:
                        backup_options.append({
                            "employee_id": eid,
                            "name": emp.get("name", eid),
                            "type": "oncall_primary",
                        })
                    elif eid == oncall_secondary:
                        backup_options.append({
                            "employee_id": eid,
                            "name": emp.get("name", eid),
                            "type": "oncall_secondary",
                        })
            except Exception:
                pass

            def h(t):
                try:
                    a, b = t.split(":")
                    return int(a) + int(b) / 60
                except Exception:
                    return 0.0
            s_h = h(tmpl.get("start_time", "08:00"))
            e_h = h(tmpl.get("end_time", "16:00"))
            dur = (e_h - s_h) if e_h >= s_h else (24 + e_h - s_h)
            total_hours_deficit += gap * dur

            coverage_gaps.append({
                "schedule_id": rows[0]["schedule_id"] if rows else "",
                "date": date_str,
                "shift_id": shift_id,
                "shift_name": tmpl.get("name", shift_id),
                "required_headcount": min_hc,
                "available_headcount": len(rows),
                "backup_options": backup_options[:5],
            })

    return jsonify({
        "coverage_gaps": coverage_gaps,
        "total_hour_deficit": round(total_hours_deficit, 1),
        "absent_count": len(absent_ids),
    })


@bp.route("/skills/check", methods=["POST"])
def skills_check():
    svc = current_app.config["SVC"]
    body = request.get_json(force=True) or {}
    employee_id = body.get("employee_id", "")
    shift_id = body.get("shift_id", "")
    date_str = body.get("date", date.today().isoformat())

    from modules.constraint_checker import check_slot_assignment
    try:
        d = date.fromisoformat(date_str)
    except Exception:
        d = date.today()

    result = check_slot_assignment(employee_id, shift_id, d.isoformat(), svc)
    missing = [v.get("detail", "") for v in result.get("violations", []) if v.get("rule") == "SKILLS_MISSING"]
    return jsonify({"ok": result["ok"], "missing_skills": missing, "violations": result.get("violations", [])})


@bp.route("/employees/available")
def employees_available():
    svc = current_app.config["SVC"]
    date_str = request.args.get("date", "")
    shift_id = request.args.get("shift_id", "")

    try:
        d = date.fromisoformat(date_str)
    except Exception:
        return jsonify([])

    from modules.constraint_checker import check_slot_assignment
    active_emps = [e for e in svc.read_sheet("employees") if e.get("active") == "TRUE"]
    result = []
    for emp in active_emps:
        check = check_slot_assignment(emp["id"], shift_id, date_str, svc)
        result.append({
            "employee_id": emp["id"],
            "name": emp.get("name", emp["id"]),
            "eligible": check["ok"],
            "violations": check.get("violations", []),
        })
    return jsonify(sorted(result, key=lambda x: (not x["eligible"], x["name"])))


@bp.route("/employee/events")
def employee_events():
    """FullCalendar event feed for a single employee — all published shifts + approved PTO."""
    svc = current_app.config["SVC"]
    emp_id = request.args.get("employee_id", "")
    if not emp_id:
        return jsonify([])

    templates = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}
    events = []

    for s in svc.find_rows("schedules", {"employee_id": emp_id}):
        if s.get("status") not in ("published", "traded"):
            continue
        try:
            d = date.fromisoformat(s["date"])
        except Exception:
            continue
        tmpl   = templates.get(s.get("shift_id", ""), {})
        stype  = tmpl.get("shift_type", "normal") or "normal"
        color  = SHIFT_COLORS.get(stype, SHIFT_COLORS["normal"])
        start_t = s.get("override_start") or tmpl.get("start_time", "08:00") or "08:00"
        end_t   = s.get("override_end")   or tmpl.get("end_time",   "16:00") or "16:00"
        sh, sm  = map(int, start_t.split(":"))
        eh, em  = map(int, end_t.split(":"))
        end_d   = d + timedelta(days=1) if (eh * 60 + em) <= (sh * 60 + sm) else d
        brk = int(tmpl.get("break_minutes", 0) or 0)
        title = tmpl.get("name", s.get("shift_id", ""))
        if brk:
            title += f" ({brk}m break)"
        events.append({
            "id":    s["schedule_id"],
            "title": title,
            "start": f"{d.isoformat()}T{start_t}",
            "end":   f"{end_d.isoformat()}T{end_t}",
            "color": color,
            "extendedProps": {"shift_type": stype, "status": s.get("status")},
        })

    for p in svc.find_rows("pto_requests", {"employee_id": emp_id}):
        if p.get("status") != "approved":
            continue
        try:
            ps = date.fromisoformat(p["start_date"])
            pe = date.fromisoformat(p["end_date"]) + timedelta(days=1)
        except Exception:
            continue
        events.append({
            "id":    p.get("request_id", ""),
            "title": "PTO",
            "start": ps.isoformat(),
            "end":   pe.isoformat(),
            "color": SHIFT_COLORS["pto"],
            "allDay": True,
        })

    return jsonify(events)


@bp.route("/trades/pending")
def trades_pending():
    svc = current_app.config["SVC"]
    count = len(svc.find_rows("trade_requests", {"status": "pending_approval"}))
    return jsonify({"count": count})


@bp.route("/dashboard/stats")
def dashboard_stats():
    svc = current_app.config["SVC"]
    today = date.today()
    week_start = today - timedelta(days=today.weekday())

    emps = svc.read_sheet("employees")
    active = [e for e in emps if e.get("active") == "TRUE"]

    schedules_this_week = [
        s for s in svc.read_sheet("schedules")
        if s.get("week_start") == week_start.isoformat()
        and s.get("status") in ("published", "draft")
    ]

    from modules.constraint_checker import check_week_coverage
    coverage = check_week_coverage(week_start, svc)

    pending_trades = len(svc.find_rows("trade_requests", {"status": "pending_approval"}))
    pending_pto = len(svc.find_rows("pto_requests", {"status": "pending"}))

    return jsonify({
        "active_employees":  len(active),
        "total_employees":   len(emps),
        "shifts_this_week":  len(schedules_this_week),
        "coverage_gaps":     coverage["total_gaps"],
        "pending_trades":    pending_trades,
        "pending_pto":       pending_pto,
        "week_start":        week_start.isoformat(),
    })
