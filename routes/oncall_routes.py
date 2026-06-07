from datetime import date, timedelta

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

bp = Blueprint("oncall", __name__)


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


@bp.route("/oncall")
def index():
    svc = current_app.config["SVC"]
    pool = sorted(svc.read_sheet("oncall_pool"),
                  key=lambda r: int(r.get("queue_position", 0) or 0))
    employees = {e["id"]: e for e in svc.read_sheet("employees")}

    from modules.oncall_manager import get_upcoming_oncall
    upcoming = get_upcoming_oncall(svc, weeks=4)

    today = date.today()
    week_start = _monday(today)
    next_4_weeks = [week_start + timedelta(weeks=i) for i in range(4)]

    avail_all = svc.read_sheet("oncall_availability")
    avail_lookup = {(a["employee_id"], a["week_start"]): a.get("available", "Y") for a in avail_all}

    pool_enriched = []
    for p in pool:
        emp = employees.get(p["employee_id"], {})
        weeks_avail = [
            {"week_start": w.isoformat(),
             "week_label": w.strftime("%b %-d"),
             "available": avail_lookup.get((p["employee_id"], w.isoformat()), "Y")}
            for w in next_4_weeks
        ]
        pool_enriched.append({**p, "name": emp.get("name", p["employee_id"]),
                               "weeks": weeks_avail})

    active_not_in_pool = [
        e for e in employees.values()
        if e.get("active") == "TRUE"
        and not any(p["employee_id"] == e["id"] for p in pool)
    ]

    return render_template("oncall.html",
                           pool=pool_enriched,
                           upcoming=upcoming,
                           active_not_in_pool=active_not_in_pool,
                           today_monday=week_start.isoformat())


@bp.route("/oncall/add", methods=["POST"])
def add_to_pool():
    svc = current_app.config["SVC"]
    employee_id = request.form.get("employee_id", "")
    if not employee_id:
        flash("Employee ID required.", "error")
        return redirect(url_for("oncall.index"))
    from modules.oncall_manager import add_to_pool
    add_to_pool(employee_id, svc)
    flash("Added to on-call pool.", "success")
    return redirect(url_for("oncall.index"))


@bp.route("/oncall/remove", methods=["POST"])
def remove_from_pool():
    svc = current_app.config["SVC"]
    employee_id = request.form.get("employee_id", "")
    from modules.oncall_manager import remove_from_pool
    remove_from_pool(employee_id, svc)
    flash("Removed from on-call pool.", "success")
    return redirect(url_for("oncall.index"))


@bp.route("/oncall/generate", methods=["POST"])
def generate_week():
    svc = current_app.config["SVC"]
    week_str = request.form.get("week_start", "")
    try:
        week_start = _monday(date.fromisoformat(week_str))
    except Exception:
        week_start = _monday(date.today())

    from modules.oncall_manager import generate_oncall_week
    result = generate_oncall_week(week_start, svc)
    if result["ok"]:
        flash(f"On-call assigned: Primary={result['primary_id']}, Secondary={result['secondary_id']}", "success")
    else:
        flash(f"Could not assign on-call: {result.get('error', '')}", "error")
    return redirect(url_for("oncall.index"))


@bp.route("/oncall/availability", methods=["POST"])
def set_availability():
    svc = current_app.config["SVC"]
    employee_id = request.form.get("employee_id", "")
    week_str = request.form.get("week_start", "")
    available = request.form.get("available", "Y") == "Y"
    try:
        week_start = date.fromisoformat(week_str)
    except Exception:
        flash("Invalid week date.", "error")
        return redirect(url_for("oncall.index"))

    from modules.oncall_manager import mark_availability
    mark_availability(employee_id, week_start, available, svc)
    flash("Availability updated.", "success")
    return redirect(url_for("oncall.index"))


@bp.route("/oncall/reorder", methods=["POST"])
def reorder():
    svc = current_app.config["SVC"]
    employee_id = request.form.get("employee_id", "")
    direction = request.form.get("direction", "")

    pool = sorted(svc.read_sheet("oncall_pool"),
                  key=lambda r: int(r.get("queue_position", 0) or 0))
    ids = [p["employee_id"] for p in pool]

    if employee_id in ids:
        idx = ids.index(employee_id)
        if direction == "up" and idx > 0:
            ids[idx], ids[idx - 1] = ids[idx - 1], ids[idx]
        elif direction == "down" and idx < len(ids) - 1:
            ids[idx], ids[idx + 1] = ids[idx + 1], ids[idx]
        for i, eid in enumerate(ids):
            svc.update_row("oncall_pool", "employee_id", eid, {"queue_position": str(i)})

    return redirect(url_for("oncall.index"))
